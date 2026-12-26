"""In-memory live event buffer for connected MCP server notifications.

Connected MCP servers can push asynchronous JSON-RPC notifications (such as
``notifications/resources/updated``, ``notifications/tools/list_changed``, or
custom server events) while a session is active.  This module records those
events per tenant/user scope so both DeepSpace's ``list_mcp_events`` tool and
the ``GET /api/v1/mcp/events`` API endpoint can inspect them.
"""

from __future__ import annotations

import threading
import uuid
from collections import deque
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

MAX_EVENTS_PER_SCOPE = 200
_GLOBAL_SCOPE = ("*", "*")


@dataclass(frozen=True, slots=True)
class MCPLiveEvent:
    """One live notification received from a connected MCP server."""

    id: str
    server: str
    event: str
    description: str | None
    args: dict[str, Any] | None
    data: Any
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""
        return asdict(self)


_LOCK = threading.Lock()
_EVENT_BUCKETS: dict[tuple[str, str], deque[MCPLiveEvent]] = {}


def _normalize_scope(tenant_id: str | None, user_id: str | None) -> tuple[str, str]:
    t = str(tenant_id).strip() if tenant_id else "*"
    u = str(user_id).strip() if user_id else "*"
    return (t or "*", u or "*")


def _serialize_data(value: Any) -> Any:
    """Convert Pydantic models or arbitrary notification params to JSON-safe values."""
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(k): _serialize_data(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_serialize_data(item) for item in value]
    return str(value)


def record_mcp_event(
    *,
    server: str,
    event: str,
    data: Any = None,
    description: str | None = None,
    args: dict[str, Any] | None = None,
    tenant_id: str | None = None,
    user_id: str | None = None,
) -> MCPLiveEvent:
    """Record a live MCP notification event for the given tenant/user scope."""
    scope = _normalize_scope(tenant_id, user_id)
    entry = MCPLiveEvent(
        id=str(uuid.uuid4()),
        server=str(server).strip() or "mcp",
        event=str(event).strip() or "notification",
        description=description,
        args=_serialize_data(args) if isinstance(args, dict) else None,
        data=_serialize_data(data),
        created_at=datetime.now(UTC).isoformat(),
    )
    with _LOCK:
        bucket = _EVENT_BUCKETS.get(scope)
        if bucket is None:
            bucket = deque(maxlen=MAX_EVENTS_PER_SCOPE)
            _EVENT_BUCKETS[scope] = bucket
        bucket.appendleft(entry)
    return entry


def list_mcp_events(
    *,
    tenant_id: str | None = None,
    user_id: str | None = None,
    server: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Return recorded live MCP events ordered newest-first."""
    bounded_limit = max(1, min(int(limit), MAX_EVENTS_PER_SCOPE))
    scope = _normalize_scope(tenant_id, user_id)
    server_filter = server.strip().lower() if server and server.strip() else None

    with _LOCK:
        candidates: list[MCPLiveEvent] = []
        scoped = _EVENT_BUCKETS.get(scope)
        if scoped:
            candidates.extend(scoped)
        if scope != _GLOBAL_SCOPE:
            global_bucket = _EVENT_BUCKETS.get(_GLOBAL_SCOPE)
            if global_bucket:
                candidates.extend(global_bucket)

    candidates.sort(key=lambda item: item.created_at, reverse=True)
    results: list[dict[str, Any]] = []
    for item in candidates:
        if server_filter and item.server.lower() != server_filter:
            continue
        results.append(item.to_dict())
        if len(results) >= bounded_limit:
            break
    return results


def clear_mcp_events(
    *,
    tenant_id: str | None = None,
    user_id: str | None = None,
    server: str | None = None,
) -> int:
    """Clear recorded live MCP events for the given scope; return removed count."""
    scope = _normalize_scope(tenant_id, user_id)
    server_filter = server.strip().lower() if server and server.strip() else None
    removed = 0
    with _LOCK:
        for target_scope in (scope, _GLOBAL_SCOPE) if scope != _GLOBAL_SCOPE else (scope,):
            bucket = _EVENT_BUCKETS.get(target_scope)
            if not bucket:
                continue
            if server_filter is None:
                removed += len(bucket)
                bucket.clear()
            else:
                kept = [item for item in bucket if item.server.lower() != server_filter]
                removed += len(bucket) - len(kept)
                bucket.clear()
                bucket.extend(kept)
    return removed
