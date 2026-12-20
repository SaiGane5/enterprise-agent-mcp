"""Reusable node archetypes ("scaffold templates") and a declarative workflow compiler.

A workflow is a :class:`WorkflowSpec`: a list of node specs built from six archetypes,
plain edges, and conditional routes. :func:`compile_workflow` turns the spec into a
LangGraph ``StateGraph`` — no node or edge is wired by hand.

Archetypes
    ToolStep   deterministic MCP tool call with args derived from state
    ToolLoop   LLM chooses among an allow-listed subset of MCP tools, bounded rounds
    Classify   LLM structured output (pydantic schema) written to a state key
    Validate   deterministic checks producing pass/fail + issues
    Route      LLM structured decision whose field selects the next node
    Generate   LLM free-text output (e.g. final summary)
"""

from __future__ import annotations

import json
import operator
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel


class AgentState(TypedDict, total=False):
    ticket_id: str
    ticket: dict[str, Any] | None
    classification: dict[str, Any]
    decision: dict[str, Any]
    validation: dict[str, Any]
    outputs: dict[str, Any]
    answer: str
    evidence: Annotated[list[dict[str, Any]], operator.add]
    trace: Annotated[list[dict[str, Any]], operator.add]


StateFn = Callable[[AgentState], Any]


@dataclass
class Runtime:
    llm: BaseChatModel
    tools: Mapping[str, BaseTool]


# ---------------------------------------------------------------------------- helpers


def llm_view(result: dict[str, Any]) -> str:
    """What the LLM sees of a ToolResult: data or error, never timing/attempt metadata."""
    view: dict[str, Any] = {"ok": result.get("ok", False)}
    if result.get("ok"):
        view["data"] = result.get("data")
    else:
        err = result.get("error") or {}
        view["error"] = {"code": err.get("code"), "message": err.get("message")}
    return json.dumps(view, sort_keys=True)


def parse_tool_output(raw: Any) -> dict[str, Any]:
    """Normalise what langchain-mcp-adapters returns into the ToolResult dict."""
    if isinstance(raw, tuple):  # (content, artifact)
        raw = raw[0]
    if isinstance(raw, list):
        texts = [b.get("text", "") if isinstance(b, dict) else str(b) for b in raw]
        raw = "".join(texts)
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(str(raw))
    except json.JSONDecodeError:
        return {"ok": False, "error": {"code": "INTERNAL", "message": str(raw)[:300]}, "meta": {}}
    return parsed if isinstance(parsed, dict) else {"ok": True, "data": parsed, "meta": {}}


