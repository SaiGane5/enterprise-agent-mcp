"""MCP server (FastMCP, stdio) exposing the enterprise helpdesk tools.

Run: ``python -m enterprise_agent.mcp_server``. Configuration comes from ``EA_*`` env vars
(see :mod:`enterprise_agent.config`), including the fault-injection switch ``EA_FAULTS``.

Every tool returns a ToolResult envelope::

    {"ok": bool, "data": ..., "error": {"code", "message", "retryable"} | null,
     "meta": {"tool", "attempts", "latency_ms", "auth_refreshes", "errors_seen"}}
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from enterprise_agent.config import Settings
from enterprise_agent.mcp_server.toolkit import Toolkit

Team = Literal["desktop_support", "identity_access", "app_support", "network_ops", "security_ops"]
Priority = Literal["P1", "P2", "P3", "P4"]


def build_server(toolkit: Toolkit | None = None) -> FastMCP:
    tk = toolkit or Toolkit(Settings.from_env())
    mcp = FastMCP("enterprise-helpdesk", log_level="WARNING")

    @mcp.tool()
    async def get_ticket(
        ticket_id: Annotated[str, Field(description="Ticket ID, e.g. T-3001")],
    ) -> dict[str, Any]:
        """Fetch a helpdesk ticket (subject, body, requester_id, status) from the ticket store."""
        return await tk.get_ticket(ticket_id)

    @mcp.tool()
    async def search_tickets(
        requester_id: Annotated[str, Field(description="Employee ID of the requester")],
        query: Annotated[str, Field(description="Keywords describing the issue")],
        limit: Annotated[int, Field(ge=1, le=20)] = 5,
    ) -> dict[str, Any]:
        """Search this requester's previously resolved tickets for the same issue (recurrences)."""
        return await tk.search_tickets(requester_id, query, limit)

    @mcp.tool()
    async def lookup_employee(
        employee_id: Annotated[str, Field(description="Employee ID, e.g. E1007")],
    ) -> dict[str, Any]:
        """Look up an employee in the directory: name, department, site, manager, VIP flag."""
        return await tk.lookup_employee(employee_id)

    @mcp.tool()
    async def list_assets(
        employee_id: Annotated[str, Field(description="Employee ID")],
    ) -> dict[str, Any]:
        """List hardware assigned to an employee with asset tag, age and warranty status."""
        return await tk.list_assets(employee_id)

    @mcp.tool()
    async def check_service_status(
        service: Annotated[
            str, Field(description="Service name: wifi, erp, email, vpn, git, wiki, sso")
        ],
        site: Annotated[str | None, Field(description="Office site to filter by")] = None,
    ) -> dict[str, Any]:
        """Check current status and active incidents for a service (optionally for one site)."""
        return await tk.check_service_status(service, site)

    @mcp.tool()
    async def search_policies(
        query: Annotated[str, Field(description="Keywords to search the policy knowledge base")],
        limit: Annotated[int, Field(ge=1, le=10)] = 3,
    ) -> dict[str, Any]:
        """Search IT policies / KB articles. Returns policy IDs and titles ranked by relevance."""
        return await tk.search_policies(query, limit)

    @mcp.tool()
    async def get_policy(
        policy_id: Annotated[str, Field(description="Policy ID, e.g. KB-101")],
    ) -> dict[str, Any]:
        """Fetch the full text of a KB policy, including its resolution path."""
        return await tk.get_policy(policy_id)

    @mcp.tool()
    async def create_escalation(
        ticket_id: str, team: Team, priority: Priority, reason: str
    ) -> dict[str, Any]:
        """Escalate a ticket to a resolver team. Idempotent per ticket."""
        return await tk.create_escalation(ticket_id, team, priority, reason)

    return mcp


def main() -> None:
    build_server().run(transport="stdio")
