"""Deterministic fault injection.

A fault spec like ``"5xx=0.2,latency=0.05,401=0.1,malformed=0.05"`` gives, per call
attempt, the probability of each fault. The decision is a pure function of
(seed, tool, call key, attempt), so a run with resilience on and a run with it off
see exactly the same faults on their first attempt, and runs are reproducible no
matter how cases are scheduled concurrently.
"""

from __future__ import annotations

import contextvars
import hashlib
from dataclasses import dataclass, field
from typing import Literal

FaultKind = Literal["5xx", "latency", "401", "malformed"]
FAULT_KINDS: tuple[FaultKind, ...] = ("5xx", "latency", "401", "malformed")

# The retry loop sets the attempt number; injectors read it.
current_attempt: contextvars.ContextVar[int] = contextvars.ContextVar("attempt", default=1)


@dataclass(frozen=True)
class FaultSpec:
    rates: dict[FaultKind, float] = field(default_factory=dict)
    seed: str = "0"

    @classmethod
    def parse(cls, spec: str, seed: str = "0") -> FaultSpec:
        rates: dict[FaultKind, float] = {}
        for part in filter(None, (p.strip() for p in spec.split(","))):
            name, _, value = part.partition("=")
            if name not in FAULT_KINDS:
                raise ValueError(f"unknown fault kind {name!r}; expected one of {FAULT_KINDS}")
            rate = float(value)
            if not 0.0 <= rate <= 1.0:
                raise ValueError(f"fault rate for {name} must be in [0, 1], got {rate}")
            rates[name] = rate
        if sum(rates.values()) > 1.0:
            raise ValueError("fault rates must sum to <= 1")
        return cls(rates=rates, seed=seed)

    @property
    def enabled(self) -> bool:
        return any(r > 0 for r in self.rates.values())

    def decide(
        self, tool: str, key: str, attempt: int, allowed: tuple[FaultKind, ...] = FAULT_KINDS
    ) -> FaultKind | None:
        """Return the fault to inject for this attempt, or None."""
        if not self.enabled:
            return None
        digest = hashlib.sha256(f"{self.seed}|{tool}|{key}|{attempt}".encode()).digest()
        u = int.from_bytes(digest[:8], "big") / 2**64
        cumulative = 0.0
        for kind in FAULT_KINDS:
            cumulative += self.rates.get(kind, 0.0)
            if u < cumulative:
                return kind if kind in allowed else None
        return None
