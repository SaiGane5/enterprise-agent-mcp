"""SQLite-backed enterprise sources: ticket store, employee/asset directory, service status.

Each method is an async unit of work suitable for :func:`call_tool_safely`. Faults are
injected here (database busy, slow query, corrupted row) when a fault spec is active.
"""

from __future__ import annotations

import asyncio
import hashlib
import sqlite3
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from enterprise_agent.faults import FaultSpec, current_attempt
from enterprise_agent.resilience import ErrorCode, ToolError
from enterprise_agent.sources.models import (
    Asset,
    Employee,
    Escalation,
    ServiceStatus,
    Ticket,
    TicketHit,
)

M = TypeVar("M", bound=BaseModel)

VALID_TEAMS = frozenset(
    {"desktop_support", "identity_access", "app_support", "network_ops", "security_ops"}
)
VALID_PRIORITIES = frozenset({"P1", "P2", "P3", "P4"})


class SqliteSource:
    def __init__(self, db_path: Path, faults: FaultSpec, slow_s: float) -> None:
        self.db_path = db_path
        self.faults = faults
        self.slow_s = slow_s

    async def _query(
        self, tool: str, key: str, sql: str, params: tuple[Any, ...]
    ) -> list[dict[str, Any]]:
        fault = self.faults.decide(
            tool, key, current_attempt.get(), ("5xx", "latency", "malformed")
        )
        if fault == "5xx":
            raise ToolError(ErrorCode.UPSTREAM_UNAVAILABLE, "database is locked (injected)")
        if fault == "latency":
            await asyncio.sleep(self.slow_s)
        rows = await asyncio.to_thread(self._run, sql, params)
        if fault == "malformed":
            rows = [{k: v for k, v in r.items() if k not in _FIRST_KEYS} for r in rows] or [
                {"corrupt": True}
            ]
        return rows

    def _run(self, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
        con = sqlite3.connect(self.db_path, timeout=5)
        con.row_factory = sqlite3.Row
        try:
            cur = con.execute(sql, params)
            con.commit()
            return [dict(r) for r in cur.fetchall()]
        finally:
            con.close()


# Keys dropped to simulate a corrupted / truncated row.
_FIRST_KEYS = frozenset({"ticket_id", "employee_id", "asset_tag", "service", "name", "status"})


def _parse(
    model: type[M], row: dict[str, Any], build: Callable[[dict[str, Any]], M] | None = None
) -> M:
    try:
        return build(row) if build else model.model_validate(row)
    except (ValidationError, KeyError, TypeError, ValueError) as exc:
        raise ToolError(
            ErrorCode.MALFORMED_DATA, f"upstream returned a malformed {model.__name__} record"
        ) from exc


class TicketStore(SqliteSource):
    async def get_ticket(self, ticket_id: str) -> Ticket:
        rows = await self._query(
            "get_ticket", ticket_id, "SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)
        )
        if not rows:
            raise ToolError(ErrorCode.NOT_FOUND, f"ticket {ticket_id} not found")
        return _parse(Ticket, rows[0])

    async def search_tickets(self, requester_id: str, query: str, limit: int) -> list[TicketHit]:
        terms = [t for t in query.lower().split() if len(t) > 2]
        rows = await self._query(
            "search_tickets",
            f"{requester_id}|{query}",
            "SELECT ticket_id, subject, body, status, created_at FROM tickets"
            " WHERE requester_id = ? AND status = 'resolved' ORDER BY created_at DESC",
            (requester_id,),
        )

        def score(r: dict[str, Any]) -> int:
            text = f"{r.get('subject', '')} {r.get('body', '')}".lower()
            return sum(t in text for t in terms)

        ranked = sorted((r for r in rows if not terms or score(r) > 0), key=score, reverse=True)
        return [_parse(TicketHit, r) for r in ranked[:limit]]

    async def create_escalation(
        self, ticket_id: str, team: str, priority: str, reason: str
    ) -> Escalation:
        if team not in VALID_TEAMS:
            raise ToolError(ErrorCode.INVALID_INPUT, f"unknown team {team!r}")
        if priority not in VALID_PRIORITIES:
            raise ToolError(ErrorCode.INVALID_INPUT, "priority must be one of P1-P4")
        exists = await self._query(
            "create_escalation",
            ticket_id,
            "SELECT ticket_id FROM tickets WHERE ticket_id = ?",
            (ticket_id,),
        )
        if not exists:
            raise ToolError(ErrorCode.NOT_FOUND, f"ticket {ticket_id} not found")
        # Deterministic id + UNIQUE(ticket_id) make the write idempotent under retries.
        esc_id = "ESC-" + hashlib.sha256(ticket_id.encode()).hexdigest()[:6].upper()
        prior = await asyncio.to_thread(
            self._run, "SELECT * FROM escalations WHERE ticket_id = ?", (ticket_id,)
        )
        if prior:
            row = prior[0]
            return Escalation(**row, created=False)
        await asyncio.to_thread(
            self._run,
            "INSERT OR IGNORE INTO escalations VALUES (?, ?, ?, ?, ?)",
            (esc_id, ticket_id, team, priority, reason),
        )
        return Escalation(
            escalation_id=esc_id,
            ticket_id=ticket_id,
            team=team,
            priority=priority,
            reason=reason,
            created=True,
        )


class Directory(SqliteSource):
    def __init__(self, db_path: Path, faults: FaultSpec, slow_s: float, today: date) -> None:
        super().__init__(db_path, faults, slow_s)
        self.today = today

    async def lookup_employee(self, employee_id: str) -> Employee:
        rows = await self._query(
            "lookup_employee",
            employee_id,
            "SELECT e.*, m.name AS manager_name FROM employees e"
            " LEFT JOIN employees m ON m.employee_id = e.manager_id WHERE e.employee_id = ?",
            (employee_id,),
        )
        if not rows:
            raise ToolError(ErrorCode.NOT_FOUND, f"employee {employee_id} not in directory")
        return _parse(Employee, rows[0])

    async def list_assets(self, employee_id: str) -> list[Asset]:
        rows = await self._query(
            "list_assets",
            employee_id,
            "SELECT * FROM assets WHERE assigned_to = ? ORDER BY asset_tag",
            (employee_id,),
        )

        def build(r: dict[str, Any]) -> Asset:
            bought = date.fromisoformat(r["purchase_date"])
            return Asset(
                asset_tag=r["asset_tag"],
                type=r["type"],
                model=r["model"],
                purchase_date=r["purchase_date"],
                warranty_end=r["warranty_end"],
                in_warranty=date.fromisoformat(r["warranty_end"]) >= self.today,
                age_years=round((self.today - bought).days / 365.25, 1),
            )

        return [_parse(Asset, r, build) for r in rows]


class StatusBoard(SqliteSource):
    async def check_service_status(self, service: str, site: str | None) -> list[ServiceStatus]:
        rows = await self._query(
            "check_service_status",
            f"{service}|{site}",
            "SELECT * FROM service_status WHERE lower(service) = lower(?)"
            " AND (? IS NULL OR site = 'all' OR lower(site) = lower(?)) ORDER BY site",
            (service, site, site),
        )
        if not rows:
            raise ToolError(ErrorCode.NOT_FOUND, f"unknown service {service!r}")
        return [_parse(ServiceStatus, r) for r in rows]
