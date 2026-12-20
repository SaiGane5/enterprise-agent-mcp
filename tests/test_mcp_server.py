"""Protocol-level tests: the real MCP server over stdio, and the KB API over real HTTP."""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time

import httpx
import pytest

from enterprise_agent.agent.runtime import mcp_tools
from enterprise_agent.agent.templates import parse_tool_output

EXPECTED_TOOLS = {
    "get_ticket",
    "search_tickets",
    "lookup_employee",
    "list_assets",
    "check_service_status",
    "search_policies",
    "get_policy",
    "create_escalation",
}


async def test_stdio_server_lists_and_calls_tools(data_dir):
    async with mcp_tools({"EA_DATA_DIR": str(data_dir), "EA_FAULTS": ""}) as tools:
        assert set(tools) == EXPECTED_TOOLS
        r = parse_tool_output(await tools["get_ticket"].ainvoke({"ticket_id": "T-3045"}))
        assert r["ok"] and r["data"]["ticket_id"] == "T-3045"
        r = parse_tool_output(await tools["get_policy"].ainvoke({"policy_id": "KB-112"}))
        assert r["ok"] and r["data"]["policy_id"] == "KB-112"
        schema = tools["create_escalation"].args_schema
        props = (
            schema["properties"]
            if isinstance(schema, dict)
            else schema.model_json_schema()["properties"]
        )
        assert "security_ops" in props["team"]["enum"]


async def test_stdio_server_returns_structured_errors_under_faults(data_dir):
    env = {
        "EA_DATA_DIR": str(data_dir),
        "EA_FAULTS": "5xx=1.0",
        "EA_RESILIENCE": "on",
        "EA_MAX_ATTEMPTS": "3",
        "EA_BACKOFF_BASE_S": "0.001",
    }
    async with mcp_tools(env) as tools:
        r = parse_tool_output(await tools["lookup_employee"].ainvoke({"employee_id": "E1001"}))
        assert r["ok"] is False
        assert r["error"]["code"] == "UPSTREAM_UNAVAILABLE"
        assert r["meta"]["attempts"] == 3


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture()
def kb_server():
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "enterprise_agent.kb_api", "--port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            httpx.get(url + "/docs", timeout=0.2)
            break
        except httpx.HTTPError:
            time.sleep(0.1)
    yield url
    proc.terminate()
    proc.wait(timeout=5)


def test_kb_api_requires_token(kb_server):
    assert httpx.get(kb_server + "/policies/KB-101").status_code == 401
    tok = httpx.post(
        kb_server + "/oauth/token",
        data={
            "grant_type": "client_credentials",
            "client_id": "helpdesk-agent",
            "client_secret": "local-dev-only",
        },
    ).json()["access_token"]
    r = httpx.get(kb_server + "/policies/KB-101", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200 and r.json()["policy_id"] == "KB-101"
    bad = httpx.post(
        kb_server + "/oauth/token",
        data={"grant_type": "client_credentials", "client_id": "x", "client_secret": "y"},
    )
    assert bad.status_code == 401


async def test_toolkit_over_real_http_refreshes_after_revoke(make_toolkit, kb_server):
    tk = make_toolkit(kb_url=kb_server, tool_timeout_s=3.0)
    assert (await tk.search_policies("vpn"))["ok"]
    httpx.post(kb_server + "/admin/revoke")
    r = await tk.get_policy("KB-103")
    assert r["ok"] and r["meta"]["auth_refreshes"] == 1
    assert json.loads(json.dumps(r))  # JSON-serialisable envelope
