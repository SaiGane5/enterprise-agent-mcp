"""HTTP client for the policy KB API with OAuth2 client-credentials auth.

* Tokens are cached and refreshed shortly before expiry.
* A 401 on a data request forces one token refresh and one re-send (if resilience is on).
* 5xx, timeouts and unparseable bodies raise retryable ``ToolError``s.
* Fault injection happens here, at the HTTP boundary, so a 401 fault exercises the real
  refresh path against the real token endpoint.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx
from pydantic import ValidationError

from enterprise_agent.faults import FaultKind, FaultSpec, current_attempt
from enterprise_agent.resilience import CallStats, ErrorCode, ToolError
from enterprise_agent.sources.models import Policy, PolicyHit

REFRESH_SKEW_S = 30.0


class TokenProvider:
    def __init__(self, http: httpx.AsyncClient, client_id: str, client_secret: str) -> None:
        self._http = http
        self._client_id = client_id
        self._client_secret = client_secret
        self._token: str | None = None
        self._expires_at = 0.0
        self._lock = asyncio.Lock()
        self.fetches = 0

    async def get(self, force_refresh: bool = False) -> str:
        async with self._lock:
            fresh = self._token and time.monotonic() < self._expires_at - REFRESH_SKEW_S
            if fresh and not force_refresh:
                assert self._token is not None
                return self._token
            resp = await self._http.post(
                "/oauth/token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                },
            )
            if resp.status_code in (400, 401):
                raise ToolError(ErrorCode.AUTH_FAILED, "token endpoint rejected client credentials")
            if resp.status_code >= 500:
                raise ToolError(ErrorCode.UPSTREAM_UNAVAILABLE, "token endpoint unavailable")
            body = resp.json()
            self._token = str(body["access_token"])
            self._expires_at = time.monotonic() + float(body["expires_in"])
            self.fetches += 1
            return self._token


class KBClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        tokens: TokenProvider,
        faults: FaultSpec,
        slow_s: float,
        refresh_on_401: bool = True,
    ) -> None:
        self._http = http
        self._tokens = tokens
        self._faults = faults
        self._slow_s = slow_s
        self._refresh_on_401 = refresh_on_401

    async def _send(
        self, path: str, params: dict[str, Any], fault: FaultKind | None
    ) -> httpx.Response:
        if fault == "latency":
            await asyncio.sleep(self._slow_s)
        if fault == "5xx":
            return httpx.Response(503, json={"detail": "injected"})
        token = await self._tokens.get()
        if fault == "401":
            return httpx.Response(401, json={"detail": "injected token revocation"})
        resp = await self._http.get(
            path, params=params, headers={"Authorization": f"Bearer {token}"}
        )
        if fault == "malformed" and resp.status_code == 200:
            return httpx.Response(200, content=resp.content[: len(resp.content) // 2])
        return resp

    async def _get_json(
        self, tool: str, key: str, path: str, params: dict[str, Any], stats: CallStats
    ) -> Any:
        fault = self._faults.decide(tool, key, current_attempt.get())
        resp = await self._send(path, params, fault)
        if resp.status_code == 401 and self._refresh_on_401:
            await self._tokens.get(force_refresh=True)
            stats.auth_refreshes += 1
            resp = await self._send(path, params, None)
        if resp.status_code == 401:
            raise ToolError(ErrorCode.AUTH_FAILED, "KB API rejected the access token")
        if resp.status_code == 404:
            raise ToolError(ErrorCode.NOT_FOUND, f"{path} not found")
        if resp.status_code >= 500:
            raise ToolError(ErrorCode.UPSTREAM_UNAVAILABLE, f"KB API returned {resp.status_code}")
        if resp.status_code >= 400:
            raise ToolError(ErrorCode.INVALID_INPUT, f"KB API returned {resp.status_code}")
        try:
            return resp.json()
        except ValueError as exc:
            raise ToolError(
                ErrorCode.MALFORMED_DATA, "KB API returned an unparseable body"
            ) from exc

    async def search_policies(self, query: str, limit: int, stats: CallStats) -> list[PolicyHit]:
        body = await self._get_json(
            "search_policies", query, "/policies/search", {"q": query, "limit": limit}, stats
        )
        try:
            return [PolicyHit.model_validate(h) for h in body["hits"]]
        except (ValidationError, KeyError, TypeError) as exc:
            raise ToolError(ErrorCode.MALFORMED_DATA, "malformed search response") from exc

    async def get_policy(self, policy_id: str, stats: CallStats) -> Policy:
        body = await self._get_json("get_policy", policy_id, f"/policies/{policy_id}", {}, stats)
        try:
            return Policy.model_validate(body)
        except ValidationError as exc:
            raise ToolError(ErrorCode.MALFORMED_DATA, "malformed policy record") from exc
