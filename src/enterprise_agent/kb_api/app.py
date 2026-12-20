"""Policy / knowledge-base REST API protected by OAuth2 client-credentials tokens.

Endpoints:
    POST /oauth/token                 form: grant_type=client_credentials, client_id, client_secret
    GET  /policies/search?q=...&limit=  bearer token required
    GET  /policies/{policy_id}         bearer token required
    POST /admin/revoke                 revoke all tokens (used by tests to force a 401)
"""

from __future__ import annotations

import json
import re
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Query

from enterprise_agent.config import DEFAULT_CLIENT_ID, DEFAULT_CLIENT_SECRET, SEED_DIR

_WORD = re.compile(r"[a-z0-9-]+")


@dataclass
class TokenStore:
    ttl_s: float
    tokens: dict[str, float] = field(default_factory=dict)

    def issue(self) -> tuple[str, float]:
        token = secrets.token_urlsafe(24)
        self.tokens[token] = time.monotonic() + self.ttl_s
        return token, self.ttl_s

    def valid(self, token: str) -> bool:
        exp = self.tokens.get(token)
        return exp is not None and exp > time.monotonic()


def _score(policy: dict[str, Any], terms: set[str]) -> float:
    title = set(_WORD.findall(policy["title"].lower()))
    tags = " ".join(policy["tags"]).lower()
    body = set(_WORD.findall(policy["body"].lower()))
    score = 0.0
    for t in terms:
        if t in title:
            score += 3
        if t in tags:
            score += 2
        if t in body:
            score += 0.5
    return score


def create_app(
    seed_dir: Path = SEED_DIR,
    client_id: str = DEFAULT_CLIENT_ID,
    client_secret: str = DEFAULT_CLIENT_SECRET,
    token_ttl_s: float = 300.0,
) -> FastAPI:
    policies: list[dict[str, Any]] = json.loads((seed_dir / "policies.json").read_text())
    by_id = {p["policy_id"]: p for p in policies}
    store = TokenStore(ttl_s=token_ttl_s)
    app = FastAPI(title="Synthetic Policy KB API", version="1.0")
    app.state.token_store = store

    @app.post("/oauth/token")
    def token(
        grant_type: Annotated[str, Form()],
        client_id_: Annotated[str, Form(alias="client_id")],
        client_secret_: Annotated[str, Form(alias="client_secret")],
    ) -> dict[str, Any]:
        if grant_type != "client_credentials":
            raise HTTPException(400, detail="unsupported_grant_type")
        if client_id_ != client_id or client_secret_ != client_secret:
            raise HTTPException(401, detail="invalid_client")
        tok, ttl = store.issue()
        return {"access_token": tok, "token_type": "Bearer", "expires_in": ttl}

    def require_token(authorization: Annotated[str | None, Header()] = None) -> None:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, detail="missing_token")
        if not store.valid(authorization.removeprefix("Bearer ")):
            raise HTTPException(401, detail="invalid_or_expired_token")

    auth = [Depends(require_token)]

    @app.get("/policies/search", dependencies=auth)
    def search(
        q: Annotated[str, Query(min_length=1)], limit: Annotated[int, Query(ge=1, le=10)] = 3
    ) -> dict[str, Any]:
        terms = set(_WORD.findall(q.lower()))
        scored = sorted(
            ((s, p) for p in policies if (s := _score(p, terms)) > 0),
            key=lambda sp: (-sp[0], sp[1]["policy_id"]),
        )
        hits = [
            {"policy_id": p["policy_id"], "title": p["title"], "score": s}
            for s, p in scored[:limit]
        ]
        return {"query": q, "hits": hits}

    @app.get("/policies/{policy_id}", dependencies=auth)
    def get_policy(policy_id: str) -> dict[str, Any]:
        if policy_id not in by_id:
            raise HTTPException(404, detail="policy_not_found")
        return by_id[policy_id]

    @app.post("/admin/revoke")
    def revoke() -> dict[str, int]:
        n = len(store.tokens)
        store.tokens.clear()
        return {"revoked": n}

    return app
