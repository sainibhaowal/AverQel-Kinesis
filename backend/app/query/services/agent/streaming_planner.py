"""Query-owned streaming planner.

The planner is the part of Query that reads the authorized scope, thinks, and
chooses the next RAG tool call. It is intentionally separate from DeepSpace's
agent runtime: Query owns its prompt, its tool schemas, its budgets, and this
stream adapter.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from app.providers.services.core.base import ChatProvider
from app.providers.services.core.types import ChatGenerateRequest

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class QueryPlannerResult:
    content: str = ""
    thinking_content: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)

    def to_generate_response(self) -> Any:
        from types import SimpleNamespace

        return SimpleNamespace(
            content=self.content,
            thinking_content=self.thinking_content or None,
            tool_calls=self.tool_calls or None,
            usage=self.usage,
        )


def _accumulate_tool_delta(
    accumulator: dict[int, dict[str, Any]],
    deltas: Any,
) -> list[tuple[int, dict[str, Any], str]]:
    """Merge provider tool-call fragments and return changed calls.

    Providers send either strict deltas or cumulative snapshots. The returned
    argument text is only the newly appended suffix so callers can stream it
    without duplicating text.
    """

    if isinstance(deltas, dict):
        deltas = [deltas]
    if not isinstance(deltas, list):
        return []

    changed: list[tuple[int, dict[str, Any], str]] = []
    for position, item in enumerate(deltas):
        if not isinstance(item, dict):
            continue
        raw_index = item.get("index", position)
        try:
            index = int(raw_index)
        except (TypeError, ValueError):
            index = position
        current = accumulator.setdefault(
            index,
            {
                "id": f"tool_{index}",
                "type": "function",
                "function": {"name": "", "arguments": ""},
            },
        )
        call_id = item.get("id")
        if isinstance(call_id, str) and call_id.strip():
            current["id"] = call_id.strip()

        function = item.get("function") if isinstance(item.get("function"), dict) else item
        name = function.get("name") if isinstance(function, dict) else None
        if isinstance(name, str) and name.strip():
            current["function"]["name"] = name.strip()

        arguments = function.get("arguments") if isinstance(function, dict) else None
        if isinstance(arguments, dict):
            arguments = json.dumps(arguments, ensure_ascii=False)
        appended = ""
        if isinstance(arguments, str) and arguments:
            previous = str(current["function"].get("arguments") or "")
            if arguments.startswith(previous):
                appended = arguments[len(previous) :]
                current["function"]["arguments"] = arguments
            elif not previous or not previous.startswith(arguments):
                appended = arguments
                current["function"]["arguments"] = previous + arguments
        changed.append((index, current, appended))
    return changed


class QueryStreamingPlanner:
    """Stream one Query planner round through a provider."""

    def __init__(self, provider: ChatProvider, request: ChatGenerateRequest) -> None:
        self._provider = provider
        self._request = request

    async def stream(self) -> AsyncIterator[dict[str, Any]]:
        stream_events = getattr(self._provider, "stream_generate_events", None)
        if not callable(stream_events):
            result = await asyncio.to_thread(self._provider.generate, self._request)
            yield {"type": "final", "result": self._result_from_response(result)}
            return

        accumulator: dict[int, dict[str, Any]] = {}
        content_parts: list[str] = []
        thinking_parts: list[str] = []
        usage: dict[str, int] = {}
        emitted_any = False

        try:
            async for event in stream_events(self._request):
                if not isinstance(event, dict):
                    continue
                event_type = str(event.get("type") or "delta").strip().lower()
                if event_type == "usage":
                    raw_usage = event.get("usage")
                    if isinstance(raw_usage, dict):
                        for key, value in raw_usage.items():
                            if isinstance(value, int | float):
                                usage[str(key)] = int(value)
                    continue
                if event_type in {"tool_calls_delta", "tool_call_delta", "tool_call", "tool_calls"}:
                    raw_deltas = (
                        event.get("tool_calls")
                        or event.get("tool_call")
                        or event.get("function_call")
                    )
                    for index, call, appended in _accumulate_tool_delta(accumulator, raw_deltas):
                        name = str((call.get("function") or {}).get("name") or "")
                        if not name:
                            continue
                        emitted_any = True
                        yield {
                            "type": "tool_delta",
                            "index": index,
                            "tool_name": name,
                            "tool_call_id": str(call.get("id") or f"tool_{index}"),
                            "arguments": str((call.get("function") or {}).get("arguments") or ""),
                            "arguments_delta": appended,
                        }
                    continue

                if event_type in {"thinking", "reasoning", "reasoning_delta"}:
                    text = event.get("text")
                    if not isinstance(text, str):
                        text = event.get("reasoning_content") or event.get("thinking")
                    if isinstance(text, str) and text:
                        emitted_any = True
                        thinking_parts.append(text)
                        yield {"type": "thinking", "text": text}
                    continue

                text = event.get("text")
                if not isinstance(text, str) or not text:
                    continue
                emitted_any = True
                content_parts.append(text)
                yield {"type": "delta", "text": text}
        except Exception:
            if emitted_any:
                raise
            logger.info("Query streaming planner rejected streaming; retrying non-streamed.")
            result = await asyncio.to_thread(self._provider.generate, self._request)
            yield {"type": "final", "result": self._result_from_response(result)}
            return

        tool_calls = [accumulator[index] for index in sorted(accumulator) if accumulator[index]]
        normalized_calls: list[dict[str, Any]] = []
        for index, call in enumerate(tool_calls):
            function = call.get("function")
            if not isinstance(function, dict) or not str(function.get("name") or "").strip():
                continue
            normalized_calls.append(
                {
                    "id": str(call.get("id") or f"tool_{index}"),
                    "type": "function",
                    "function": {
                        "name": str(function.get("name") or "").strip(),
                        "arguments": str(function.get("arguments") or "{}"),
                    },
                }
            )

        yield {
            "type": "final",
            "result": QueryPlannerResult(
                content="".join(content_parts),
                thinking_content="".join(thinking_parts),
                tool_calls=normalized_calls,
                usage=usage,
            ),
        }

    @staticmethod
    def _result_from_response(response: Any) -> QueryPlannerResult:
        return QueryPlannerResult(
            content=str(getattr(response, "content", "") or ""),
            thinking_content=str(getattr(response, "thinking_content", "") or ""),
            tool_calls=list(getattr(response, "tool_calls", None) or []),
            usage={
                str(key): int(value)
                for key, value in dict(getattr(response, "usage", {}) or {}).items()
                if isinstance(value, int | float)
            },
        )
