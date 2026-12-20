# enterprise-agent-mcp

An IT-helpdesk triage agent built with **LangGraph**. It works against synthetic enterprise data
sources through **MCP (Model Context Protocol) tool wrappers**. The repo also includes a
golden-dataset **evaluation harness** that attributes each failure to agent, tool or data, and
**CI** that runs lint, strict typing, tests and an offline regression gate.

Everything is local and synthetic: no real people, companies or credentials.

**Dashboard:** https://saigane5.github.io/enterprise-agent-mcp/ is a one-page tour of the workflow,
tools, fault-injection results, golden set and tests. It is generated from the code and the
committed results by `scripts/build_dashboard.py`.

> **Status of results.** The tool-layer resilience benchmark below comes from real runs, and its
> raw output is committed. The LLM agent evals (model comparison, degraded-agent regression, and
> faults end-to-end) have **not been run yet**: the OpenAI account available while building this
> had no API credits. Those rows say *not run*. They will be filled in only from committed raw
> outputs of real runs.

## Architecture

```mermaid
flowchart LR
    subgraph Agent["LangGraph agent (agent/workflow.py)"]
        direction TB
        intake[intake<br/>ToolStep] --> ci{check_intake<br/>Validate}
        ci -- ok --> classify[classify<br/>Classify]
        ci -- fail --> fallback[fallback<br/>Static]
        classify --> enrich[enrich<br/>ToolLoop]
        enrich --> policy[policy<br/>ToolLoop]
        policy --> ce[check_evidence<br/>Validate]
        ce --> decide{decide<br/>Route}
        decide -- escalate / security_incident --> escalate[escalate<br/>ToolStep]
        decide -- auto_resolve / known_outage / out_of_scope --> summarize[summarize<br/>Generate]
        escalate --> summarize
        fallback --> summarize
    end
    Agent -- "langchain-mcp-adapters<br/>(stdio)" --> MCP
    subgraph MCP["MCP server (FastMCP): 8 tools"]
        R["resilience layer<br/>timeout · retry + backoff + jitter<br/>401 → token refresh · structured errors<br/>fault injection (EA_FAULTS)"]
    end
    R --> T[(tickets.db<br/>SQLite)]
    R --> D[(directory.db<br/>employees + assets)]
    R --> S[(status.db<br/>service incidents)]
    R -- "OAuth2 client credentials" --> KB["Policy KB REST API<br/>(FastAPI)"]
    Agent -. "OpenAI chat (cached:<br/>record / replay)" .-> LLM[(LLM)]
```

## How phases are built from templates

Nodes are never hand-wired. [`agent/templates.py`](src/enterprise_agent/agent/templates.py)
defines six reusable node **archetypes** plus a `WorkflowSpec` (nodes, edges, conditional
branches) that `compile_workflow()` turns into a LangGraph `StateGraph`. The spec is checked
first: it rejects unknown edge targets, duplicate node names and nodes with no outgoing edge.

| Archetype | What it does | Used for |
|---|---|---|
| `ToolStep` | deterministic MCP call; args derived from state | `intake` (get_ticket), `escalate` (create_escalation) |
| `ToolLoop` | LLM picks among an **allow-listed** tool subset, bounded rounds; disallowed calls are refused and traced | `enrich`, `policy` |
| `Classify` | structured LLM output to a pydantic schema | `classify` |
| `Validate` | deterministic checks → `passed` + `issues`; blocking checks drive branches | `check_intake`, `check_evidence` |
| `Route` | `Classify` whose field selects the next node | `decide` |
| `Generate` | free-text LLM output | `summarize` |

The triage workflow ([`agent/workflow.py`](src/enterprise_agent/agent/workflow.py)) is about 60
lines of declarations. A new phase is one more `NodeSpec` and one more edge. See
[docs/workflow.md](docs/workflow.md).

## MCP tool contracts

Every tool returns the same envelope and never raises to the agent:

