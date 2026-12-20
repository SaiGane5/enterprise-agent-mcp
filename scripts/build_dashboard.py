"""Build docs/index.html: a static showcase dashboard generated from the code and the
committed results. Nothing on the page is typed by hand. Workflow nodes come from the
spec, tools from the live MCP server's tool list, tests from pytest collection, numbers
from results/*.json.

    uv run python scripts/build_dashboard.py
"""

from __future__ import annotations

import asyncio
import html
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from enterprise_agent.agent.templates import Classify, Generate, Route, Static, ToolLoop, ToolStep
from enterprise_agent.agent.workflow import triage_workflow
from enterprise_agent.config import GOLDEN_PATH, REPO_ROOT, SEED_DIR
from enterprise_agent.mcp_server.server import build_server

OUT = REPO_ROOT / "docs" / "index.html"
REPO_URL = "https://github.com/SaiGane5/enterprise-agent-mcp"


def workflow_rows() -> tuple[list[dict[str, Any]], list[list[str]]]:
    spec = triage_workflow("baseline")
    degraded = {n.name: n for n in triage_workflow("degraded").nodes}
    rows = []
    for n in spec.nodes:
        tools: list[str] = []
        if isinstance(n, ToolStep):
            tools = [n.tool]
        elif isinstance(n, ToolLoop):
            tools = list(n.tools)
        kind = type(n).__name__
        detail = ""
        if isinstance(n, ToolStep):
            detail = "deterministic MCP call, args from state"
        elif isinstance(n, ToolLoop):
            detail = f"LLM picks from allow-list, ≤{n.max_rounds} rounds"
        elif isinstance(n, Route):
            detail = f"structured output → {n.schema.__name__}; selects branch"
        elif isinstance(n, Classify):
            detail = f"structured output → {n.schema.__name__}"
        elif isinstance(n, Generate):
            detail = "final resolution note"
        elif isinstance(n, Static):
            detail = "ticket unreadable → needs_human"
        elif kind == "Validate":
            checks = [c[0] for c in n.checks]  # type: ignore[attr-defined]
            detail = "checks: " + ", ".join(checks)
        d = degraded[n.name]
        changed = (
            isinstance(d, ToolLoop)
            and isinstance(n, ToolLoop)
            and (d.tools != n.tools or d.instruction != n.instruction)
        )
        rows.append(
            {
                "name": n.name,
                "archetype": kind,
                "tools": tools,
                "detail": detail,
                "degraded_changed": changed,
            }
        )
    edges = [[a, b] for a, b in spec.edges]
    for src, br in spec.branches.items():
        for k, v in br.targets.items():
            edges.append([src, f"{v} ({k})"])
    return rows, edges


def tool_rows() -> list[dict[str, Any]]:
    tools = asyncio.run(build_server().list_tools())
    rows = []
    for t in tools:
        props = t.inputSchema.get("properties", {})
        req = set(t.inputSchema.get("required", []))
        args = []
        for name, p in props.items():
            typ = p.get("type") or "|".join(x.get("type", "") for x in p.get("anyOf", []))
            if "enum" in p:
                typ = "enum"
            args.append(f"{name}{'' if name in req else '?'}: {typ}")
        rows.append({"name": t.name, "description": t.description or "", "args": args})
    return rows


def test_rows() -> dict[str, list[str]]:
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    by_file: dict[str, list[str]] = {}
    for line in out.splitlines():
        if "::" in line:
            f, name = line.split("::", 1)
            by_file.setdefault(f.replace("tests/", ""), []).append(name)
    return by_file


def load_json(path: Path) -> Any:
    return json.loads(path.read_text()) if path.exists() else None


def agent_runs() -> list[dict[str, Any]]:
    order = [
        "gpt-4o-mini",
        "gpt-4.1-mini",
        "degraded",
        "faults-resilience-on",
        "faults-resilience-off",
    ]
    runs = []
    paths = sorted(
        (REPO_ROOT / "results" / "runs").glob("*.json"),
        key=lambda p: (order.index(p.stem) if p.stem in order else 99, p.stem),
    )
    for p in paths:
        r = json.loads(p.read_text())
        if "summary" in r and "run" in r:
            runs.append(
                {"file": str(p.relative_to(REPO_ROOT)), "run": r["run"], "summary": r["summary"]}
            )
    return runs


def diffs() -> list[dict[str, Any]]:
    out = []
    for p in sorted((REPO_ROOT / "results" / "diffs").glob("*.json")):
        d = json.loads(p.read_text())
        d["file"] = str(p.relative_to(REPO_ROOT)).replace(".json", ".md")
        out.append(d)
    return out


def main() -> None:
    nodes, edges = workflow_rows()
    golden = [json.loads(line) for line in GOLDEN_PATH.read_text().splitlines() if line]
    tickets = {t["ticket_id"]: t for t in json.loads((SEED_DIR / "tickets.json").read_text())}
    for g in golden:
        g["subject"] = tickets[g["ticket_id"]]["subject"]
        g["body"] = tickets[g["ticket_id"]]["body"]
    res = load_json(REPO_ROOT / "results" / "tool_resilience" / "tool_resilience.json")
    calls_all = load_json(REPO_ROOT / "results" / "tool_resilience" / "tool_resilience_calls.json")
    calls = {k: v for k, v in (calls_all or {}).items() if k.startswith("tools-seed0-")}
    counts = {
        "seed": {
            n: len(json.loads((SEED_DIR / n).read_text()))
            for n in (
                "employees.json",
                "assets.json",
                "policies.json",
                "tickets.json",
                "service_status.json",
            )
        },
    }
    data = {
        "repo": REPO_URL,
        "nodes": nodes,
        "edges": edges,
        "tools": tool_rows(),
        "tests": test_rows(),
        "golden": golden,
        "resilience": res,
        "diffs": diffs(),
        "calls": calls,
        "agent_runs": agent_runs(),
        "counts": counts,
    }
    template = (REPO_ROOT / "scripts" / "dashboard_template.html").read_text()
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    OUT.write_text(template.replace("__DATA__", blob).replace("__REPO__", html.escape(REPO_URL)))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
