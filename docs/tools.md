# Tool interactions

All tools live in one FastMCP server (`enterprise_agent.mcp_server`, stdio transport). The
implementations are in `mcp_server/toolkit.py` and contain no MCP code, so they are unit-tested
directly. `server.py` only declares typed signatures (pydantic `Field` descriptions, `Literal`
enums for `team` and `priority`), and those become the JSON schemas the LLM sees.

## Call lifecycle

```mermaid
sequenceDiagram
    participant A as Agent node (ToolStep / ToolLoop)
    participant C as langchain-mcp-adapters
    participant S as MCP server (FastMCP)
    participant R as call_tool_safely
    participant U as Source (SQLite / KB API)
    A->>C: tool.ainvoke(args)
    C->>S: tools/call (JSON-RPC over stdio)
    S->>R: Toolkit.<tool>(args)
    loop attempt = 1..max_attempts
        R->>U: unit of work (wait_for timeout_s)
        alt success
            U-->>R: rows / JSON → pydantic model
        else retryable (TIMEOUT, UPSTREAM_UNAVAILABLE, MALFORMED_DATA)
            R->>R: sleep U(0, min(max, base·2^(attempt-1)))
        else non-retryable (NOT_FOUND, INVALID_INPUT, AUTH_FAILED)
            R-->>R: stop
        end
    end
    R-->>S: ToolResult {ok, data | error, meta}
    S-->>C: text content (JSON)
    C-->>A: parsed envelope → trace event + LLM view
```

## Resilience layer (`resilience.py`)

| Concern | Implementation | Default |
|---|---|---|
| Timeout | `asyncio.wait_for` per attempt | 2.0 s (`EA_TOOL_TIMEOUT_S`) |
| Retries | only on retryable codes | 4 attempts (`EA_MAX_ATTEMPTS`) |
| Backoff | exponential with full jitter | base 0.05 s, cap 0.8 s |
| Auth | `TokenProvider` caches the token and refreshes 30 s before expiry; on 401 it force-refreshes once and re-sends | on |
| Errors | `ToolError(code, message)` inside sources; any other exception → `INTERNAL`; nothing escapes | — |
| Idempotent writes | `create_escalation` uses a deterministic ID + `UNIQUE(ticket_id)`; a repeat returns `created: false` | — |
| Kill switch | `EA_RESILIENCE=off` → 1 attempt, no 401 refresh (used to measure the layer's value) | on |

## Auth integration (KB API)

`POST /oauth/token` (form: `grant_type=client_credentials`, `client_id`, `client_secret`)
returns `{access_token, token_type: Bearer, expires_in}`. Data endpoints need
`Authorization: Bearer …`. `POST /admin/revoke` invalidates every token, which lets tests force
a genuine 401 and check the refresh path (`tests/test_mcp_server.py` does this against a real
uvicorn process; `tests/test_tools.py` does it in-process). By default the server reaches the
KB in-process through `httpx.ASGITransport`, with the same HTTP semantics and no port. Set
`EA_KB_URL` to use a running server.

## Fault injection (`faults.py`)

`EA_FAULTS="5xx=0.15,latency=0.05,401=0.1,malformed=0.05"` sets per-attempt probabilities.
Each decision is `sha256(seed|tool|key|attempt)`, so it is reproducible, independent of
concurrency, and identical across resilience on and off for attempt 1.

| Fault | SQLite sources | KB API (HTTP boundary) |
|---|---|---|
| `5xx` | "database is locked" → UPSTREAM_UNAVAILABLE | synthetic 503 |
| `latency` | sleep past the timeout → TIMEOUT | sleep past the timeout → TIMEOUT |
| `401` | not applicable (not injected) | synthetic 401 → real token refresh against `/oauth/token` |
| `malformed` | row with key fields dropped → pydantic fails → MALFORMED_DATA | body truncated mid-JSON → MALFORMED_DATA |

## What the LLM sees vs. what the trace keeps

`llm_view()` passes `{"ok", "data"}` or `{"ok", "error": {code, message}}` to the model. The
trace event also records `attempts`, `errors_seen`, `auth_refreshes` and `latency_ms`. Keeping
volatile metadata out of prompts is what makes the LLM response cache, and so the offline CI
eval, deterministic.