```json
{"ok": true, "data": {...}, "error": null,
 "meta": {"tool": "get_policy", "attempts": 2, "latency_ms": 41.3, "auth_refreshes": 1,
          "errors_seen": ["UPSTREAM_UNAVAILABLE"]}}
```

The agent's LLM sees only `ok` with `data` or `error` (`templates.llm_view`). Timing and attempt
metadata go to the trace, which keeps prompts deterministic and cacheable.

| Tool | Source | Args | Returns | Notable errors |
|---|---|---|---|---|
| `get_ticket` | tickets.db | `ticket_id` | ticket | NOT_FOUND |
| `search_tickets` | tickets.db | `requester_id, query, limit≤20` | prior resolved tickets | INVALID_INPUT |
| `lookup_employee` | directory.db | `employee_id` | employee + manager name, site, VIP | NOT_FOUND (e.g. contractors) |
| `list_assets` | directory.db | `employee_id` | assets + `in_warranty`, `age_years` | MALFORMED_DATA |
| `check_service_status` | status.db | `service, site?` | status rows + active incident IDs | NOT_FOUND |
| `search_policies` | KB API (OAuth2) | `query, limit≤10` | ranked policy hits | AUTH_FAILED |
| `get_policy` | KB API (OAuth2) | `policy_id` | full policy + resolution path | NOT_FOUND, AUTH_FAILED |
| `create_escalation` | tickets.db (write) | `ticket_id, team, priority, reason` | escalation (idempotent per ticket) | INVALID_INPUT |

Retryable codes: `TIMEOUT`, `UPSTREAM_UNAVAILABLE`, `MALFORMED_DATA`. `AUTH_FAILED` triggers one
token refresh and re-send instead of a backoff retry. Details are in
[docs/tools.md](docs/tools.md).

## Results

### Tool-layer resilience under fault injection (real runs, no LLM)

`python -m enterprise_agent.eval.tool_resilience` replays each golden case's *oracle* tool plan
(the expected calls with correct arguments) against the real MCP server over stdio. Faults per
call attempt: `5xx=0.15, latency=0.05, 401=0.1, malformed=0.05`. It runs fault seeds 0, 1 and 2,
each with the resilience layer on and off. Fault decisions are deterministic per
(seed, tool, args, attempt), so both modes see identical first-attempt faults.

| Resilience layer | Tool calls OK | Tool-call success | Cases with every call OK | Case success | Retries | 401 refreshes |
|---|---:|---:|---:|---:|---:|---:|
| **on** (4 attempts, backoff + jitter, refresh) | 1023 / 1026 | **99.71%** | 201 / 204 | **98.53%** | 334 | 58 |
| **off** (single attempt, no refresh) | 720 / 1026 | 70.18% | 38 / 204 | 18.63% | 0 | 0 |

Source: [`results/tool_resilience/tool_resilience.json`](results/tool_resilience/tool_resilience.json),
`aggregate` block. Per-seed rows are in `runs`, and every individual call is in
`tool_resilience_calls.json`. With resilience on, the 3 calls that still failed were
`UPSTREAM_UNAVAILABLE` after 4 attempts. With it off, the final errors were 147
`UPSTREAM_UNAVAILABLE`, 60 `TIMEOUT`, 51 `AUTH_FAILED` and 48 `MALFORMED_DATA`.

### Agent evaluation on the golden set (68 cases)

| Run | Model | Task success | Route acc. | Tool P / R | Fact coverage | Source |
|---|---|---|---|---|---|---|
| baseline | gpt-4o-mini | not run | not run | not run | not run | — |
| model update | gpt-4.1-mini | not run | not run | not run | not run | — |
| degraded agent change | gpt-4o-mini | not run | not run | not run | not run | — |
| faults, resilience on / off | gpt-4o-mini | not run | not run | not run | not run | — |

