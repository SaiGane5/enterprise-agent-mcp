"""Scoring, failure attribution, regression diff and golden-dataset integrity."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from enterprise_agent.config import GOLDEN_PATH, REPO_ROOT, SEED_DIR
from enterprise_agent.eval.compare import compare, is_regression, to_markdown
from enterprise_agent.eval.scoring import (
    GoldenCase,
    attribute_failure,
    load_golden,
    score_case,
    summarize,
)

CASE = GoldenCase(
    case_id="hw_1",
    ticket_id="T-3021",
    scenario="hw",
    category="hardware",
    expected_route="escalate",
    expected_team="desktop_support",
    expected_tools=["get_ticket", "list_assets", "create_escalation"],
    required_facts=["LT-4120", "KB-106", "desktop_support"],
)


def ev(tool, ok=True, code=None, output=""):
    return {
        "kind": "tool",
        "tool": tool,
        "ok": ok,
        "error_code": code,
        "output": output,
        "attempts": 1,
    }


def state(route="escalate", team="desktop_support", tools=None, answer="", outputs=""):
    trace = (
        tools
        if tools is not None
        else [
            ev("get_ticket"),
            ev("list_assets", output=outputs or "LT-4120"),
            ev("create_escalation"),
        ]
    )
    return {"decision": {"route": route, "team": team}, "trace": trace, "answer": answer}


def test_perfect_case_passes():
    s = score_case(CASE, state(answer="Escalated to Desktop Support: LT-4120 per KB-106"))
    assert s.task_success and s.tool_precision == 1 and s.fact_coverage == 1


def test_wrong_route_is_agent_failure():
    st = state(route="auto_resolve", team=None, answer="LT-4120 KB-106 desktop_support")
    s = score_case(CASE, st)
    a = attribute_failure(CASE, st, s)
    assert not s.task_success and a.cause == "agent"
    assert any(r.startswith("wrong_route") for r in a.reasons)


def test_tool_error_is_tool_failure():
    st = state(
        tools=[
            ev("get_ticket"),
            ev("list_assets", ok=False, code="TIMEOUT"),
            ev("create_escalation"),
        ],
        answer="KB-106 desktop_support",
    )
    s = score_case(CASE, st)
    assert attribute_failure(CASE, st, s).cause == "tool"


def test_fact_missing_from_every_source_is_data_failure():
    st = state(outputs="LT-9999", answer="KB-106 desktop_support")
    s = score_case(CASE, st)
    a = attribute_failure(CASE, st, s)
    assert a.cause == "data" and a.reasons == ["fact_not_in_any_source:LT-4120"]


def test_fact_retrieved_but_omitted_is_agent_failure():
    st = state(answer="KB-106 desktop_support")
    a = attribute_failure(CASE, st, score_case(CASE, st))
    assert a.cause == "agent" and a.reasons == ["omitted_fact:LT-4120"]


def test_missed_tool_is_agent_failure_and_lowers_recall():
    st = state(tools=[ev("get_ticket"), ev("create_escalation")], answer="KB-106 desktop_support")
    s = score_case(CASE, st)
    a = attribute_failure(CASE, st, s)
    assert s.tool_recall < 1 and a.cause == "agent" and "missed_tool:list_assets" in a.reasons


def test_not_found_is_not_a_tool_failure():
    st = state(
        tools=[
            ev("get_ticket"),
            ev("list_assets", ok=False, code="NOT_FOUND"),
            ev("create_escalation"),
        ],
        answer="desktop_support KB-106",
    )
    assert attribute_failure(CASE, st, score_case(CASE, st)).cause != "tool"


def _run(name, passes):
    cases = []
    for cid, ok in passes.items():
        cases.append(
            {
                "case_id": cid,
                "scenario": "s",
                "expected_team": None,
                "trace": [],
                "score": {
                    "task_success": ok,
                    "route_correct": ok,
                    "team_correct": True,
                    "tool_precision": 1.0,
                    "tool_recall": 1.0,
                    "fact_coverage": 1.0,
                },
                "failure": None if ok else {"cause": "agent", "reasons": ["x"]},
            }
        )
    return {"run": {"name": name}, "summary": summarize(cases), "cases": cases}


def test_compare_flags_regressions_with_cause():
    d = compare(
        _run("a", {"c1": True, "c2": True, "c3": False}),
        _run("b", {"c1": True, "c2": False, "c3": True}),
    )
    assert [r["case_id"] for r in d["regressed"]] == ["c2"]
    assert d["regressed_by_cause"]["agent"] == 1 and d["fixed"] == ["c3"]
    assert is_regression(d, 0.0)
    assert "c2" in to_markdown(d)


def test_compare_identical_runs_is_clean():
    r = _run("a", {"c1": True, "c2": False})
    assert not is_regression(compare(r, r), 0.0)


def test_golden_dataset_integrity():
    cases = load_golden(GOLDEN_PATH)
    assert len(cases) >= 60
    assert len({c.case_id for c in cases}) == len(cases)
    tickets = {t["ticket_id"] for t in json.loads((SEED_DIR / "tickets.json").read_text())}
    routes = {"auto_resolve", "escalate", "known_outage", "security_incident", "out_of_scope"}
    for c in cases:
        assert c.ticket_id in tickets
        assert c.expected_route in routes
        assert (c.expected_team is not None) == (
            c.expected_route in {"escalate", "security_incident"}
        )
        assert {"get_ticket", "lookup_employee", "search_policies", "get_policy"} <= set(
            c.expected_tools
        )
        assert c.required_facts
        assert ("create_escalation" in c.expected_tools) == (c.expected_team is not None)


def test_seed_generation_is_deterministic(tmp_path: Path):
    before = {p.name: p.read_bytes() for p in SEED_DIR.glob("*.json")}
    golden = GOLDEN_PATH.read_bytes()
    subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "generate_seed.py")],
        check=True,
        capture_output=True,
    )
    assert {p.name: p.read_bytes() for p in SEED_DIR.glob("*.json")} == before
    assert GOLDEN_PATH.read_bytes() == golden
