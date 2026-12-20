# Playbook: patterns from building this

1. **Return envelopes, not exceptions, from tools.** An exception that reaches the LLM
   framework either kills the run or turns into an opaque string. A typed
   `{ok, data, error{code, retryable}}` lets the agent reason about failure ("directory said
   NOT_FOUND: escalate to identity_access") and lets the evaluator attribute it.

2. **Decide retryability by error code, in one place.** Timeouts, 5xx and truncated payloads
   retry. Bad input and not-found never do. Auth gets its own path (refresh once, re-send)
   instead of blind retries, so a bad secret fails fast as `AUTH_FAILED`.

3. **Make fault injection deterministic.** Hashing `(seed, tool, args, attempt)` instead of
   using a shared RNG makes fault runs reproducible under concurrency, and makes "with vs
   without retries" a fair comparison: both see the same first-attempt faults.

4. **Inject at the boundary that has the behaviour you want to test.** A 401 injected at the
   HTTP layer drives the real token-refresh code against the real token endpoint. A
   "malformed" fault truncates the body, so the real parser and validators catch it.

5. **Keep volatile data out of prompts.** Latency, attempt counts and timestamps in tool output
   would make every LLM call unique. Splitting "LLM view" from "trace view" is what makes
   responses cacheable and CI evals free and deterministic.

6. **Declare the graph; don't wire it.** Archetypes (ToolStep, ToolLoop, Classify, Validate,
   Route, Generate) cover every phase here. A spec validator catches dangling edges before
   LangGraph does, with a clearer message.

7. **Allow-list tools per phase.** The enrich phase cannot escalate and the policy phase
   cannot look up employees. A refused call is traced as `NOT_ALLOWED`, which is itself a
   useful agent-quality signal.

8. **Score deterministically first.** Route, team, tool recall and required facts give pass/fail
   without a judge. Facts are drawn from the seed data, so a correct-sounding answer cannot pass
   without retrieving them.

9. **Attribute every failure.** Ordering matters: check tool errors first (the agent saw
   degraded evidence), then data gaps (the fact exists nowhere in the outputs), then blame
   the agent. The reasons list is what makes a regression report actionable.

10. **Gate on cases, not averages.** An average can hold steady while different cases flip.
    The CI gate fails on any pass → fail case and names its cause.

11. **Measure the resilience layer on its own.** An oracle tool plan under faults separates
    "the wrappers recovered" from "the LLM worked around missing data", and costs nothing to
    run.
