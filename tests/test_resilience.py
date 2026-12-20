from __future__ import annotations

import asyncio
import random

import pytest

from enterprise_agent.faults import FaultSpec
from enterprise_agent.resilience import ErrorCode, RetryPolicy, ToolError, call_tool_safely

FAST = RetryPolicy(max_attempts=4, base_delay_s=0.001, max_delay_s=0.002, timeout_s=0.2)


async def test_retries_transient_then_succeeds():
    calls = []

    async def fn(stats):
        calls.append(1)
        if len(calls) < 3:
            raise ToolError(ErrorCode.UPSTREAM_UNAVAILABLE, "busy")
        return {"x": 1}

    r = await call_tool_safely("t", fn, FAST)
    assert r.ok and r.data == {"x": 1}
    assert r.meta.attempts == 3
    assert r.meta.errors_seen == [ErrorCode.UPSTREAM_UNAVAILABLE] * 2


async def test_non_retryable_stops_immediately():
    async def fn(stats):
        raise ToolError(ErrorCode.NOT_FOUND, "nope")

    r = await call_tool_safely("t", fn, FAST)
    assert not r.ok and r.error is not None
    assert r.error.code == ErrorCode.NOT_FOUND and r.meta.attempts == 1


async def test_timeout_is_structured_and_retried():
    async def fn(stats):
        await asyncio.sleep(1)

    r = await call_tool_safely("t", fn, FAST)
    assert not r.ok and r.error is not None and r.error.code == ErrorCode.TIMEOUT
    assert r.meta.attempts == 4


async def test_unexpected_exception_does_not_leak():
    async def fn(stats):
        raise ZeroDivisionError("boom")

    r = await call_tool_safely("t", fn, FAST)
    assert not r.ok and r.error is not None and r.error.code == ErrorCode.INTERNAL


async def test_backoff_is_exponential_with_full_jitter():
    p = RetryPolicy(base_delay_s=0.1, max_delay_s=0.5)
    rng = random.Random(1)
    for attempt, cap in [(1, 0.1), (2, 0.2), (3, 0.4), (4, 0.5), (8, 0.5)]:
        samples = [p.backoff(attempt, rng) for _ in range(200)]
        assert all(0 <= s <= cap for s in samples)
        assert max(samples) > cap * 0.8  # jitter spans the range


async def test_backoff_sleeps_between_attempts():
    slept: list[float] = []

    async def fake_sleep(s: float) -> None:
        slept.append(s)

    async def fn(stats):
        raise ToolError(ErrorCode.TIMEOUT, "slow")

    await call_tool_safely("t", fn, FAST, sleep=fake_sleep)
    assert len(slept) == 3


def test_fault_spec_parse_and_determinism():
    spec = FaultSpec.parse("5xx=0.3,401=0.1", seed="s")
    a = [spec.decide("tool", f"k{i}", 1) for i in range(500)]
    b = [spec.decide("tool", f"k{i}", 1) for i in range(500)]
    assert a == b
    rate_5xx = a.count("5xx") / len(a)
    assert 0.22 < rate_5xx < 0.38
    assert "latency" not in a
    # restricting allowed kinds suppresses the others
    assert all(
        spec.decide("tool", f"k{i}", 1, allowed=("5xx",)) in (None, "5xx") for i in range(100)
    )


@pytest.mark.parametrize("bad", ["boom=0.1", "5xx=1.5", "5xx=0.7,401=0.6"])
def test_fault_spec_rejects_bad(bad):
    with pytest.raises(ValueError):
        FaultSpec.parse(bad)


def test_empty_fault_spec_disabled():
    assert FaultSpec.parse("").decide("t", "k", 1) is None
