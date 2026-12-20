"""ChatOpenAI with a committed, content-addressed response cache.

Modes:
    record  - serve from cache; on a miss call the API and append the response.
    replay  - serve from cache; a miss raises (used in CI: no API key needed).
    off     - always call the API, never write.

The cache key covers the model, the canonical message contents (type, text, tool calls,
tool-call ids), and the request kwargs (bound tools, tool_choice, ...). Volatile fields
such as message ids and response metadata are excluded so keys are stable across runs.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    ToolMessage,
    message_to_dict,
    messages_from_dict,
)
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_openai import ChatOpenAI
from pydantic import PrivateAttr

CacheMode = Literal["record", "replay", "off"]

# USD per 1M tokens (input, output). Used only to report estimated spend of a run.
PRICES: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
}


class CacheMiss(RuntimeError):
    pass


def _canon(m: BaseMessage) -> dict[str, Any]:
    out: dict[str, Any] = {"type": m.type, "content": m.content}
    if isinstance(m, AIMessage) and m.tool_calls:
        out["tool_calls"] = [
            {"name": tc["name"], "args": tc["args"], "id": tc.get("id")} for tc in m.tool_calls
        ]
    if isinstance(m, ToolMessage):
        out["tool_call_id"] = m.tool_call_id
    return out


@dataclass
class UsageCounter:
    api_calls: int = 0
    cache_hits: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0

    def as_dict(self) -> dict[str, int]:
        return dict(self.__dict__)


@dataclass
class LLMCache:
    path: Path
    mode: CacheMode
    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    usage: UsageCounter = field(default_factory=UsageCounter)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @classmethod
    def open(cls, path: Path, mode: CacheMode) -> LLMCache:
        cache = cls(path=path, mode=mode)
        if path.exists():
            for line in path.read_text().splitlines():
                if line.strip():
                    rec = json.loads(line)
                    cache.entries[rec["key"]] = rec
        return cache

    def count(self, msg: BaseMessage) -> dict[str, Any]:
        """Record token usage of one real API call; return its usage dict."""
        usage: dict[str, Any] = dict(getattr(msg, "usage_metadata", None) or {})
        self.usage.api_calls += 1
        self.usage.input_tokens += int(usage.get("input_tokens", 0))
        self.usage.output_tokens += int(usage.get("output_tokens", 0))
        details = usage.get("input_token_details") or {}
        self.usage.cached_input_tokens += int(details.get("cache_read", 0) or 0)
        return usage

    async def put(self, key: str, record: dict[str, Any]) -> None:
        async with self._lock:
            self.entries[key] = record
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as fh:
                fh.write(json.dumps(record, sort_keys=True) + "\n")


class CachedChatOpenAI(ChatOpenAI):
    _cache: LLMCache | None = PrivateAttr(default=None)

    def attach_cache(self, cache: LLMCache) -> CachedChatOpenAI:
        self._cache = cache
        return self

    def _key(
        self, messages: list[BaseMessage], stop: list[str] | None, kwargs: dict[str, Any]
    ) -> str:
        payload = {
            "model": self.model_name,
            "temperature": self.temperature,
            "messages": [_canon(m) for m in messages],
            "stop": stop,
            "kwargs": kwargs,
        }
        blob = json.dumps(payload, sort_keys=True, default=str)
        return hashlib.sha256(blob.encode()).hexdigest()

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        cache = self._cache
        if cache is None or cache.mode == "off":
            result = await super()._agenerate(messages, stop, run_manager, **kwargs)
            if cache is not None:
                cache.count(result.generations[0].message)
            return result
        key = self._key(messages, stop, kwargs)
        hit = cache.entries.get(key)
        if hit is not None:
            cache.usage.cache_hits += 1
            msg = messages_from_dict([hit["message"]])[0]
            return ChatResult(generations=[ChatGeneration(message=msg)])
        if cache.mode == "replay":
            raise CacheMiss(f"no cached response for key {key[:12]} (model={self.model_name})")
        result = await super()._agenerate(messages, stop, run_manager, **kwargs)
        msg = result.generations[0].message
        usage = cache.count(msg)
        stored = AIMessage(
            content=msg.content,
            tool_calls=getattr(msg, "tool_calls", []),
            usage_metadata=usage or None,
        )
        await cache.put(
            key, {"key": key, "model": self.model_name, "message": message_to_dict(stored)}
        )
        return result


def make_llm(model: str, cache: LLMCache) -> CachedChatOpenAI:
    extra: dict[str, Any] = {}
    if cache.mode == "replay" and not os.environ.get("OPENAI_API_KEY"):
        extra["api_key"] = "replay-mode-no-key"  # never used: replay never calls the API
    llm = CachedChatOpenAI(model=model, temperature=0, seed=7, max_retries=3, timeout=60, **extra)
    return llm.attach_cache(cache)


def estimate_cost_usd(model: str, usage: UsageCounter) -> float | None:
    if model not in PRICES:
        return None
    pin, pout = PRICES[model]
    return round((usage.input_tokens * pin + usage.output_tokens * pout) / 1e6, 4)
