"""Diff two eval runs and gate on regressions.

    python -m enterprise_agent.eval.compare BASELINE.json CANDIDATE.json \
        [--md out.md] [--json out.json] [--fail-on-regression] [--tolerance 0.0]

A *regressed case* passed in the baseline and fails in the candidate; it is reported with
the candidate's attributed cause (agent / tool / data). With ``--fail-on-regression``
the exit code is 1 if any case regressed or task success dropped by more than tolerance.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

METRICS = (
    "task_success_rate",
    "route_accuracy",
    "team_accuracy",
    "tool_precision",
    "tool_recall",
    "fact_coverage",
)


def compare(base: dict[str, Any], cand: dict[str, Any]) -> dict[str, Any]:
    b_cases = {c["case_id"]: c for c in base["cases"]}
    c_cases = {c["case_id"]: c for c in cand["cases"]}
    regressed, fixed = [], []
    for cid in sorted(b_cases.keys() & c_cases.keys()):
        b_ok = b_cases[cid]["score"]["task_success"]
        c_ok = c_cases[cid]["score"]["task_success"]
        if b_ok and not c_ok:
            f = c_cases[cid]["failure"] or {}
            regressed.append(
                {"case_id": cid, "cause": f.get("cause"), "reasons": f.get("reasons", [])}
            )
        elif c_ok and not b_ok:
            fixed.append(cid)
    by_cause: dict[str, int] = {"agent": 0, "tool": 0, "data": 0}
    for r in regressed:
        by_cause[r["cause"]] = by_cause.get(r["cause"], 0) + 1
    deltas = {}
    for m in METRICS:
        bv, cv = base["summary"].get(m), cand["summary"].get(m)
        deltas[m] = {
            "baseline": bv,
            "candidate": cv,
            "delta": None if bv is None or cv is None else round(cv - bv, 4),
        }
    return {
        "baseline": base["run"]["name"],
        "candidate": cand["run"]["name"],
        "metrics": deltas,
        "regressed": regressed,
        "regressed_by_cause": by_cause,
        "fixed": fixed,
        "missing_in_candidate": sorted(b_cases.keys() - c_cases.keys()),
    }


def to_markdown(d: dict[str, Any]) -> str:
    lines = [
        f"## `{d['baseline']}` → `{d['candidate']}`",
        "",
        "| metric | baseline | candidate | Δ |",
        "|---|---:|---:|---:|",
    ]
    for m, v in d["metrics"].items():
        delta = "" if v["delta"] is None else f"{v['delta']:+.4f}"
        lines.append(f"| {m} | {v['baseline']} | {v['candidate']} | {delta} |")
    lines += [
        "",
        f"**Regressed cases: {len(d['regressed'])}** "
        f"(by cause: {d['regressed_by_cause']}) · fixed: {len(d['fixed'])}",
        "",
    ]
    if d["regressed"]:
        lines += ["| case | cause | reasons |", "|---|---|---|"]
        for r in d["regressed"]:
            lines.append(f"| {r['case_id']} | {r['cause']} | {'; '.join(r['reasons'])} |")
    if d["fixed"]:
        lines += ["", "Fixed: " + ", ".join(d["fixed"])]
    return "\n".join(lines) + "\n"


def is_regression(d: dict[str, Any], tolerance: float) -> bool:
    drop = d["metrics"]["task_success_rate"]["delta"] or 0.0
    return bool(d["regressed"]) or bool(d["missing_in_candidate"]) or drop < -tolerance


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("baseline")
    p.add_argument("candidate")
    p.add_argument("--md")
    p.add_argument("--json")
    p.add_argument("--fail-on-regression", action="store_true")
    p.add_argument("--tolerance", type=float, default=0.0)
    a = p.parse_args()
    d = compare(json.loads(Path(a.baseline).read_text()), json.loads(Path(a.candidate).read_text()))
    md = to_markdown(d)
    print(md)
    if a.md:
        Path(a.md).write_text(md)
    if a.json:
        Path(a.json).write_text(json.dumps(d, indent=2) + "\n")
    if a.fail_on_regression and is_regression(d, a.tolerance):
        print("REGRESSION DETECTED", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