These need OpenAI API credit. The commands are under [Reproduce](#reproduce). Each run writes
`results/runs/<name>.json/.csv`. `eval.compare` produces the regression diff by attributed
cause.

## Evaluation design

* **Golden dataset**: [`data/golden/triage_golden.jsonl`](data/golden/triage_golden.jsonl) has
  68 cases across 18 scenarios and 5 routes. Each case has the expected route, expected team,
  expected tool set and required facts (policy IDs, asset tags, incident IDs, manager names,
  prior ticket IDs). It is generated deterministically by
  [`scripts/generate_seed.py`](scripts/generate_seed.py), and a test checks that it reproduces
  byte for byte.
* **Deterministic scoring first**: route accuracy, team accuracy, tool-call precision and
  recall over tool names, and required-fact coverage of the final answer. **Task success**
  means right route, right team, recall = 1 and all facts present. An LLM judge is not used for
  pass/fail.
* **Failure attribution** (from the trace, per failed case):
  `tool` if any call ended in a tool-layer error after retries; `data` if all expected tools
  ran cleanly but a required fact is in no tool output; otherwise `agent` (wrong route or team,
  missed tool, or a fact retrieved but omitted). See [docs/evaluation.md](docs/evaluation.md).
* **Regression gate**: `eval.compare BASE CAND --fail-on-regression` exits 1 if any case that
  passed in the baseline fails in the candidate, listing each one with its attributed cause.
* **Offline CI eval**: LLM responses are cached in `cache/llm/<model>.jsonl`, keyed by the
  canonical messages and bound tools. CI replays the cache (`--cache replay`), so it needs no
  API key, and gates against `results/baseline/`. That job is skipped until a baseline from a
  real run is committed.

## Reproduce

```bash
uv sync --frozen
uv run pytest -q                       # unit, MCP stdio, KB over HTTP, faults, workflow
uv run ruff check src tests scripts && uv run mypy
uv run python -m enterprise_agent.eval.tool_resilience    # table above, no API key
```

Agent evals need an `OPENAI_API_KEY`, read from a gitignored `.env`:

```bash
uv run python -m enterprise_agent.eval.run --model gpt-4o-mini  --name gpt-4o-mini
uv run python -m enterprise_agent.eval.run --model gpt-4.1-mini --name gpt-4.1-mini
uv run python -m enterprise_agent.eval.run --model gpt-4o-mini --variant degraded --name degraded
uv run python -m enterprise_agent.eval.run --model gpt-4o-mini --name faults-on \
    --faults "5xx=0.15,latency=0.05,401=0.1,malformed=0.05"
uv run python -m enterprise_agent.eval.run --model gpt-4o-mini --name faults-off \
    --faults "5xx=0.15,latency=0.05,401=0.1,malformed=0.05" --resilience off
uv run python -m enterprise_agent.eval.compare results/runs/gpt-4o-mini.json \
    results/runs/gpt-4.1-mini.json --md results/diff-model.md
```

Run pieces by hand:

```bash
uv run python -m enterprise_agent.kb_api --port 8008      # KB API (OAuth2) on localhost
EA_KB_URL=http://127.0.0.1:8008 uv run python -m enterprise_agent.mcp_server   # MCP over stdio
```

## Layout

```
src/enterprise_agent/
  config.py, faults.py, resilience.py     settings, deterministic fault injection, retry/timeout
  sources/                                SQLite sources, KB client + OAuth2 token provider
  kb_api/                                 FastAPI policy KB with client-credentials tokens
  mcp_server/                             FastMCP server + Toolkit (tool implementations)
  agent/                                  templates (archetypes), workflow spec, LLM cache, runtime
  eval/                                   run, scoring + attribution, compare, tool_resilience
data/seed, data/golden                    synthetic sources and golden set (generated)
results/                                  raw outputs backing every number in this README
docs/                                     tool interactions, workflow steps, evaluation, playbook
```

License: MIT.
