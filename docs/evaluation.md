# Evaluation

## Golden dataset

`data/golden/triage_golden.jsonl` has 68 cases from `scripts/generate_seed.py`, across 18
scenarios with 2–4 phrasings each. Each row:

```json
{"case_id": "hw_old_laptop_1", "ticket_id": "T-3025", "scenario": "hw_old_laptop",
 "category": "hardware", "expected_route": "escalate", "expected_team": "desktop_support",
 "expected_tools": ["create_escalation", "get_policy", "get_ticket", "list_assets",
                    "lookup_employee", "search_policies"],
 "required_facts": ["LT-4127", "KB-113", "desktop_support"]}
```

Facts are taken from the seed data (the requester's actual laptop tag, their actual manager's
name, the prior ticket ID that `search_tickets` must find), so a fact can only be present if
the agent retrieved it. Harder cases need cross-referencing. Wi-Fi tickets are `known_outage`
only when the requester's site has the active incident (Bangalore); otherwise they are
`escalate → network_ops`. Contractors are absent from the directory and must be escalated to
`identity_access`.

## Scoring (`eval/scoring.py`)

| Metric | Definition |
|---|---|
| route accuracy | `decision.route == expected_route` |
| team accuracy | over cases with an expected team |
| tool precision / recall | over the *set* of tool names called vs `expected_tools` (macro-averaged) |
| fact coverage | share of `required_facts` found in the final answer (case-insensitive; `_` ≡ space) |
| **task success** | route ✓ and team ✓ and recall = 1 and coverage = 1 |

Precision is reported but does not gate success: an extra lookup costs latency, not
correctness.

## Failure attribution

Applied in order to every failed case, using only the trace:

1. **tool**: some call ended with `TIMEOUT`, `UPSTREAM_UNAVAILABLE`, `AUTH_FAILED`,
   `MALFORMED_DATA` or `INTERNAL` after retries. `NOT_FOUND` is not a tool failure; it is a
   legitimate answer.
2. **data**: every expected tool was called with no tool failure, but a required fact is in
   no tool output: the sources lack what the case needs (or the golden label is wrong).
3. **agent**: the evidence was there. The reasons list says which: `wrong_route`, `wrong_team`,
   `missed_tool:<t>`, `omitted_fact:<f>` (retrieved but left out of the answer),
   `fact_unavailable_after_missed_tool:<f>`.

A case whose run crashed (for example, the LLM API was unreachable) is labelled
`llm_api_error`, never `agent`. The run summary counts `errored_cases`, and `eval.run` exits
with status 2 if any case crashed, so a broken run can't be mistaken for a model result.

## Regression reports

`python -m enterprise_agent.eval.compare BASE.json CAND.json --md diff.md --fail-on-regression`
prints the metric deltas and every case that went pass → fail with its attributed cause and
reasons, plus fixed cases. It exits 1 when any case regressed, any case is missing, or task
success fell by more than `--tolerance`.

Use cases:

* **Agent code change**: run the candidate branch, compare with the baseline file.
* **LLM model version update**: run the same code with `--model <new>`, compare.
* **Tool or infra change**: run with `--faults …`, with `--resilience on` and `off`.

## Offline CI

`agent/llm.py` subclasses `ChatOpenAI` with a content-addressed cache keyed on model,
temperature, canonical messages (type, text, tool calls, tool-call IDs) and request kwargs
(bound tool schemas, tool_choice). Message IDs and response metadata are excluded. `record`
fills the cache, `replay` raises `CacheMiss` instead of calling the API, and `off` bypasses it.
Because tool outputs are deterministic and metadata never reaches the prompt, a replayed run
reproduces the recorded run exactly. CI then compares it with `results/baseline/`.

## Tool-layer resilience benchmark

`eval/tool_resilience.py` measures the wrappers in isolation: an oracle plan per golden case,
over stdio, under faults, with resilience on and off, over several seeds. Results are in
`results/tool_resilience/`.
