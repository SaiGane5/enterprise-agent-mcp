"""Runtime settings, read from environment variables so the MCP server subprocess and
the eval harness share one source of truth."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SEED_DIR = REPO_ROOT / "data" / "seed"
GOLDEN_PATH = REPO_ROOT / "data" / "golden" / "triage_golden.jsonl"

# Local-dev OAuth2 client for the synthetic KB API. Not a real secret.
DEFAULT_CLIENT_ID = "helpdesk-agent"
DEFAULT_CLIENT_SECRET = "local-dev-only"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    kb_url: str | None
    client_id: str
    client_secret: str
    today: date
    tool_timeout_s: float
    resilience: bool
    max_attempts: int
    backoff_base_s: float
    backoff_max_s: float
    faults: str
    fault_seed: str

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ
        return cls(
            data_dir=Path(env.get("EA_DATA_DIR", str(REPO_ROOT / "var" / "data"))),
            kb_url=env.get("EA_KB_URL") or None,
            client_id=env.get("EA_CLIENT_ID", DEFAULT_CLIENT_ID),
            client_secret=env.get("EA_CLIENT_SECRET", DEFAULT_CLIENT_SECRET),
            today=date.fromisoformat(env.get("EA_TODAY", "2026-12-01")),
            tool_timeout_s=float(env.get("EA_TOOL_TIMEOUT_S", "2.0")),
            resilience=env.get("EA_RESILIENCE", "on").lower() != "off",
            max_attempts=int(env.get("EA_MAX_ATTEMPTS", "4")),
            backoff_base_s=float(env.get("EA_BACKOFF_BASE_S", "0.05")),
            backoff_max_s=float(env.get("EA_BACKOFF_MAX_S", "0.8")),
            faults=env.get("EA_FAULTS", ""),
            fault_seed=env.get("EA_FAULT_SEED", "0"),
        )
