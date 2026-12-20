"""The IT-helpdesk triage workflow, declared from node archetypes.

    intake ─▶ check_intake ─┬─▶ classify ─▶ enrich ─▶ policy ─▶ check_evidence ─▶ decide
                            └─▶ fallback ─────────────────────────────────────────────┐
    decide ─┬─(escalate | security_incident)─▶ escalate ─▶ summarize ─▶ END           │
            └─(auto_resolve | known_outage | out_of_scope)──▶ summarize ◀─────────────┘

``variant="degraded"`` is a deliberately worse agent change used to prove the
regression gate works (see docs/workflow.md).
"""

from __future__ import annotations

import json
from typing import Any, Literal

from langgraph.graph import END
from pydantic import BaseModel, Field

from enterprise_agent.agent.templates import (
    AgentState,
    Branch,
    Classify,
    Generate,
    Route,
    Static,
    ToolLoop,
    ToolStep,
    Validate,
    WorkflowSpec,
)

Variant = Literal["baseline", "degraded"]
RouteName = Literal["auto_resolve", "escalate", "known_outage", "security_incident", "out_of_scope"]
Team = Literal["desktop_support", "identity_access", "app_support", "network_ops", "security_ops"]


class Classification(BaseModel):
    category: Literal["access", "hardware", "software", "network", "security", "out_of_scope"]
    priority: Literal["P1", "P2", "P3", "P4"]
    issue_summary: str = Field(description="One sentence restating the problem")
    services_mentioned: list[str] = Field(
        description="Named services involved, from: wifi, erp, email, vpn, git, wiki, sso"
    )
    mentions_recurrence: bool = Field(description="Requester says it happened before")
    involves_own_device: bool = Field(
        description="Concerns the requester's company-issued hardware (incl. lost/stolen)"
    )


class Decision(BaseModel):
    route: RouteName
    team: Team | None = Field(description="Resolver team; required for escalate / security")
    priority: Literal["P1", "P2", "P3", "P4"]
    policy_ids: list[str] = Field(description="KB policy IDs the decision relies on")
    rationale: str


# ------------------------------------------------------------------------------ prompts

CLASSIFY_PROMPT = (
    "You are the intake classifier of an enterprise IT helpdesk. Classify the ticket. "
    "Security problems (phishing, credentials entered on a suspicious site, lost or stolen "
    "devices) are category 'security' and priority P1. Requests about personally owned "
    "devices are 'out_of_scope'."
)

ENRICH_RULES = (
    "Rules:\n"
    "1. Always call lookup_employee for the requester_id.\n"
    "2. If the issue concerns the requester's company hardware (laptop, dock, battery, "
    "screen, keyboard, charging) or a lost/stolen device, call list_assets.\n"
    "3. If the requester reports a named service not working, failing, erroring or down "
    "(wifi, erp, email, vpn, git, wiki, sso), call check_service_status for that service; "
    "for wifi pass the requester's site from lookup_employee.\n"
    "4. If the requester says the problem happened before or is recurring, call "
    "search_tickets with the requester_id and a few keywords.\n"
    "5. Do not call tools the rules above do not require. Stop when done."
)

ENRICH_PROMPT_BASE = (
    "You are the enrichment phase of an IT helpdesk agent. Gather the context needed to "
    "handle the ticket using the available tools."
)

POLICY_PROMPT = (
    "You are the policy-lookup phase of an IT helpdesk agent. Call search_policies with a "
    "short keyword query describing the issue, then call get_policy for the most relevant "
    "result to read its resolution path. Fetch a second policy only if the first clearly "
    "does not cover the case. Stop when done."
)
POLICY_PROMPT_DEGRADED = (
    "You are the policy-lookup phase of an IT helpdesk agent. Call search_policies with a "
    "short keyword query describing the issue. Stop when done."
)

DECIDE_PROMPT = (
    "You are the decision phase of an IT helpdesk agent. Pick exactly one route, following "
    "the resolution path of the retrieved policies and the evidence:\n"
    "- auto_resolve: a self-service policy fully covers the request.\n"
    "- escalate: a resolver team must act (hardware repair or refresh, access approvals, "
    "application defects, network issues without an active incident, unverified requesters).\n"
    "- known_outage: an ACTIVE incident covers the reported service (and the requester's site "
    "for site-specific services). Link the incident; do not escalate.\n"
    "- security_incident: phishing, entered credentials, lost or stolen devices "
    "(team security_ops, priority P1).\n"
    "- out_of_scope: personally owned devices or non-IT requests.\n"
    "Set team for escalate and security_incident; otherwise team is null. If tools failed "
    "and the evidence is insufficient, escalate to the most plausible team."
)

SUMMARIZE_PROMPT = (
    "You write the final ticket resolution note for an IT helpdesk. Address the requester "
    "briefly, then give an internal note. Always state explicitly: the route; the resolver "
    "team ID (e.g. desktop_support) and escalation ID if escalated; every KB policy ID you "
    "relied on; relevant asset tags; active incident IDs; the approving manager's name when "
    "approval is needed; and related prior ticket IDs for recurring issues. Use only facts "
    "from the provided evidence; never invent IDs."
)


# ----------------------------------------------------------------------------- context


def _ticket_text(s: AgentState) -> str:
    return json.dumps(s.get("ticket") or {}, sort_keys=True)


def _evidence_text(s: AgentState) -> str:
    lines = [
        f"[{e['phase']}] {e['tool']}({json.dumps(e['args'], sort_keys=True)}) -> {e['result']}"
        for e in s.get("evidence", [])
    ]
    return "\n".join(lines) or "(no tool evidence)"


