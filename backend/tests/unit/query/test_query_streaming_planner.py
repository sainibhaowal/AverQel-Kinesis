from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.query.services.agent.streaming_planner import QueryStreamingPlanner


class StreamingProvider:
    supports_tool_calling = True

    def __init__(self, events: list[dict[str, object]]) -> None:
        self.events = events
        self.requests: list[object] = []

    async def stream_generate_events(self, request: object):
        self.requests.append(request)
        for event in self.events:
            yield event


class NonStreamingProvider:
    supports_tool_calling = False

    def __init__(self) -> None:
        self.requests: list[object] = []

    def generate(self, request: object):
        self.requests.append(request)
        return SimpleNamespace(
            content="Fallback answer",
            thinking_content="Fallback thought",
            tool_calls=None,
            usage={"completion_tokens": 7},
        )


@pytest.mark.asyncio
async def test_streaming_planner_emits_live_thinking_and_accumulates_tool_call_fragments() -> None:
    provider = StreamingProvider(
        [
            {"type": "thinking", "text": "Need "},
            {"type": "thinking", "text": "scoped evidence."},
            {"type": "delta", "text": "Searching the scope."},
            {
                "type": "tool_calls_delta",
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "call_1",
                        "function": {"name": "search_documents", "arguments": '{"query":'},
                    }
                ],
            },
            {
                "type": "tool_calls_delta",
                "tool_calls": [
                    {
                        "index": 0,
                        "function": {"arguments": '"refund policy"}'},
                    }
                ],
            },
            {"type": "usage", "usage": {"completion_tokens": 42, "prompt_tokens": 900}},
        ]
    )
    request = SimpleNamespace(model="test-model", messages=[{"role": "user", "content": "q"}])

    items = [item async for item in QueryStreamingPlanner(provider, request).stream()]

    assert [item["type"] for item in items] == [
        "thinking",
        "thinking",
        "delta",
        "tool_delta",
        "tool_delta",
        "final",
    ]
    final = items[-1]["result"]
    assert final.thinking_content == "Need scoped evidence."
    assert final.content == "Searching the scope."
    assert final.usage == {"completion_tokens": 42, "prompt_tokens": 900}
    assert len(final.tool_calls) == 1
    assert final.tool_calls[0]["id"] == "call_1"
    assert final.tool_calls[0]["function"]["name"] == "search_documents"
    assert json.loads(final.tool_calls[0]["function"]["arguments"]) == {"query": "refund policy"}


@pytest.mark.asyncio
async def test_streaming_planner_falls_back_when_provider_has_no_event_stream() -> None:
    provider = NonStreamingProvider()
    request = SimpleNamespace(model="test-model", messages=[])

    items = [item async for item in QueryStreamingPlanner(provider, request).stream()]

    assert len(items) == 1
    assert items[0]["type"] == "final"
    result = items[0]["result"]
    assert result.content == "Fallback answer"
    assert result.thinking_content == "Fallback thought"
    assert result.usage == {"completion_tokens": 7}
    assert provider.requests == [request]


@pytest.mark.asyncio
async def test_streaming_planner_ignores_incomplete_tool_calls_without_names() -> None:
    provider = StreamingProvider(
        [
            {
                "type": "tool_calls_delta",
                "tool_calls": [{"index": 0, "id": "call_1", "function": {"arguments": "{}"}}],
            }
        ]
    )
    request = SimpleNamespace(model="test-model", messages=[])

    items = [item async for item in QueryStreamingPlanner(provider, request).stream()]

    final = items[-1]["result"]
    assert final.tool_calls == []
