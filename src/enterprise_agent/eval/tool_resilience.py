"""Tool-layer resilience benchmark (no LLM involved).

For every golden case, replay its *oracle* tool plan (the expected tool calls with the
correct arguments) against the real MCP server over stdio, with fault injection on, once
with the resilience layer (retries + backoff + 401 refresh) and once without. Repeated
over several fault seeds. This isolates how much the tool wrappers alone recover.

    python -m enterprise_agent.eval.tool_resilience \
        --faults "5xx=0.15,latency=0.05,401=0.1,malformed=0.05" --seeds 0,1,2
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path
from typing import Any

from enterprise_agent.agent.runtime import mcp_tools
from enterprise_agent.agent.templates import parse_tool_output
from enterprise_agent.config import GOLDEN_PATH, REPO_ROOT, SEED_DIR
from enterprise_agent.eval.scoring import GoldenCase, load_golden
from enterprise_agent.seed import build_databases

# Scenario -> (service checked, policy read, escalation team) for the oracle plan.
SCENARIO_ORACLE: dict[str, tuple[str | None, str]] = {
    "password_reset": (None, "KB-101"),
    "mfa_new_phone": (None, "KB-102"),
    "vpn_setup": (None, "KB-103"),
    "software_install": (None, "KB-104"),
    "printer_setup": (None, "KB-105"),
    "hw_in_warranty": (None, "KB-106"),
    "hw_old_laptop": (None, "KB-113"),
    "app_access": (None, "KB-107"),
    "shared_mailbox": (None, "KB-114"),
    "erp_outage": ("erp", "KB-112"),
    "app_defect": ("git", "KB-111"),
    "wifi_outage_site": ("wifi", "KB-115"),
    "wifi_no_outage": ("wifi", "KB-115"),
    "phishing": (None, "KB-109"),
    "lost_laptop": (None, "KB-108"),
    "personal_device": (None, "KB-110"),
    "recurring_dock": (None, "KB-106"),
    "unknown_requester": (None, "KB-107"),
}


def oracle_plan(
    case: GoldenCase, ticket: dict[str, Any], site: str | None
) -> list[tuple[str, dict[str, Any]]]:
    service, policy = SCENARIO_ORACLE[case.scenario]
    rid = ticket["requester_id"]
    plan: list[tuple[str, dict[str, Any]]] = [
        ("get_ticket", {"ticket_id": case.ticket_id}),
        ("lookup_employee", {"employee_id": rid}),
    ]
    if "list_assets" in case.expected_tools:
        plan.append(("list_assets", {"employee_id": rid}))
    if "check_service_status" in case.expected_tools and service:
        args: dict[str, Any] = {"service": service}
        if service == "wifi":
            args["site"] = site
        plan.append(("check_service_status", args))
    if "search_tickets" in case.expected_tools:
        plan.append(("search_tickets", {"requester_id": rid, "query": "dock disconnect"}))
    plan.append(("search_policies", {"query": ticket["subject"]}))
    plan.append(("get_policy", {"policy_id": policy}))
    if case.expected_team:
        plan.append(
            (
                "create_escalation",
                {
                    "ticket_id": case.ticket_id,
                    "team": case.expected_team,
                    "priority": "P3",
                    "reason": "oracle plan",
                },
            )
        )
    return plan


async def run_config(faults: str, seed: str, resilience: bool, name: str) -> dict[str, Any]:
    cases = load_golden(GOLDEN_PATH)
    tickets = {t["ticket_id"]: t for t in json.loads((SEED_DIR / "tickets.json").read_text())}
    emps = {e["employee_id"]: e for e in json.loads((SEED_DIR / "employees.json").read_text())}
    data_dir = REPO_ROOT / "var" / "runs" / name
    build_databases(data_dir)
    env = {
        "EA_DATA_DIR": str(data_dir),
        "EA_FAULTS": faults,
        "EA_FAULT_SEED": seed,
        "EA_RESILIENCE": "on" if resilience else "off",
    }
    calls: list[dict[str, Any]] = []
    case_ok: list[bool] = []
    async with mcp_tools(env) as tools:
        sem = asyncio.Semaphore(8)

        async def one(case: GoldenCase) -> None:
            t = tickets[case.ticket_id]
            site = emps.get(t["requester_id"], {}).get("site")
            ok_all = True
            async with sem:
                for tool, args in oracle_plan(case, t, site):
                    t0 = time.perf_counter()
                    r = parse_tool_output(await tools[tool].ainvoke(args))
                    err = (r.get("error") or {}).get("code")
                    # NOT_FOUND for the unverified requester is the correct answer.
                    ok = bool(r.get("ok")) or err == "NOT_FOUND"
                    meta = r.get("meta") or {}
                    calls.append(
                        {
                            "case": case.case_id,
                            "tool": tool,
                            "ok": ok,
                            "error": err,
                            "attempts": meta.get("attempts"),
                            "auth_refreshes": meta.get("auth_refreshes", 0),
                            "errors_seen": meta.get("errors_seen", []),
                            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                        }
                    )
                    ok_all = ok_all and ok
            case_ok.append(ok_all)

        await asyncio.gather(*(one(c) for c in cases))
    injected = sum(len(c["errors_seen"]) for c in calls)
    lat = sorted(c["latency_ms"] for c in calls)
    return {
        "name": name,
        "faults": faults,
        "seed": seed,
        "resilience": resilience,
        "tool_calls": len(calls),
        "tool_calls_ok": sum(c["ok"] for c in calls),
        "tool_call_success_rate": round(sum(c["ok"] for c in calls) / len(calls), 4),
        "cases": len(case_ok),
        "cases_all_calls_ok": sum(case_ok),
        "case_success_rate": round(sum(case_ok) / len(case_ok), 4),
        "faults_observed": injected,
        "retries": sum(max(0, (c["attempts"] or 1) - 1) for c in calls),
        "auth_refreshes": sum(c["auth_refreshes"] for c in calls),
        "final_errors_by_code": _count(c["error"] for c in calls if not c["ok"]),
        "latency_ms_p50": statistics.median(lat),
        "latency_ms_p95": lat[int(0.95 * (len(lat) - 1))],
        "calls": calls,
    }


def _count(items: Any) -> dict[str, int]:
    out: dict[str, int] = {}
    for i in items:
        out[str(i)] = out.get(str(i), 0) + 1
    return dict(sorted(out.items()))


async def main_async(faults: str, seeds: list[str], out: Path) -> dict[str, Any]:
    runs = []
    for seed in seeds:
        for resilience in (True, False):
            name = f"tools-seed{seed}-{'on' if resilience else 'off'}"
            runs.append(await run_config(faults, seed, resilience, name))
    agg: dict[str, Any] = {}
    for mode in (True, False):
        rs = [r for r in runs if r["resilience"] is mode]
        key = "resilience_on" if mode else "resilience_off"
        agg[key] = {
            "tool_calls": sum(r["tool_calls"] for r in rs),
            "tool_calls_ok": sum(r["tool_calls_ok"] for r in rs),
            "tool_call_success_rate": round(
                sum(r["tool_calls_ok"] for r in rs) / sum(r["tool_calls"] for r in rs), 4
            ),
            "cases": sum(r["cases"] for r in rs),
            "cases_all_calls_ok": sum(r["cases_all_calls_ok"] for r in rs),
            "case_success_rate": round(
                sum(r["cases_all_calls_ok"] for r in rs) / sum(r["cases"] for r in rs), 4
            ),
            "retries": sum(r["retries"] for r in rs),
            "auth_refreshes": sum(r["auth_refreshes"] for r in rs),
        }
    report = {
        "faults": faults,
        "seeds": seeds,
        "aggregate": agg,
        "runs": [{k: v for k, v in r.items() if k != "calls"} for r in runs],
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "tool_resilience.json").write_text(json.dumps(report, indent=2) + "\n")
    (out / "tool_resilience_calls.json").write_text(
        json.dumps({r["name"]: r["calls"] for r in runs}, indent=1) + "\n"
    )
    return report


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--faults", default="5xx=0.15,latency=0.05,401=0.1,malformed=0.05")
    p.add_argument("--seeds", default="0,1,2")
    p.add_argument("--out", default=str(REPO_ROOT / "results" / "tool_resilience"))
    a = p.parse_args()
    report = asyncio.run(main_async(a.faults, a.seeds.split(","), Path(a.out)))
    print(json.dumps({"aggregate": report["aggregate"], "runs": report["runs"]}, indent=2))


if __name__ == "__main__":
    main()
