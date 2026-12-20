"""Retry, timeout and structured-error plumbing shared by every MCP tool wrapper.

Tool wrappers never let exceptions escape to the agent: every call returns a
:class:`ToolResult` with either ``data`` or a typed ``error``.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import BaseModel

from enterprise_agent.faults import current_attempt


class ErrorCode(StrEnum):
    TIMEOUT = "TIMEOUT"
    UPSTREAM_UNAVAILABLE = "UPSTREAM_UNAVAILABLE"  # 5xx / database busy
    AUTH_FAILED = "AUTH_FAILED"
    MALFORMED_DATA = "MALFORMED_DATA"
    NOT_FOUND = "NOT_FOUND"
    INVALID_INPUT = "INVALID_INPUT"
    INTERNAL = "INTERNAL"


RETRYABLE: frozenset[ErrorCode] = frozenset(
    {ErrorCode.TIMEOUT, ErrorCode.UPSTREAM_UNAVAILABLE, ErrorCode.MALFORMED_DATA}
)


class ToolError(Exception):
    """Raised inside a source adapter; converted to a structured result at the edge."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    @property
    def retryable(self) -> bool:
        return self.code in RETRYABLE


class ErrorInfo(BaseModel):
    code: ErrorCode
    message: str
    retryable: bool


class CallMeta(BaseModel):
    tool: str
    attempts: int
    latency_ms: float
    auth_refreshes: int = 0
    errors_seen: list[ErrorCode] = []


class ToolResult(BaseModel):
    ok: bool
    data: Any = None
    error: ErrorInfo | None = None
    meta: CallMeta


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 4
    base_delay_s: float = 0.05
    max_delay_s: float = 0.8
    timeout_s: float = 2.0

    def backoff(self, attempt: int, rng: random.Random) -> float:
        """Exponential backoff with full jitter: U(0, min(max, base * 2**(attempt-1)))."""
        cap = min(self.max_delay_s, self.base_delay_s * (2 ** (attempt - 1)))
        return rng.uniform(0, cap)


@dataclass
class CallStats:
    auth_refreshes: int = 0


async def call_tool_safely(
    tool: str,
    fn: Callable[[CallStats], Awaitable[Any]],
    policy: RetryPolicy,
    rng: random.Random | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> ToolResult:
    """Run ``fn`` with per-attempt timeout and retries on retryable errors.

    Always returns a ToolResult; unexpected exceptions become ``INTERNAL`` errors.
    """
    rng = rng or random.Random()
    stats = CallStats()
    errors: list[ErrorCode] = []
    start = time.perf_counter()
    last: ToolError | None = None
    attempt = 0
    for attempt in range(1, policy.max_attempts + 1):
        token = current_attempt.set(attempt)
        try:
            data = await asyncio.wait_for(fn(stats), timeout=policy.timeout_s)
            return ToolResult(
                ok=True,
                data=data,
                meta=_meta(tool, attempt, start, stats, errors),
            )
        except TimeoutError:
            last = ToolError(ErrorCode.TIMEOUT, f"{tool} timed out after {policy.timeout_s}s")
        except ToolError as exc:
            last = exc
        except Exception as exc:  # noqa: BLE001 - the edge: nothing may leak to the agent
            last = ToolError(ErrorCode.INTERNAL, f"{type(exc).__name__}: {exc}")
        finally:
            current_attempt.reset(token)
        errors.append(last.code)
        if not last.retryable or attempt == policy.max_attempts:
            break
        await sleep(policy.backoff(attempt, rng))
    assert last is not None
    return ToolResult(
        ok=False,
        error=ErrorInfo(code=last.code, message=last.message, retryable=last.retryable),
        meta=_meta(tool, attempt, start, stats, errors),
    )


def _meta(
    tool: str, attempts: int, start: float, stats: CallStats, errors: list[ErrorCode]
) -> CallMeta:
    return CallMeta(
        tool=tool,
        attempts=attempts,
        latency_ms=round((time.perf_counter() - start) * 1000, 2),
        auth_refreshes=stats.auth_refreshes,
        errors_seen=list(errors),
    )
