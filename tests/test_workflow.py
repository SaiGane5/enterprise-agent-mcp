"""Workflow templates and the triage graph, driven by a scripted LLM and the real tools."""

from __future__ import annotations

import pytest
from fake_llm import ScriptedLLM, triage_script
from langchain_core.tools import StructuredTool
from langgraph.graph import END

from enterprise_agent.agent.runtime import run_ticket
from enterprise_agent.agent.templates import (
    Runtime,
    Static,
    WorkflowSpec,
    compile_workflow,
    llm_view,
)
from enterprise_agent.agent.workflow import triage_workflow


def toolkit_tools(tk) -> dict[str, StructuredTool]:
    """Wrap Toolkit coroutines as LangChain tools (same shape as the MCP adapter output)."""
    names = [
        "get_ticket",
        "search_tickets",
        "lookup_employee",
        "list_assets",
        "check_service_status",
        "search_policies",
        "get_policy",
        "create_escalation",
    ]
    return {
        n: StructuredTool.from_function(coroutine=getattr(tk, n), name=n, description=n)
        for n in names
    }


def test_spec_validation_catches_unknown_and_dangling():
    with pytest.raises(ValueError, match="unknown"):
        WorkflowSpec("w", [Static("a")], entry="a", edges=[("a", "b")]).validate()
    with pytest.raises(ValueError, match="outgoing"):
        WorkflowSpec("w", [Static("a"), Static("b")], entry="a", edges=[("a", END)]).validate()


def test_triage_spec_is_declared_and_valid():
    for variant in ("baseline", "degraded"):
        spec = triage_workflow(variant)  # type: ignore[arg-type]
        spec.validate()
        assert [n.name for n in spec.nodes][:3] == ["intake", "check_intake", "classify"]


def test_llm_view_hides_metadata():
    v = llm_view({"ok": True, "data": {"a": 1}, "meta": {"latency_ms": 3.2, "attempts": 2}})
    assert "latency" not in v and "attempts" not in v


async def test_escalation_path_end_to_end(make_toolkit):
    tk = make_toolkit()
    llm = ScriptedLLM(
        script=triage_script(
            "escalate",
            "desktop_support",
            [
                {"name": "lookup_employee", "args": {"employee_id": "E1021"}},
                {"name": "list_assets", "args": {"employee_id": "E1021"}},
            ],
            "Escalated to desktop_support (LT-4120) per KB-106.",
        )
    )
    graph = compile_workflow(triage_workflow(), Runtime(llm=llm, tools=toolkit_tools(tk)))
    state = await run_ticket(graph, "T-3021")
    tools = [e["tool"] for e in state["trace"] if e["kind"] == "tool"]
    assert tools == [
        "get_ticket",
        "lookup_employee",
        "list_assets",
        "search_policies",
        "get_policy",
        "create_escalation",
    ]
    assert state["outputs"]["escalation"]["team"] == "desktop_support"
    assert state["validation"]["passed"] and not state["validation"]["issues"]
    assert "KB-106" in state["answer"]


async def test_non_escalation_route_skips_escalate(make_toolkit):
    tk = make_toolkit()
    llm = ScriptedLLM(
        script=triage_script(
            "auto_resolve",
            None,
            [{"name": "lookup_employee", "args": {"employee_id": "E1001"}}],
            "Use KB-101.",
        )
    )
    graph = compile_workflow(triage_workflow(), Runtime(llm=llm, tools=toolkit_tools(tk)))
    state = await run_ticket(graph, "T-3001")
    assert "create_escalation" not in [e.get("tool") for e in state["trace"]]


async def test_missing_ticket_goes_to_fallback(make_toolkit):
    tk = make_toolkit()
    llm = ScriptedLLM(script=triage_script("auto_resolve", None, [], "Needs human review."))
    graph = compile_workflow(triage_workflow(), Runtime(llm=llm, tools=toolkit_tools(tk)))
    state = await run_ticket(graph, "T-0000")
    assert state["decision"]["route"] == "needs_human"
    assert "classify" not in {e["phase"] for e in state["trace"]}


async def test_disallowed_tool_is_refused_not_executed(make_toolkit):
    tk = make_toolkit()
    llm = ScriptedLLM(
        script=triage_script(
            "auto_resolve",
            None,
            [
                {
                    "name": "create_escalation",
                    "args": {
                        "ticket_id": "T-3001",
                        "team": "app_support",
                        "priority": "P1",
                        "reason": "x",
                    },
                }
            ],
            "ok",
        )
    )
    graph = compile_workflow(triage_workflow(), Runtime(llm=llm, tools=toolkit_tools(tk)))
    state = await run_ticket(graph, "T-3001")
    refused = [e for e in state["trace"] if e.get("error_code") == "NOT_ALLOWED"]
    assert refused and refused[0]["phase"] == "enrich"


async def test_degraded_variant_cannot_read_policy(make_toolkit):
    tk = make_toolkit()
    llm = ScriptedLLM(script=triage_script("auto_resolve", None, [], "x"))
    graph = compile_workflow(triage_workflow("degraded"), Runtime(llm=llm, tools=toolkit_tools(tk)))
    state = await run_ticket(graph, "T-3001")
    assert "get_policy" not in [e.get("tool") for e in state["trace"]]
    assert "policy" in state["validation"]["issues"]


async def test_tool_failure_is_recorded_in_validation(make_toolkit):
    tk = make_toolkit(faults="5xx=1.0", resilience=False)
    llm = ScriptedLLM(script=triage_script("auto_resolve", None, [], "x"))
    graph = compile_workflow(triage_workflow(), Runtime(llm=llm, tools=toolkit_tools(tk)))
    state = await run_ticket(graph, "T-3001")
    # get_ticket itself fails -> fallback, never crashes
    assert state["decision"]["route"] == "needs_human"
