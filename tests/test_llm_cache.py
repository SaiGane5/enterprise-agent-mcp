from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, message_to_dict

from enterprise_agent.agent.llm import CacheMiss, LLMCache, make_llm


async def test_replay_miss_raises_and_never_calls_api(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    llm = make_llm("gpt-4o-mini", LLMCache.open(tmp_path / "c.jsonl", "replay"))
    with pytest.raises(CacheMiss):
        await llm.ainvoke([HumanMessage("hi")])


async def test_replay_hit_round_trips_tool_calls(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    cache = LLMCache.open(tmp_path / "c.jsonl", "replay")
    llm = make_llm("gpt-4o-mini", cache)
    msgs = [SystemMessage("sys"), HumanMessage("ticket")]
    key = llm._key(msgs, None, {})
    stored = AIMessage(
        "", tool_calls=[{"name": "get_ticket", "args": {"ticket_id": "T-1"}, "id": "call_1"}]
    )
    await cache.put(key, {"key": key, "model": "gpt-4o-mini", "message": message_to_dict(stored)})
    reopened = LLMCache.open(tmp_path / "c.jsonl", "replay")
    out = await make_llm("gpt-4o-mini", reopened).ainvoke(msgs)
    assert out.tool_calls[0]["args"] == {"ticket_id": "T-1"}
    assert reopened.usage.cache_hits == 1


def test_key_ignores_volatile_message_fields(tmp_path):
    llm = make_llm("gpt-4o-mini", LLMCache.open(tmp_path / "c.jsonl", "replay"))
    a = AIMessage("x", id="run-1", response_metadata={"system_fingerprint": "a"})
    b = AIMessage("x", id="run-2", response_metadata={"system_fingerprint": "b"})
    assert llm._key([a], None, {}) == llm._key([b], None, {})
    assert llm._key([a], None, {}) != llm._key([AIMessage("y")], None, {})
