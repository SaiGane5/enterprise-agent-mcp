"""A scripted chat model so the LangGraph workflow can be tested without any API."""

from __future__ import annotations

import itertools
import json
from collections.abc import Callable, Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

Script = Callable[[str, list[BaseMessage], list[str]], AIMessage]
_ids = itertools.count()


def call(name: str, **args: Any) -> dict[str, Any]:
    return {"name": name, "args": args, "id": f"call_{next(_ids)}", "type": "tool_call"}


class ScriptedLLM(BaseChatModel):
    script: Any
    bound: list[str] = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Any:  # type: ignore[override]
        names = []
        for t in tools:
            names.append(t.name if hasattr(t, "name") else t.__name__)
        return ScriptedLLM(script=self.script, bound=names)

    def _generate(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        system = next((m.content for m in messages if isinstance(m, SystemMessage)), "")
        msg = self.script(str(system), messages, self.bound)
        return ChatResult(generations=[ChatGeneration(message=msg)])


def tools_done(messages: list[BaseMessage]) -> list[str]:
    return [m.name or "" for m in messages if isinstance(m, ToolMessage)] + [
        tc["name"] for m in messages if isinstance(m, AIMessage) for tc in m.tool_calls
    ]


def triage_script(
    route: str, team: str | None, tools_plan: list[dict[str, Any]], answer: str
) -> Script:
    """Script for one ticket: enrichment calls ``tools_plan`` then stops."""

    def script(system: str, messages: list[BaseMessage], bound: list[str]) -> AIMessage:
        made = [tc["name"] for m in messages if isinstance(m, AIMessage) for tc in m.tool_calls]
        if "Classification" in bound:
            return AIMessage(
                "",
                tool_calls=[
                    call(
                        "Classification",
                        category="hardware",
                        priority="P3",
                        issue_summary="x",
                        services_mentioned=[],
                        mentions_recurrence=False,
                        involves_own_device=True,
                    )
                ],
            )
        if "Decision" in bound:
            return AIMessage(
                "",
                tool_calls=[
                    call(
                        "Decision",
                        route=route,
                        team=team,
                        priority="P3",
                        policy_ids=["KB-106"],
                        rationale="per policy",
                    )
                ],
            )
        if "enrichment phase" in system:
            if not made:
                return AIMessage("", tool_calls=[call(p["name"], **p["args"]) for p in tools_plan])
            return AIMessage("done")
        if "policy-lookup phase" in system:
            if not made:
                return AIMessage("", tool_calls=[call("search_policies", query="laptop screen")])
            if "get_policy" in bound and made == ["search_policies"]:
                return AIMessage("", tool_calls=[call("get_policy", policy_id="KB-106")])
            return AIMessage("done")
        return AIMessage(answer)

    return script


def dump(x: Any) -> str:
    return json.dumps(x)
