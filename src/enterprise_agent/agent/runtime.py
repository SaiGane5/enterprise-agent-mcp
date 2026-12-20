"""Connect the agent to the MCP server (stdio subprocess) via langchain-mcp-adapters."""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools

SERVER_NAME = "helpdesk"


def server_env(overrides: dict[str, str]) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k.startswith(("EA_", "PATH", "HOME", "PYTHON"))}
    env.update(overrides)
    return env


@asynccontextmanager
async def mcp_tools(env_overrides: dict[str, str]) -> AsyncIterator[dict[str, BaseTool]]:
    """Spawn the MCP server once and yield its tools as LangChain tools, keyed by name."""
    client = MultiServerMCPClient(
        {
            SERVER_NAME: {
                "transport": "stdio",
                "command": sys.executable,
                "args": ["-m", "enterprise_agent.mcp_server"],
                "env": server_env(env_overrides),
            }
        }
    )
    async with client.session(SERVER_NAME) as session:
        tools: list[BaseTool] = await load_mcp_tools(session)
        yield {t.name: t for t in tools}


async def run_ticket(graph: Any, ticket_id: str) -> dict[str, Any]:
    state: dict[str, Any] = await graph.ainvoke(
        {"ticket_id": ticket_id, "evidence": [], "trace": [], "outputs": {}},
        {"recursion_limit": 40},
    )
    return state
