from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from enterprise_agent.config import Settings
from enterprise_agent.mcp_server.toolkit import Toolkit
from enterprise_agent.seed import build_databases


@pytest.fixture()
def data_dir(tmp_path: Path) -> Path:
    build_databases(tmp_path)
    return tmp_path


@pytest.fixture()
def make_toolkit(data_dir: Path):
    def _make(**overrides: object) -> Toolkit:
        base = Settings.from_env()
        settings = dataclasses.replace(
            base,
            data_dir=data_dir,
            kb_url=None,
            tool_timeout_s=0.3,
            backoff_base_s=0.001,
            backoff_max_s=0.005,
            faults="",
            resilience=True,
            max_attempts=4,
        )
        return Toolkit(dataclasses.replace(settings, **overrides))  # type: ignore[arg-type]

    return _make