async def invoke_tool(
    rt: Runtime, phase: str, name: str, args: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Call an MCP tool; return (ToolResult dict, trace event)."""
    start = time.perf_counter()
    tool = rt.tools.get(name)
    if tool is None:
        result: dict[str, Any] = {
            "ok": False,
            "error": {"code": "INVALID_INPUT", "message": f"tool {name} not available"},
            "meta": {},
        }
    else:
        try:
            result = parse_tool_output(await tool.ainvoke(args))
        except Exception as exc:  # noqa: BLE001 - transport failure must not kill the run
            result = {
                "ok": False,
                "error": {"code": "INTERNAL", "message": f"{type(exc).__name__}: {exc}"},
                "meta": {},
            }
    meta = result.get("meta") or {}
    err = result.get("error") or {}
    event = {
        "phase": phase,
        "kind": "tool",
        "tool": name,
        "args": args,
        "ok": bool(result.get("ok")),
        "error_code": err.get("code"),
        "attempts": meta.get("attempts"),
        "auth_refreshes": meta.get("auth_refreshes", 0),
        "errors_seen": meta.get("errors_seen", []),
        "latency_ms": round((time.perf_counter() - start) * 1000, 1),
        "output": llm_view(result),
    }
    return result, event


# --------------------------------------------------------------------------- archetypes


@dataclass
class NodeSpec:
    name: str

    def build(self, rt: Runtime) -> Callable[[AgentState], Any]:
        raise NotImplementedError


@dataclass
class ToolStep(NodeSpec):
    tool: str = ""
    args: StateFn = field(default=lambda s: {})
    store_as: str = ""

    def build(self, rt: Runtime) -> Callable[[AgentState], Any]:
        async def node(state: AgentState) -> dict[str, Any]:
            args = self.args(state)
            result, event = await invoke_tool(rt, self.name, self.tool, args)
            outputs = dict(state.get("outputs", {}))
            outputs[self.store_as] = result.get("data") if result.get("ok") else None
            update: dict[str, Any] = {
                "outputs": outputs,
                "trace": [event],
                "evidence": [
                    {"phase": self.name, "tool": self.tool, "args": args, "result": event["output"]}
                ],
            }
            if self.store_as == "ticket":
                update["ticket"] = outputs["ticket"]
            return update

        return node


@dataclass
class ToolLoop(NodeSpec):
    tools: tuple[str, ...] = ()
    instruction: str = ""
    context: StateFn = field(default=lambda s: "")
    max_rounds: int = 4

    def build(self, rt: Runtime) -> Callable[[AgentState], Any]:
        allowed = [rt.tools[t] for t in self.tools if t in rt.tools]
        bound = rt.llm.bind_tools(allowed)

        async def node(state: AgentState) -> dict[str, Any]:
            msgs: list[BaseMessage] = [
                SystemMessage(self.instruction),
                HumanMessage(str(self.context(state))),
            ]
            trace: list[dict[str, Any]] = []
            evidence: list[dict[str, Any]] = []
            for round_no in range(1, self.max_rounds + 1):
                ai = await bound.ainvoke(msgs)
                assert isinstance(ai, AIMessage)
                trace.append(
                    {
                        "phase": self.name,
                        "kind": "llm",
                        "round": round_no,
                        "tool_calls": [tc["name"] for tc in ai.tool_calls],
                    }
                )
                msgs.append(ai)
                if not ai.tool_calls:
                    break
                for tc in ai.tool_calls:
                    if tc["name"] not in self.tools:
                        out = json.dumps(
                            {
                                "ok": False,
                                "error": {
                                    "code": "INVALID_INPUT",
                                    "message": f"{tc['name']} is not allowed in phase {self.name}",
                                },
                            }
                        )
                        trace.append(
                            {
                                "phase": self.name,
                                "kind": "tool",
                                "tool": tc["name"],
                                "args": tc["args"],
                                "ok": False,
                                "error_code": "NOT_ALLOWED",
                                "output": out,
                            }
                        )
                    else:
                        _, event = await invoke_tool(rt, self.name, tc["name"], tc["args"])
                        out = event["output"]
                        trace.append(event)
                        evidence.append(
                            {
                                "phase": self.name,
                                "tool": tc["name"],
                                "args": tc["args"],
                                "result": out,
                            }
                        )
                    msgs.append(ToolMessage(content=out, tool_call_id=tc["id"] or tc["name"]))
            return {"trace": trace, "evidence": evidence}

        return node


@dataclass
class Classify(NodeSpec):
    schema: type[BaseModel] = BaseModel
    instruction: str = ""
    context: StateFn = field(default=lambda s: "")
    output_key: str = "classification"

    def build(self, rt: Runtime) -> Callable[[AgentState], Any]:
        structured = rt.llm.with_structured_output(self.schema, method="function_calling")

        async def node(state: AgentState) -> dict[str, Any]:
            out = await structured.ainvoke(
                [SystemMessage(self.instruction), HumanMessage(str(self.context(state)))]
            )
            assert isinstance(out, BaseModel)
            value = out.model_dump(mode="json")
            return {
                self.output_key: value,
                "trace": [{"phase": self.name, "kind": "llm", "output": value}],
            }

        return node


@dataclass
class Validate(NodeSpec):
    checks: tuple[tuple[str, Callable[[AgentState], str | None]], ...] = ()
    blocking: frozenset[str] = frozenset()

    def build(self, rt: Runtime) -> Callable[[AgentState], Any]:
        async def node(state: AgentState) -> dict[str, Any]:
            issues = {name: msg for name, fn in self.checks if (msg := fn(state))}
            passed = not (set(issues) & self.blocking)
            value = {"passed": passed, "issues": issues}
            return {
                "validation": value,
                "trace": [{"phase": self.name, "kind": "validate", **value}],
            }

        return node


@dataclass
class Route(Classify):
    """A Classify whose output field ``route_field`` selects the next node."""

    route_field: str = "route"
    output_key: str = "decision"


@dataclass
class Generate(NodeSpec):
    instruction: str = ""
    context: StateFn = field(default=lambda s: "")
    output_key: str = "answer"

    def build(self, rt: Runtime) -> Callable[[AgentState], Any]:
        async def node(state: AgentState) -> dict[str, Any]:
            ai = await rt.llm.ainvoke(
                [SystemMessage(self.instruction), HumanMessage(str(self.context(state)))]
            )
            text = ai.content if isinstance(ai.content, str) else json.dumps(ai.content)
            return {
                self.output_key: text,
                "trace": [{"phase": self.name, "kind": "llm", "chars": len(text)}],
            }

        return node


@dataclass
class Static(NodeSpec):
    """Write fixed values into state (e.g. a fallback decision)."""

    values: StateFn = field(default=lambda s: {})

    def build(self, rt: Runtime) -> Callable[[AgentState], Any]:
        async def node(state: AgentState) -> dict[str, Any]:
            vals = dict(self.values(state))
            return {**vals, "trace": [{"phase": self.name, "kind": "static", **vals}]}

        return node


# ------------------------------------------------------------------------- workflow spec


@dataclass
class Branch:
    """Conditional edge: ``selector(state)`` returns a key of ``targets``."""

    selector: Callable[[AgentState], str]
    targets: dict[str, str]


@dataclass
class WorkflowSpec:
    name: str
    nodes: list[NodeSpec]
    entry: str
    edges: list[tuple[str, str]] = field(default_factory=list)
    branches: dict[str, Branch] = field(default_factory=dict)

    def validate(self) -> None:
        names = {n.name for n in self.nodes}
        if len(names) != len(self.nodes):
            raise ValueError("duplicate node names")
        refs = {self.entry} | {a for a, _ in self.edges} | {b for _, b in self.edges}
        refs |= set(self.branches)
        for br in self.branches.values():
            refs |= set(br.targets.values())
        unknown = refs - names - {END}
        if unknown:
            raise ValueError(f"edges reference unknown nodes: {sorted(unknown)}")
        sources = {a for a, _ in self.edges} | set(self.branches)
        dangling = names - sources
        if dangling:
            raise ValueError(f"nodes without outgoing edges: {sorted(dangling)}")


def compile_workflow(spec: WorkflowSpec, rt: Runtime) -> CompiledStateGraph[Any, Any, Any, Any]:
    spec.validate()
    graph: StateGraph[AgentState] = StateGraph(AgentState)
    for node in spec.nodes:
        action: Any = node.build(rt)
        graph.add_node(node.name, action)
    graph.add_edge(START, spec.entry)
    for a, b in spec.edges:
        graph.add_edge(a, b)
    for src, br in spec.branches.items():
        targets = br.targets

        def pick(state: AgentState, _br: Branch = br) -> str:
            return _br.targets.get(_br.selector(state), _br.targets.get("*", END))

        graph.add_conditional_edges(src, pick, list(set(targets.values())))
    return graph.compile()
