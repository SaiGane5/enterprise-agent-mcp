"""Typed records returned by the source adapters (and therefore by the MCP tools).

Validation here is what turns a corrupted upstream payload into ``MALFORMED_DATA``.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class Ticket(BaseModel):
    ticket_id: str
    requester_id: str
    subject: str
    body: str
    status: str
    created_at: str
    channel: str


class TicketHit(BaseModel):
    ticket_id: str
    subject: str
    status: str
    created_at: str


class Employee(BaseModel):
    employee_id: str
    name: str
    username: str
    department: str
    site: str
    title: str
    manager_id: str | None
    manager_name: str | None
    vip: bool
    status: str


class Asset(BaseModel):
    asset_tag: str
    type: str
    model: str
    purchase_date: str
    warranty_end: str
    in_warranty: bool
    age_years: float


class ServiceStatus(BaseModel):
    service: str
    site: str
    status: Literal["operational", "degraded", "outage"]
    incident_id: str | None
    summary: str


class PolicyHit(BaseModel):
    policy_id: str
    title: str
    score: float


class Policy(BaseModel):
    policy_id: str
    title: str
    tags: list[str]
    body: str


class Escalation(BaseModel):
    escalation_id: str
    ticket_id: str
    team: str
    priority: str
    reason: str
    created: bool
