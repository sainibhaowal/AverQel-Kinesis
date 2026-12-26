"""Query-owned ordered turn events for live display and replay.

This module is deliberately independent of DeepSpace. Query persists its own
event list inside assistant-message metadata, and the Query frontend renders
that list in order. Tool payloads are bounded before they leave the backend so a
large document read cannot turn a chat message into an unbounded blob.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, cast

AGENT_EVENT_SCHEMA_VERSION = 1

AGENT_EVENT_KINDS = (
    "turn_start",
    "thinking",
    "tool_call",
    "tool_result",
    "agent_start",
    "agent_end",
    "answer",
    "error",
)

MAX_AGENT_EVENTS = 240
MAX_THINKING_CHARS = 12_000
MAX_TOOL_INPUT_CHARS = 16_000
MAX_TOOL_OUTPUT_CHARS = 24_000
MAX_DETAIL_CHARS = 6_000

EventStatus = Literal["pending", "running", "completed", "error"]


def _utc_now() -> str:
    return datetime.now(tz=UTC).isoformat().replace("+00:00", "Z")


def _bounded_text(value: Any, limit: int) -> str:
    if value is None:
        return ""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 32)].rstrip() + "\n… [truncated]"


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list | tuple | set):
        return [_json_safe(item) for item in value]
    return str(value)


@dataclass(slots=True)
class QueryAgentEvent:
    """One ordered entry in a Query turn timeline."""

    id: str
    sequence: int
    kind: str
    status: EventStatus
    title: str
    detail: str = ""
    tool_name: str | None = None
    tool_input: str | None = None
    tool_output: str | None = None
    tool_call_id: str | None = None
    agent_id: str | None = None
    parent_agent_id: str | None = None
    parent_tool_call_id: str | None = None
    started_at: str = field(default_factory=_utc_now)
    completed_at: str | None = None
    duration_ms: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "sequence": self.sequence,
            "kind": self.kind,
            "status": self.status,
            "title": _bounded_text(self.title, 240),
            "detail": _bounded_text(self.detail, MAX_DETAIL_CHARS),
            "tool_name": self.tool_name,
            "tool_input": _bounded_text(self.tool_input, MAX_TOOL_INPUT_CHARS) or None,
            "tool_output": _bounded_text(self.tool_output, MAX_TOOL_OUTPUT_CHARS) or None,
            "tool_call_id": self.tool_call_id,
            "agent_id": self.agent_id,
            "parent_agent_id": self.parent_agent_id,
            "parent_tool_call_id": self.parent_tool_call_id,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "duration_ms": self.duration_ms,
            "metadata": _json_safe(self.metadata),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> QueryAgentEvent | None:
        kind = str(payload.get("kind") or "").strip()
        if kind not in AGENT_EVENT_KINDS:
            return None
        raw_status = str(payload.get("status") or "completed")
        status: EventStatus = (
            cast(EventStatus, raw_status)
            if raw_status in {"pending", "running", "completed", "error"}
            else "completed"
        )
        try:
            sequence = int(payload.get("sequence") or 0)
        except (TypeError, ValueError):
            sequence = 0

        def _optional_str(key: str) -> str | None:
            value = payload.get(key)
            return value if isinstance(value, str) and value else None

        def _optional_float(key: str) -> float | None:
            value = payload.get(key)
            try:
                return float(value) if value is not None else None
            except (TypeError, ValueError):
                return None

        metadata = payload.get("metadata")
        return cls(
            id=str(payload.get("id") or uuid.uuid4()),
            sequence=max(0, sequence),
            kind=kind,
            status=status,
            title=str(payload.get("title") or kind.replace("_", " ").title()),
            detail=str(payload.get("detail") or ""),
            tool_name=_optional_str("tool_name"),
            tool_input=_optional_str("tool_input"),
            tool_output=_optional_str("tool_output"),
            tool_call_id=_optional_str("tool_call_id"),
            agent_id=_optional_str("agent_id"),
            parent_agent_id=_optional_str("parent_agent_id"),
            parent_tool_call_id=_optional_str("parent_tool_call_id"),
            started_at=str(payload.get("started_at") or _utc_now()),
            completed_at=_optional_str("completed_at"),
            duration_ms=_optional_float("duration_ms"),
            metadata=metadata if isinstance(metadata, dict) else {},
        )


class QueryAgentEventLog:
    """Mutable, bounded event log for one Query turn."""

    def __init__(self) -> None:
        self._events: list[QueryAgentEvent] = []
        self._index: dict[str, int] = {}
        self._sequence = 0

    def __len__(self) -> int:
        return len(self._events)

    @property
    def events(self) -> list[QueryAgentEvent]:
        return list(self._events)

    def get(self, event_id: str) -> QueryAgentEvent | None:
        index = self._index.get(event_id)
        return self._events[index] if index is not None else None

    def _next_id(self, prefix: str) -> str:
        return f"{prefix}_{uuid.uuid4().hex[:16]}"

    def _append(self, event: QueryAgentEvent) -> QueryAgentEvent:
        self._sequence += 1
        event.sequence = self._sequence
        self._events.append(event)
        self._index[event.id] = len(self._events) - 1
        if len(self._events) > MAX_AGENT_EVENTS:
            removed = self._events.pop(0)
            self._index.pop(removed.id, None)
            self._index = {item.id: position for position, item in enumerate(self._events)}
        return event

    def add(
        self,
        *,
        kind: str,
        title: str,
        status: EventStatus = "running",
        detail: str = "",
        tool_name: str | None = None,
        tool_input: Any = None,
        tool_output: Any = None,
        tool_call_id: str | None = None,
        agent_id: str | None = None,
        parent_agent_id: str | None = None,
        parent_tool_call_id: str | None = None,
        metadata: dict[str, Any] | None = None,
        event_id: str | None = None,
        completed: bool = False,
    ) -> QueryAgentEvent:
        if kind not in AGENT_EVENT_KINDS:
            kind = "thinking"
        event = QueryAgentEvent(
            id=event_id or self._next_id(kind),
            sequence=0,
            kind=kind,
            status=status,
            title=title,
            detail=detail,
            completed_at=_utc_now() if completed or status == "completed" else None,
            tool_name=tool_name,
            tool_input=(
                _bounded_text(tool_input, MAX_TOOL_INPUT_CHARS) if tool_input is not None else None
            ),
            tool_output=(
                _bounded_text(tool_output, MAX_TOOL_OUTPUT_CHARS)
                if tool_output is not None
                else None
            ),
            tool_call_id=tool_call_id,
            agent_id=agent_id,
            parent_agent_id=parent_agent_id,
            parent_tool_call_id=parent_tool_call_id,
            metadata=metadata or {},
        )
        return self._append(event)

    def update(
        self,
        event_id: str,
        *,
        status: EventStatus | None = None,
        title: str | None = None,
        detail: str | None = None,
        tool_name: str | None = None,
        tool_input: Any = None,
        tool_output: Any = None,
        completed: bool = False,
        duration_ms: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> QueryAgentEvent | None:
        event = self.get(event_id)
        if event is None:
            return None
        if status is not None:
            event.status = status
        if title is not None:
            event.title = title
        if detail is not None:
            event.detail = detail
        if tool_name is not None:
            event.tool_name = tool_name
        if tool_input is not None:
            event.tool_input = _bounded_text(tool_input, MAX_TOOL_INPUT_CHARS)
        if tool_output is not None:
            event.tool_output = _bounded_text(tool_output, MAX_TOOL_OUTPUT_CHARS)
        if metadata:
            event.metadata.update(_json_safe(metadata))
        if completed:
            event.completed_at = _utc_now()
            if duration_ms is not None:
                event.duration_ms = round(max(0.0, duration_ms), 1)
        return event

    def append_thinking(self, event_id: str, text: str) -> QueryAgentEvent | None:
        event = self.get(event_id)
        if event is None or not text:
            return event
        if len(event.detail) >= MAX_THINKING_CHARS:
            return event
        remaining = MAX_THINKING_CHARS - len(event.detail)
        event.detail = (event.detail + text[:remaining]).strip()
        return event

    def complete_running(self, *, status: EventStatus = "completed") -> list[QueryAgentEvent]:
        completed: list[QueryAgentEvent] = []
        for event in self._events:
            if event.status == "running":
                event.status = status
                event.completed_at = _utc_now()
                completed.append(event)
        return completed

    def to_list(self) -> list[dict[str, Any]]:
        return [event.to_dict() for event in self._events]

    @classmethod
    def from_list(cls, payload: Any) -> QueryAgentEventLog:
        log = cls()
        if not isinstance(payload, list):
            return log
        for raw in payload:
            event = QueryAgentEvent.from_dict(raw) if isinstance(raw, dict) else None
            if event is not None:
                log._append(event)
        return log

    @staticmethod
    def serialize(payload: Any) -> list[dict[str, Any]]:
        return QueryAgentEventLog.from_list(payload).to_list()