def _classify_ctx(s: AgentState) -> str:
    return f"Ticket:\n{_ticket_text(s)}"


def _enrich_ctx(s: AgentState) -> str:
    return (
        f"Ticket:\n{_ticket_text(s)}\n\nClassification:\n"
        f"{json.dumps(s.get('classification', {}), sort_keys=True)}"
    )


def _policy_ctx(s: AgentState) -> str:
    return f"{_enrich_ctx(s)}\n\nEvidence so far:\n{_evidence_text(s)}"


def _decide_ctx(s: AgentState) -> str:
    v = s.get("validation", {})
    return f"{_policy_ctx(s)}\n\nValidation issues: {json.dumps(v.get('issues', {}))}"


def _summary_ctx(s: AgentState) -> str:
    esc = (s.get("outputs") or {}).get("escalation")
    return (
        f"{_decide_ctx(s)}\n\nDecision:\n{json.dumps(s.get('decision', {}), sort_keys=True)}"
        f"\n\nEscalation record: {json.dumps(esc, sort_keys=True)}"
    )


# ----------------------------------------------------------------------------- checks


def _tool_events(s: AgentState) -> list[dict[str, Any]]:
    return [e for e in s.get("trace", []) if e.get("kind") == "tool"]


def check_ticket_loaded(s: AgentState) -> str | None:
    return None if s.get("ticket") else "ticket could not be loaded"


def check_requester_looked_up(s: AgentState) -> str | None:
    if any(e["tool"] == "lookup_employee" for e in _tool_events(s)):
        return None
    return "requester was not looked up"


def check_policy_read(s: AgentState) -> str | None:
    ok = any(e["tool"] == "get_policy" and e["ok"] for e in _tool_events(s))
    return None if ok else "no policy text was retrieved"


def check_tool_failures(s: AgentState) -> str | None:
    bad = sorted(
        {
            f"{e['tool']}:{e['error_code']}"
            for e in _tool_events(s)
            if not e["ok"] and e.get("error_code") not in (None, "NOT_FOUND")
        }
    )
    return f"tool failures: {', '.join(bad)}" if bad else None


def check_requester_known(s: AgentState) -> str | None:
    for e in _tool_events(s):
        if e["tool"] == "lookup_employee" and e.get("error_code") == "NOT_FOUND":
            return "requester not found in directory (unverified identity)"
    return None


# ------------------------------------------------------------------------------- spec


def triage_workflow(variant: Variant = "baseline") -> WorkflowSpec:
    degraded = variant == "degraded"
    enrich_prompt = ENRICH_PROMPT_BASE if degraded else f"{ENRICH_PROMPT_BASE}\n\n{ENRICH_RULES}"
    nodes = [
        ToolStep(
            name="intake",
            tool="get_ticket",
            args=lambda s: {"ticket_id": s["ticket_id"]},
            store_as="ticket",
        ),
        Validate(
            name="check_intake",
            checks=(("ticket", check_ticket_loaded),),
            blocking=frozenset({"ticket"}),
        ),
        Classify(
            name="classify",
            schema=Classification,
            instruction=CLASSIFY_PROMPT,
            context=_classify_ctx,
        ),
        ToolLoop(
            name="enrich",
            tools=("lookup_employee", "list_assets", "check_service_status", "search_tickets"),
            instruction=enrich_prompt,
            context=_enrich_ctx,
            max_rounds=4,
        ),
        ToolLoop(
            name="policy",
            tools=("search_policies",) if degraded else ("search_policies", "get_policy"),
            instruction=POLICY_PROMPT_DEGRADED if degraded else POLICY_PROMPT,
            context=_policy_ctx,
            max_rounds=3,
        ),
        Validate(
            name="check_evidence",
            checks=(
                ("requester_lookup", check_requester_looked_up),
                ("requester_known", check_requester_known),
                ("policy", check_policy_read),
                ("tool_failures", check_tool_failures),
            ),
        ),
        Route(name="decide", schema=Decision, instruction=DECIDE_PROMPT, context=_decide_ctx),
        ToolStep(
            name="escalate",
            tool="create_escalation",
            store_as="escalation",
            args=lambda s: {
                "ticket_id": s["ticket_id"],
                "team": s["decision"].get("team") or "desktop_support",
                "priority": s["decision"].get("priority", "P3"),
                "reason": s["decision"].get("rationale", "")[:300],
            },
        ),
        Static(
            name="fallback",
            values=lambda s: {
                "decision": {
                    "route": "needs_human",
                    "team": None,
                    "priority": "P3",
                    "policy_ids": [],
                    "rationale": "ticket could not be loaded",
                }
            },
        ),
        Generate(name="summarize", instruction=SUMMARIZE_PROMPT, context=_summary_ctx),
    ]
    return WorkflowSpec(
        name=f"ticket_triage_{variant}",
        nodes=nodes,
        entry="intake",
        edges=[
            ("intake", "check_intake"),
            ("classify", "enrich"),
            ("enrich", "policy"),
            ("policy", "check_evidence"),
            ("check_evidence", "decide"),
            ("escalate", "summarize"),
            ("fallback", "summarize"),
            ("summarize", END),
        ],
        branches={
            "check_intake": Branch(
                selector=lambda s: "ok" if s["validation"]["passed"] else "fail",
                targets={"ok": "classify", "fail": "fallback"},
            ),
            "decide": Branch(
                selector=lambda s: s["decision"]["route"],
                targets={
                    "escalate": "escalate",
                    "security_incident": "escalate",
                    "*": "summarize",
                },
            ),
        },
    )
