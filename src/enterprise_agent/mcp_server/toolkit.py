"""Tool implementations, independent of MCP so they can be unit-tested directly.

Every public coroutine returns a JSON-ready :class:`ToolResult` dict; nothing raises.
"""

from __future__ import annotations

import random
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from pydantic import BaseModel

from enterprise_agent.config import Settings
from enterprise_agent.faults import FaultSpec
from enterprise_agent.resilience import (
    CallStats,
    ErrorCode,
    RetryPolicy,
    ToolError,
    ToolResult,
    call_tool_safely,
)
from enterprise_agent.sources.kb_client import KBClient, TokenProvider
from enterprise_agent.sources.sqlite_sources import Directory, StatusBoard, TicketStore


def _dump(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [_dump(v) for v in value]
    return value


class Toolkit:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        faults = FaultSpec.parse(settings.faults, settings.fault_seed)
        slow = settings.tool_timeout_s + 0.5
        d = settings.data_dir
        self.tickets = TicketStore(d / "tickets.db", faults, slow)
        self.directory = Directory(d / "directory.db", faults, slow, settings.today)
        self.status = StatusBoard(d / "status.db", faults, slow)
        self.policy = RetryPolicy(
            max_attempts=settings.max_attempts if settings.resilience else 1,
            base_delay_s=settings.backoff_base_s,
            max_delay_s=settings.backoff_max_s,
            timeout_s=settings.tool_timeout_s,
        )
        self._rng = random.Random()
        self._http = http
        self._kb: KBClient | None = None
        self._faults = faults

    def _kb_client(self) -> KBClient:
        if self._kb is None:
            if self._http is None:
                if self.settings.kb_url:
                    self._http = httpx.AsyncClient(base_url=self.settings.kb_url, timeout=10)
                else:  # in-process: same HTTP semantics, no port needed
                    from enterprise_agent.kb_api.app import create_app

                    self._http = httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=create_app()),
                        base_url="http://kb.internal",
                    )
            tokens = TokenProvider(self._http, self.settings.client_id, self.settings.client_secret)
            self._kb = KBClient(
                self._http,
                tokens,
                self._faults,
                self.settings.tool_timeout_s + 0.5,
                refresh_on_401=self.settings.resilience,
            )
        return self._kb

    async def _run(self, tool: str, fn: Callable[[CallStats], Awaitable[Any]]) -> dict[str, Any]:
        async def wrapped(stats: CallStats) -> Any:
            return _dump(await fn(stats))

        result: ToolResult = await call_tool_safely(tool, wrapped, self.policy, self._rng)
        return result.model_dump(mode="json")

    @staticmethod
    def _invalid(tool: str, message: str) -> dict[str, Any]:
        err = ToolError(ErrorCode.INVALID_INPUT, message)
        return {
            "ok": False,
            "data": None,
            "error": {"code": err.code.value, "message": message, "retryable": False},
            "meta": {
                "tool": tool,
                "attempts": 0,
                "latency_ms": 0.0,
                "auth_refreshes": 0,
                "errors_seen": [],
            },
        }

    # ---- tools -----------------------------------------------------------------------

    async def get_ticket(self, ticket_id: str) -> dict[str, Any]:
        return await self._run("get_ticket", lambda _s: self.tickets.get_ticket(ticket_id))

    async def search_tickets(self, requester_id: str, query: str, limit: int = 5) -> dict[str, Any]:
        if not 1 <= limit <= 20:
            return self._invalid("search_tickets", "limit must be between 1 and 20")
        return await self._run(
            "search_tickets", lambda _s: self.tickets.search_tickets(requester_id, query, limit)
        )

    async def lookup_employee(self, employee_id: str) -> dict[str, Any]:
        return await self._run(
            "lookup_employee", lambda _s: self.directory.lookup_employee(employee_id)
        )

    async def list_assets(self, employee_id: str) -> dict[str, Any]:
        return await self._run("list_assets", lambda _s: self.directory.list_assets(employee_id))

    async def check_service_status(self, service: str, site: str | None = None) -> dict[str, Any]:
        return await self._run(
            "check_service_status", lambda _s: self.status.check_service_status(service, site)
        )

    async def search_policies(self, query: str, limit: int = 3) -> dict[str, Any]:
        if not query.strip():
            return self._invalid("search_policies", "query must not be empty")
        return await self._run(
            "search_policies",
            lambda s: self._kb_client().search_policies(query, min(max(limit, 1), 10), s),
        )

    async def get_policy(self, policy_id: str) -> dict[str, Any]:
        return await self._run(
            "get_policy", lambda s: self._kb_client().get_policy(policy_id.strip().upper(), s)
        )

    async def create_escalation(
        self, ticket_id: str, team: str, priority: str, reason: str
    ) -> dict[str, Any]:
        return await self._run(
            "create_escalation",
            lambda _s: self.tickets.create_escalation(ticket_id, team, priority, reason),
        )
