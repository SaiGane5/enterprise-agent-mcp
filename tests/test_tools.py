"""MCP tool wrappers: contracts, auth, and behaviour under injected faults."""

from __future__ import annotations

import httpx

from enterprise_agent.faults import FaultSpec


async def test_get_ticket_ok(make_toolkit):
    r = await make_toolkit().get_ticket("T-3001")
    assert r["ok"] and r["data"]["requester_id"] == "E1001"
    assert set(r) == {"ok", "data", "error", "meta"}


async def test_not_found_is_structured(make_toolkit):
    tk = make_toolkit()
    for r in [
        await tk.get_ticket("T-0"),
        await tk.lookup_employee("C9001"),
        await tk.get_policy("KB-999"),
        await tk.check_service_status("teleporter"),
    ]:
        assert not r["ok"] and r["error"]["code"] == "NOT_FOUND"
        assert r["error"]["retryable"] is False


async def test_employee_includes_manager_name(make_toolkit):
    r = await make_toolkit().lookup_employee("E1010")
    assert r["data"]["manager_name"] == "Priya Shah"


async def test_assets_compute_warranty(make_toolkit):
    r = await make_toolkit().list_assets("E1002")
    laptop = next(a for a in r["data"] if a["type"] == "laptop")
    assert laptop["in_warranty"] is False and laptop["age_years"] > 4


async def test_site_specific_outage(make_toolkit):
    tk = make_toolkit()
    blr = await tk.check_service_status("wifi", "Bangalore")
    hyd = await tk.check_service_status("wifi", "Hyderabad")
    assert blr["data"][0]["incident_id"] == "INC-7302"
    assert hyd["data"][0]["status"] == "operational"


async def test_policy_search_and_get_through_oauth(make_toolkit):
    tk = make_toolkit()
    s = await tk.search_policies("forgot password reset")
    assert s["ok"] and s["data"][0]["policy_id"] == "KB-101"
    g = await tk.get_policy("kb-101")
    assert g["ok"] and "self-service" in g["data"]["body"]


async def test_input_validation(make_toolkit):
    tk = make_toolkit()
    assert (await tk.search_policies("  "))["error"]["code"] == "INVALID_INPUT"
    assert (await tk.search_tickets("E1001", "x", limit=99))["error"]["code"] == "INVALID_INPUT"
    bad_team = await tk.create_escalation("T-3001", "nobody", "P2", "r")
    assert bad_team["error"]["code"] == "INVALID_INPUT"


async def test_escalation_is_idempotent(make_toolkit):
    tk = make_toolkit()
    a = await tk.create_escalation("T-3021", "desktop_support", "P3", "screen")
    b = await tk.create_escalation("T-3021", "desktop_support", "P3", "screen")
    assert a["data"]["created"] is True and b["data"]["created"] is False
    assert a["data"]["escalation_id"] == b["data"]["escalation_id"]


async def test_search_tickets_finds_recurrence(make_toolkit):
    r = await make_toolkit().search_tickets("E1001", "dock disconnect")
    assert [t["ticket_id"] for t in r["data"]] == ["T-1504"]


# ------------------------------------------------------------------ fault injection


def _keys_with_fault(spec: str, tool: str, kind: str, n: int = 300) -> list[str]:
    fs = FaultSpec.parse(spec)
    return [f"T-{3001 + i}" for i in range(n) if fs.decide(tool, f"T-{3001 + i}", 1) == kind]


async def test_5xx_recovered_by_retry(make_toolkit):
    spec = "5xx=0.5"
    tk = make_toolkit(faults=spec)
    tid = next(k for k in _keys_with_fault(spec, "get_ticket", "5xx") if int(k[2:]) <= 3068)
    r = await tk.get_ticket(tid)
    assert r["ok"] and r["meta"]["attempts"] >= 2
    assert "UPSTREAM_UNAVAILABLE" in r["meta"]["errors_seen"]


async def test_5xx_fails_without_resilience(make_toolkit):
    spec = "5xx=0.5"
    tk = make_toolkit(faults=spec, resilience=False)
    tid = next(k for k in _keys_with_fault(spec, "get_ticket", "5xx") if int(k[2:]) <= 3068)
    r = await tk.get_ticket(tid)
    assert not r["ok"] and r["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    assert r["meta"]["attempts"] == 1


async def test_latency_fault_times_out_then_retries(make_toolkit):
    spec = "latency=0.5"
    tk = make_toolkit(faults=spec)
    tid = next(k for k in _keys_with_fault(spec, "get_ticket", "latency") if int(k[2:]) <= 3068)
    r = await tk.get_ticket(tid)
    assert "TIMEOUT" in r["meta"]["errors_seen"]


async def test_malformed_sqlite_row_is_detected(make_toolkit):
    tk = make_toolkit(faults="malformed=1.0", max_attempts=2)
    r = await tk.lookup_employee("E1001")
    assert not r["ok"] and r["error"]["code"] == "MALFORMED_DATA" and r["meta"]["attempts"] == 2


async def test_malformed_http_body_is_detected(make_toolkit):
    tk = make_toolkit(faults="malformed=1.0", max_attempts=1)
    r = await tk.get_policy("KB-101")
    assert not r["ok"] and r["error"]["code"] == "MALFORMED_DATA"


async def test_401_triggers_token_refresh(make_toolkit):
    tk = make_toolkit(faults="401=1.0")
    r = await tk.get_policy("KB-101")
    assert r["ok"] and r["meta"]["auth_refreshes"] == 1 and r["meta"]["attempts"] == 1


async def test_401_without_resilience_fails_auth(make_toolkit):
    tk = make_toolkit(faults="401=1.0", resilience=False)
    r = await tk.get_policy("KB-101")
    assert not r["ok"] and r["error"]["code"] == "AUTH_FAILED"


async def test_real_token_revocation_refreshes(make_toolkit):
    from enterprise_agent.kb_api.app import create_app

    app = create_app()
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://kb")
    tk = make_toolkit()
    tk._http = http
    assert (await tk.get_policy("KB-102"))["ok"]
    await http.post("/admin/revoke")
    r = await tk.get_policy("KB-102")
    assert r["ok"] and r["meta"]["auth_refreshes"] == 1


async def test_bad_client_secret_is_auth_failed(make_toolkit):
    r = await make_toolkit(client_secret="wrong").get_policy("KB-101")
    assert not r["ok"] and r["error"]["code"] == "AUTH_FAILED"


async def test_sqlite_sources_never_inject_401(make_toolkit):
    r = await make_toolkit(faults="401=1.0").lookup_employee("E1001")
    assert r["ok"]
