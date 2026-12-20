"""Deterministic per-case scoring and failure attribution."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

Cause = Literal["agent", "tool", "data"]

# Error codes that mean the tool layer itself failed (vs. a legitimate empty answer).
TOOL_FAILURE_CODES = frozenset(
    {"TIMEOUT", "UPSTREAM_UNAVAILABLE", "AUTH_FAILED", "MALFORMED_DATA", "INTERNAL"}
)


class GoldenCase(BaseModel):
    case_id: str
    ticket_id: str
    scenario: str
    category: str
    expected_route: str
    expected_team: str | None
    expected_tools: list[str]
    required_facts: list[str]


def load_golden(path: Path) -> list[GoldenCase]:
    return [GoldenCase.model_validate_json(line) for line in path.read_text().splitlines() if line]


class CaseScore(BaseModel):
    route_correct: bool
    team_correct: bool
    tool_precision: float
    tool_recall: float
    missing_tools: list[str]
    extra_tools: list[str]
    fact_coverage: float
    missing_facts: list[str]
    task_success: bool


class Attribution(BaseModel):
    cause: Cause
    reasons: list[str]


def _norm(text: str) -> str:
    return text.lower().replace("_", " ")


def tool_events(trace: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in trace if e.get("kind") == "tool"]


def score_case(case: GoldenCase, state: dict[str, Any]) -> CaseScore:
    decision = state.get("decision") or {}
    called = {e["tool"] for e in tool_events(state.get("trace", []))}
    expected = set(case.expected_tools)
    hit = called & expected
    precision = len(hit) / len(called) if called else 0.0
    recall = len(hit) / len(expected) if expected else 1.0
    answer = _norm(state.get("answer") or "")
    missing_facts = [f for f in case.required_facts if _norm(f) not in answer]
    coverage = 1 - len(missing_facts) / len(case.required_facts) if case.required_facts else 1.0
    route_ok = decision.get("route") == case.expected_route
    team_ok = case.expected_team is None or decision.get("team") == case.expected_team
    return CaseScore(
        route_correct=route_ok,
        team_correct=team_ok,
        tool_precision=round(precision, 4),
        tool_recall=round(recall, 4),
        missing_tools=sorted(expected - called),
        extra_tools=sorted(called - expected),
        fact_coverage=round(coverage, 4),
        missing_facts=missing_facts,
        task_success=route_ok and team_ok and recall == 1.0 and not missing_facts,
    )


def attribute_failure(case: GoldenCase, state: dict[str, Any], score: CaseScore) -> Attribution:
    """Label a failed case's root cause from its trace.

    1. tool  - a tool call ended in a tool-layer error (timeout, 5xx, auth, malformed,
               internal) after retries; the agent was working from degraded evidence.
    2. data  - every expected tool was called and none failed, but a required fact appears
               in no tool output: the source data does not contain what the case needs.
    3. agent - the evidence was available and correct, yet the agent chose the wrong route
               or team, skipped a required tool, or omitted a fact it had retrieved.
    """
    events = tool_events(state.get("trace", []))
    failed = [e for e in events if not e["ok"] and e.get("error_code") in TOOL_FAILURE_CODES]
    if failed:
        return Attribution(
            cause="tool",
            reasons=sorted({f"{e['tool']}:{e['error_code']}" for e in failed}),
        )
    outputs = _norm(" ".join(str(e.get("output", "")) for e in events))
    absent = [f for f in score.missing_facts if _norm(f) not in outputs]
    if absent and not score.missing_tools:
        return Attribution(cause="data", reasons=[f"fact_not_in_any_source:{f}" for f in absent])
    reasons: list[str] = []
    decision = state.get("decision") or {}
    if not score.route_correct:
        reasons.append(f"wrong_route:{decision.get('route')}!={case.expected_route}")
    if not score.team_correct:
        reasons.append(f"wrong_team:{decision.get('team')}!={case.expected_team}")
    reasons += [f"missed_tool:{t}" for t in score.missing_tools]
    reasons += [f"omitted_fact:{f}" for f in score.missing_facts if f not in absent]
    reasons += [f"fact_unavailable_after_missed_tool:{f}" for f in absent]
    return Attribution(cause="agent", reasons=reasons)


def summarize(cases: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(cases)

    def mean(key: str) -> float:
        return round(sum(c["score"][key] for c in cases) / n, 4) if n else 0.0

    def rate(key: str) -> float:
        return round(sum(bool(c["score"][key]) for c in cases) / n, 4) if n else 0.0

    team_cases = [c for c in cases if c["expected_team"]]
    causes: dict[str, int] = {"agent": 0, "tool": 0, "data": 0}
    errored = sum(1 for c in cases if c.get("error"))
    by_scenario: dict[str, list[int]] = {}
    tool_calls = tool_errors = retries = refreshes = 0
    errors_by_code: dict[str, int] = {}
    for c in cases:
        if c["failure"]:
            cause = c["failure"]["cause"]
            causes[cause] = causes.get(cause, 0) + 1
        s = by_scenario.setdefault(c["scenario"], [0, 0])
        s[0] += int(c["score"]["task_success"])
        s[1] += 1
        for e in tool_events(c["trace"]):
            tool_calls += 1
            retries += max(0, (e.get("attempts") or 1) - 1)
            refreshes += e.get("auth_refreshes") or 0
            if not e["ok"]:
                tool_errors += 1
                code = str(e.get("error_code"))
                errors_by_code[code] = errors_by_code.get(code, 0) + 1
    return {
        "cases": n,
        "errored_cases": errored,
        "task_success_rate": rate("task_success"),
        "passed": sum(bool(c["score"]["task_success"]) for c in cases),
        "route_accuracy": rate("route_correct"),
        "team_accuracy": round(
            sum(c["score"]["team_correct"] for c in team_cases) / len(team_cases), 4
        )
        if team_cases
        else None,
        "tool_precision": mean("tool_precision"),
        "tool_recall": mean("tool_recall"),
        "fact_coverage": mean("fact_coverage"),
        "failures_by_cause": causes,
        "by_scenario": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_scenario.items())},
        "tool_calls": tool_calls,
        "tool_calls_failed": tool_errors,
        "tool_errors_by_code": dict(sorted(errors_by_code.items())),
        "retries": retries,
        "auth_refreshes": refreshes,
    }


def dumps(obj: Any) -> str:
    return json.dumps(obj, indent=2, sort_keys=False, default=str)
