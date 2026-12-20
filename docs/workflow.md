# Workflow steps

`triage_workflow()` in `agent/workflow.py` declares the graph. `compile_workflow()` builds it.
State (`AgentState`) holds `ticket`, `classification`, `decision`, `validation`, `outputs`,
`answer`, plus two append-only lists: `evidence` (tool results shown to later phases) and
`trace` (every LLM, tool and validation event, used for scoring and attribution).

| # | Node | Archetype | Reads | Writes | Tools |
|---|---|---|---|---|---|
| 1 | `intake` | ToolStep | `ticket_id` | `ticket` | get_ticket |
| 2 | `check_intake` | Validate (blocking) | `ticket` | `validation` | — |
| 3 | `classify` | Classify → `Classification` | ticket | `classification` (category, priority, services, recurrence, own-device) | — |
| 4 | `enrich` | ToolLoop, ≤4 rounds | ticket, classification | `evidence` | lookup_employee, list_assets, check_service_status, search_tickets |
| 5 | `policy` | ToolLoop, ≤3 rounds | + evidence | `evidence` | search_policies, get_policy |
| 6 | `check_evidence` | Validate (advisory) | trace | `validation.issues` (requester lookup, unknown requester, no policy text, tool failures) | — |
| 7 | `decide` | Route → `Decision` | everything above | `decision` (route, team, priority, policy_ids, rationale) | — |
| 8 | `escalate` | ToolStep | decision | `outputs.escalation` | create_escalation |
| 9 | `fallback` | Static | — | `decision.route = needs_human` | — |
| 10 | `summarize` | Generate | everything | `answer` | — |

Branches:

* `check_intake`: `ok` → classify, `fail` (ticket missing or failed to load) → fallback.
* `decide`: `escalate` and `security_incident` → escalate; anything else → summarize.

Routes: `auto_resolve`, `escalate`, `known_outage`, `security_incident`, `out_of_scope`. Teams:
`desktop_support`, `identity_access`, `app_support`, `network_ops`, `security_ops`.

## Enrichment rules (part of the enrich prompt)

1. Always `lookup_employee` for the requester.
2. Company hardware or lost/stolen device → `list_assets`.
3. Named service not working → `check_service_status` (for wifi, with the requester's site:
   the outage is site-specific).
4. Requester says it happened before → `search_tickets`.
5. Nothing else.

The golden set's `expected_tools` encode the same rules, so tool precision measures discipline
and recall measures coverage.

## The degraded variant

`triage_workflow("degraded")` is a deliberately worse change. It is shaped like a plausible
"token-saving refactor" and exists to show that the regression gate catches agent changes:

* the enrichment rules are dropped from the enrich prompt, and
* the policy phase may only `search_policies`; `get_policy` is removed, so the agent never reads
  a resolution path.

`check_evidence` flags the missing policy text. The decision is still made, which is the point:
the eval, not a crash, has to catch it.

## Adding a phase

```python
nodes.append(ToolLoop(name="asset_history", tools=("list_assets",),
                      instruction="…", context=_enrich_ctx, max_rounds=2))
edges = [..., ("enrich", "asset_history"), ("asset_history", "policy")]
```

`WorkflowSpec.validate()` rejects dangling or unknown nodes before compiling.
