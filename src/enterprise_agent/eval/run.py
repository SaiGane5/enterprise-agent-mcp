"""Run the golden dataset through the agent and write a results file.

    python -m enterprise_agent.eval.run --model gpt-4o-mini --name gpt-4o-mini
    python -m enterprise_agent.eval.run --model gpt-4o-mini --cache replay   # offline (CI)
    python -m enterprise_agent.eval.run --model gpt-4o-mini --variant degraded --name degraded
    python -m enterprise_agent.eval.run --faults "5xx=0.15,latency=0.05,401=0.1,malformed=0.05" \
        --resilience off --name faults-noretry

Outputs ``<out>/<name>.json`` (summary + per-case scores, attribution and full trace) and
``<out>/<name>.csv`` (one row per case).
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from enterprise_agent.agent.llm import CacheMode, LLMCache, estimate_cost_usd, make_llm
from enterprise_agent.agent.runtime import mcp_tools, run_ticket
from enterprise_agent.agent.templates import Runtime, compile_workflow
from enterprise_agent.agent.workflow import Variant, triage_workflow
from enterprise_agent.config import GOLDEN_PATH, REPO_ROOT
from enterprise_agent.eval.scoring import (
    GoldenCase,
    attribute_failure,
    dumps,
    load_golden,
    score_case,
    summarize,
)
from enterprise_agent.seed import build_databases

CACHE_DIR = REPO_ROOT / "cache" / "llm"


def _git_sha() -> str | None:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


async def run_suite(
    *,
    model: str,
    variant: Variant,
    cache_mode: CacheMode,
    faults: str,
    fault_seed: str,
    resilience: bool,
    name: str,
    limit: int | None,
    concurrency: int,
    case_filter: str | None = None,
) -> dict[str, Any]:
    cases: list[GoldenCase] = load_golden(GOLDEN_PATH)
    if case_filter:
        cases = [c for c in cases if case_filter in c.case_id]
    if limit:
        cases = cases[:limit]
    data_dir = REPO_ROOT / "var" / "runs" / name
    build_databases(data_dir)
    cache = LLMCache.open(CACHE_DIR / f"{model}.jsonl", cache_mode)
    llm = make_llm(model, cache)
    env = {
        "EA_DATA_DIR": str(data_dir),
        "EA_FAULTS": faults,
        "EA_FAULT_SEED": fault_seed,
        "EA_RESILIENCE": "on" if resilience else "off",
    }
    started = time.perf_counter()
    results: list[dict[str, Any]] = []
    async with mcp_tools(env) as tools:
        graph = compile_workflow(triage_workflow(variant), Runtime(llm=llm, tools=tools))
        sem = asyncio.Semaphore(concurrency)

        async def one(case: GoldenCase) -> dict[str, Any]:
            async with sem:
                t0 = time.perf_counter()
                error = None
                try:
                    state = await run_ticket(graph, case.ticket_id)
                except Exception as exc:  # noqa: BLE001 - record and keep going
                    state = {"trace": [], "decision": {}, "answer": ""}
                    error = f"{type(exc).__name__}: {exc}"
                score = score_case(case, state)
                failure = None
                if not score.task_success:
                    failure = attribute_failure(case, state, score).model_dump()
                    if error:
                        # The run crashed (e.g. LLM API unreachable): not an agent verdict.
                        failure = {"cause": "llm_api_error", "reasons": [error[:300]]}
                return {
                    "case_id": case.case_id,
                    "scenario": case.scenario,
                    "ticket_id": case.ticket_id,
                    "expected_route": case.expected_route,
                    "expected_team": case.expected_team,
                    "decision": state.get("decision"),
                    "answer": state.get("answer"),
                    "score": score.model_dump(),
                    "failure": failure,
                    "error": error,
                    "latency_s": round(time.perf_counter() - t0, 2),
                    "trace": state.get("trace", []),
                }

        results = await asyncio.gather(*(one(c) for c in cases))
    duration = round(time.perf_counter() - started, 1)
    return {
        "run": {
            "name": name,
            "model": model,
            "variant": variant,
            "faults": faults or None,
            "fault_seed": fault_seed,
            "resilience": resilience,
            "cache_mode": cache_mode,
            "git_sha": _git_sha(),
            "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "duration_s": duration,
            "llm_usage_this_run": cache.usage.as_dict(),
            "est_api_cost_usd_this_run": estimate_cost_usd(model, cache.usage),
        },
        "summary": summarize(results),
        "cases": results,
    }


def write_outputs(report: dict[str, Any], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    name = report["run"]["name"]
    path = out_dir / f"{name}.json"
    path.write_text(dumps(report) + "\n")
    with (out_dir / f"{name}.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "case_id",
                "scenario",
                "task_success",
                "route",
                "expected_route",
                "team",
                "expected_team",
                "tool_precision",
                "tool_recall",
                "fact_coverage",
                "failure_cause",
                "failure_reasons",
            ]
        )
        for c in report["cases"]:
            d = c["decision"] or {}
            f = c["failure"] or {}
            s = c["score"]
            w.writerow(
                [
                    c["case_id"],
                    c["scenario"],
                    s["task_success"],
                    d.get("route"),
                    c["expected_route"],
                    d.get("team"),
                    c["expected_team"],
                    s["tool_precision"],
                    s["tool_recall"],
                    s["fact_coverage"],
                    f.get("cause", ""),
                    ";".join(f.get("reasons", [])),
                ]
            )
    return path


def main() -> None:
    # A repo-local .env (gitignored) wins over a stale shell OPENAI_API_KEY.
    load_dotenv(REPO_ROOT / ".env", override=True)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--model", default="gpt-4o-mini")
    p.add_argument("--variant", choices=["baseline", "degraded"], default="baseline")
    p.add_argument("--cache", choices=["record", "replay", "off"], default="record")
    p.add_argument("--faults", default="")
    p.add_argument("--fault-seed", default="0")
    p.add_argument("--resilience", choices=["on", "off"], default="on")
    p.add_argument("--name")
    p.add_argument("--out", default=str(REPO_ROOT / "results" / "runs"))
    p.add_argument("--limit", type=int)
    p.add_argument("--cases", help="substring filter on case_id")
    p.add_argument("--concurrency", type=int, default=6)
    a = p.parse_args()
    name = a.name or f"{a.model}-{a.variant}"
    report = asyncio.run(
        run_suite(
            model=a.model,
            variant=a.variant,
            cache_mode=a.cache,
            faults=a.faults,
            fault_seed=a.fault_seed,
            resilience=a.resilience == "on",
            name=name,
            limit=a.limit,
            concurrency=a.concurrency,
            case_filter=a.cases,
        )
    )
    path = write_outputs(report, Path(a.out))
    print(json.dumps({"results": str(path), **report["run"], **report["summary"]}, indent=2))
    if report["summary"]["errored_cases"]:
        print(
            f"WARNING: {report['summary']['errored_cases']} case(s) crashed; this run is "
            "not a valid measurement. Re-run (cached calls are reused).",
            file=sys.stderr,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
