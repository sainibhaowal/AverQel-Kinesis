"""The read side of DeepSpace's typed session event log.

DeepSpace records a typed event for every turn, step, tool call, tool result,
and delegation it makes.  The log is durable, but nothing could read it: an
agent could not look up what it did in an earlier conversation, and an
operator could not audit a turn's tool timeline.

This module is that read side.  It offers five queries over the log:

* :meth:`SessionQueryService.search_sessions` finds the conversations whose
  events mention a text.
* :meth:`SessionQueryService.search_events` finds the events of one
  conversation that mention a text.
* :meth:`SessionQueryService.read_event` reads one event with its neighbours.
* :meth:`SessionQueryService.trace_session` reads a conversation's timeline.
* :meth:`SessionQueryService.trace_event` reads the lineage of one event.

Every read is scoped to the tenant and the user that own the conversation.  A
conversation that belongs to somebody else is reported as not found, so a
caller never learns that it exists.

The database narrows a search with a case-insensitive ``LIKE`` over the tool
name, the event type, and the rendered payload.  The matcher in this module
decides what matched, so the answer is the same whether or not the database
narrowed the rows.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .query_service import SessionQueryService, ToolObservation

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import Text, bindparam, cast, func, or_, select, text
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import BindParameter, ColumnElement

from app.core.config import get_settings
from app.deepspace.models.conversations.conversation import Conversation
from app.deepspace.models.conversations.message import Message
from app.deepspace.models.conversations.session_event import DeepSpaceSessionEvent
from app.deepspace.services.sessions.session_events import (
    ASSISTANT_MESSAGE,
    PLAN_REVIEWED,
    PLAN_SUBMITTED,
    STEP_END,
    STEP_START,
    SUBAGENT_DESCRIPTOR,
    SUBAGENT_END,
    SUBAGENT_PRESET,
    SUBAGENT_RESULT,
    SUBAGENT_SPAWN,
    SUBAGENT_START,
    TOOL_CALL,
    TOOL_RESULT,
    TURN_END,
    TURN_START,
)

MAX_SESSION_RESULTS = 50

MAX_EVENT_RESULTS = 100

MAX_TRACE_EVENTS = 2_000

MAX_SEARCH_SCAN = 2_000

EXCERPT_CHARS = 240

SUMMARY_CHARS = 160

_LIKE_ESCAPE = "\\"

_TURN_EVENTS = (TURN_START, TURN_END)

_STEP_EVENTS = (STEP_START, STEP_END)


def _terms(query: str) -> list[str]:
    """Return the case-folded terms of a search query.

    A query is split on whitespace, so ``"database migration"`` asks for
    events that mention both words rather than for that exact phrase.

    Args:
        query: The text the caller asked for.

    Returns:
        The terms, lowercased and without duplicates.
    """
    seen: list[str] = []
    for term in str(query or "").lower().split():
        if term and term not in seen:
            seen.append(term)
    return seen


def _like_pattern(term: str) -> str:
    """Return the ``LIKE`` pattern that matches one term literally.

    Args:
        term: The term to match.

    Returns:
        The pattern, with the wildcards in the term escaped.
    """
    escaped = (
        term.replace(_LIKE_ESCAPE, _LIKE_ESCAPE * 2)
        .replace("%", f"{_LIKE_ESCAPE}%")
        .replace("_", f"{_LIKE_ESCAPE}_")
    )
    return f"%{escaped}%"


def _payload_is_searchable() -> bool:
    """Report whether the database can search an event's payload.

    An encrypted payload is ciphertext in the database, so a SQL text match
    on the column cannot find a term in it.  The matcher reads the decrypted
    payload instead, so the query narrows by the columns that stay plaintext
    and the matcher applies every term.

    Returns:
        True when payloads are stored as plaintext and can be searched in
        SQL.
    """
    return not bool(getattr(get_settings(), "deepspace_session_log_encryption", False))


def _term_condition(term: str, index: int) -> ColumnElement[bool]:
    """Return the condition that finds one term in an event's text.

    The event's text is its tool name, its event type, and its payload
    rendered as text.  The three are searched separately, because one term
    never spans two of them.  The condition applies only to a plaintext
    payload; :func:`_payload_is_searchable` decides whether it runs.

    Args:
        term: The term to find.
        index: The term's position in the query, which names the parameter.

    Returns:
        The condition.
    """
    pattern: BindParameter[str] = bindparam(f"term_{index}", value=_like_pattern(term))
    return or_(
        DeepSpaceSessionEvent.tool_name.ilike(pattern, escape=_LIKE_ESCAPE),
        DeepSpaceSessionEvent.event_type.ilike(pattern, escape=_LIKE_ESCAPE),
        cast(DeepSpaceSessionEvent.payload, Text).ilike(pattern, escape=_LIKE_ESCAPE),
    )


def _term_conditions(terms: list[str]) -> list[ColumnElement[bool]]:
    """Return the conditions that find every term of a query.

    Args:
        terms: The terms to find.

    Returns:
        One condition per term, which together require every term.
    """
    return [_term_condition(term, index) for index, term in enumerate(terms)]


def _payload_text(payload: dict[str, Any] | None) -> str:
    """Return one event's payload rendered as text.

    The rendering matches the text the database stores, so a term that the
    database finds is a term the matcher finds too.

    Args:
        payload: The event's payload.

    Returns:
        The rendered payload.
    """
    if not payload:
        return ""
    try:
        return json.dumps(payload)
    except (TypeError, ValueError):
        return str(payload)


def _event_parts(event: DeepSpaceSessionEvent) -> dict[str, str]:
    """Return the lowercased text of one event.

    Args:
        event: The event to read.

    Returns:
        The tool name, the event type, and the rendered payload.
    """
    return {
        "tool_name": str(event.tool_name or "").lower(),
        "event_type": str(event.event_type or "").lower(),
        "payload": _payload_text(event.payload).lower(),
    }


def _matches(parts: dict[str, str], terms: list[str]) -> bool:
    """Report whether one event mentions every term of a query.

    Args:
        parts: The event's text.
        terms: The terms to find.

    Returns:
        True when every term appears in the event's text.
    """
    return all(any(term in part for part in parts.values()) for term in terms)


def _excerpt(text: str, terms: list[str]) -> str:
    """Return the part of one text that carries the query.

    Args:
        text: The text to excerpt.
        terms: The terms to find.

    Returns:
        A short excerpt around the first term, or the start of the text when
        no term is in it.
    """
    if not text:
        return ""
    lowered = text.lower()
    position = -1
    for term in terms:
        found = lowered.find(term)
        if found >= 0 and (position < 0 or found < position):
            position = found
    if position < 0:
        return text[:EXCERPT_CHARS].strip()
    start = max(0, position - EXCERPT_CHARS // 3)
    end = min(len(text), start + EXCERPT_CHARS)
    excerpt = text[start:end].strip()
    if start > 0:
        excerpt = f"…{excerpt}"
    if end < len(text):
        excerpt = f"{excerpt}…"
    return excerpt


def _summary(event: DeepSpaceSessionEvent) -> str:
    """Return one line that says what one event records.

    Args:
        event: The event to summarize.

    Returns:
        The summary line.
    """
    event_type = str(event.event_type or "")
    tool_name = str(event.tool_name or "")
    payload = dict(event.payload or {})
    if event_type == TURN_START:
        return f"turn {event.turn} started"
    if event_type == TURN_END:
        return f"turn {event.turn} ended"
    if event_type == STEP_START:
        return f"step {event.step} started"
    if event_type == STEP_END:
        return f"step {event.step} ended"
    if event_type == TOOL_CALL:
        return f"called {tool_name}" if tool_name else "tool call"
    if event_type == TOOL_RESULT:
        return f"{tool_name} returned" if tool_name else "tool result"
    if event_type == SUBAGENT_SPAWN:
        label = str(payload.get("label") or "")
        return f"delegated to {label}" if label else "delegated to a child agent"
    if event_type == SUBAGENT_START:
        return f"child activation started ({payload.get('provider') or 'unknown provider'})"
    if event_type == SUBAGENT_PRESET:
        return f"child preset selected ({payload.get('agentPreset') or 'unknown'})"
    if event_type == SUBAGENT_END:
        return f"child activation ended ({payload.get('stop_reason') or 'unknown'})"
    if event_type == SUBAGENT_RESULT:
        return "the child agent finished"
    if event_type == SUBAGENT_DESCRIPTOR:
        return "child agent descriptor"
    if event_type == ASSISTANT_MESSAGE:
        text = str(payload.get("text") or "").strip().replace("\n", " ")
        return f"assistant message: {text[:SUMMARY_CHARS]}" if text else "assistant message"
    if event_type == PLAN_SUBMITTED:
        return "plan submitted"
    if event_type == PLAN_REVIEWED:
        return f"plan {payload.get('decision') or 'reviewed'}"
    return event_type or "event"


def _event_time(event: DeepSpaceSessionEvent) -> datetime:
    """Return the time one event was recorded.

    Args:
        event: The event to read.

    Returns:
        The event's time, or the earliest possible time when it has none.
    """
    created_at = event.created_at
    if created_at.tzinfo is None:
        return created_at.replace(tzinfo=UTC)
    return created_at


def _strongest(events: list[DeepSpaceSessionEvent], terms: list[str]) -> DeepSpaceSessionEvent:
    """Return the event that names the query most directly.

    A term in the tool name is the strongest signal, because the tool name
    says what the agent did.  The earliest event wins a tie, so the result
    points at where the topic entered the conversation.

    Args:
        events: The matching events of one conversation.
        terms: The terms of the query.

    Returns:
        The strongest event.
    """

    def rank(event: DeepSpaceSessionEvent) -> tuple[int, int]:
        parts = _event_parts(event)
        named = sum(1 for term in terms if term in parts["tool_name"])
        return (-named, int(event.seq))

    return min(events, key=rank)


def _event_row(event: DeepSpaceSessionEvent) -> dict[str, Any]:
    """Return one event as a model-facing row.

    Args:
        event: The event to project.

    Returns:
        The row.
    """
    return {
        "seq": int(event.seq),
        "event_type": str(event.event_type or ""),
        "tool_name": str(event.tool_name) if event.tool_name else None,
        "turn": event.turn,
        "step": event.step,
        "summary": _summary(event),
    }


def _full_event(event: DeepSpaceSessionEvent) -> dict[str, Any]:
    """Return one event in full.

    Args:
        event: The event to project.

    Returns:
        The event's fields, including its whole payload.
    """
    return {
        "seq": int(event.seq),
        "event_type": str(event.event_type or ""),
        "tool_name": str(event.tool_name) if event.tool_name else None,
        "turn": event.turn,
        "step": event.step,
        "run_id": str(event.run_id) if event.run_id else None,
        "subagent_id": str(event.subagent_id) if event.subagent_id else None,
        "created_at": event.created_at.isoformat() if event.created_at else None,
        "payload": dict(event.payload or {}),
        "summary": _summary(event),
    }


FTS5_TABLE = "deepspace_session_event_fts5"

FTS5_TRIGGERS = (
    f"CREATE TRIGGER IF NOT EXISTS {FTS5_TABLE}_ai AFTER INSERT ON deepspace_session_event BEGIN "
    f"INSERT INTO {FTS5_TABLE} (rowid, tenant_id, user_id, conversation_id, event_type, tool_name, payload_text) "
    f"VALUES (new.id, new.tenant_id, new.user_id, new.conversation_id, new.event_type, new.tool_name, "
    f"json_extract(new.payload, '$.text') || ' ' || json_extract(new.payload, '$.content') || ' ' || "
    f"json_extract(new.payload, '$.message') || ' ' || new.tool_name || ' ' || new.event_type); END;",
    f"CREATE TRIGGER IF NOT EXISTS {FTS5_TABLE}_ad AFTER DELETE ON deepspace_session_event BEGIN "
    f"INSERT INTO {FTS5_TABLE} ({FTS5_TABLE}, rowid, tenant_id, user_id, conversation_id, event_type, tool_name, payload_text) "
    f"VALUES ('delete', old.id, old.tenant_id, old.user_id, old.conversation_id, old.event_type, old.tool_name, "
    f"json_extract(old.payload, '$.text') || ' ' || json_extract(old.payload, '$.content') || ' ' || "
    f"json_extract(old.payload, '$.message') || ' ' || old.tool_name || ' ' || old.event_type); END;",
    f"CREATE TRIGGER IF NOT EXISTS {FTS5_TABLE}_au AFTER UPDATE ON deepspace_session_event BEGIN "
    f"INSERT INTO {FTS5_TABLE} ({FTS5_TABLE}, rowid, tenant_id, user_id, conversation_id, event_type, tool_name, payload_text) "
    f"VALUES ('delete', old.id, old.tenant_id, old.user_id, old.conversation_id, old.event_type, old.tool_name, "
    f"json_extract(old.payload, '$.text') || ' ' || json_extract(old.payload, '$.content') || ' ' || "
    f"json_extract(old.payload, '$.message') || ' ' || old.tool_name || ' ' || old.event_type); "
    f"INSERT INTO {FTS5_TABLE} (rowid, tenant_id, user_id, conversation_id, event_type, tool_name, payload_text) "
    f"VALUES (new.id, new.tenant_id, new.user_id, new.conversation_id, new.event_type, new.tool_name, "
    f"json_extract(new.payload, '$.text') || ' ' || json_extract(new.payload, '$.content') || ' ' || "
    f"json_extract(new.payload, '$.message') || ' ' || new.tool_name || ' ' || new.event_type); END;",
)


def initialize_fts5(db: Session) -> None:
    """Create the FTS5 virtual table and triggers for full-text search.

    The table indexes all searchable fields of session events for fast
    full-text search across tenant/user boundaries.
    """
    db.execute(text(f"""
        CREATE VIRTUAL TABLE IF NOT EXISTS {FTS5_TABLE} USING fts5(
            tenant_id UNINDEXED,
            user_id UNINDEXED,
            conversation_id UNINDEXED,
            event_type,
            tool_name,
            payload_text,
            content='deepspace_session_event',
            content_rowid='id'
        );
    """))
    for trigger in FTS5_TRIGGERS:
        db.execute(text(trigger))
    db.commit()


def populate_fts5(db: Session, batch_size: int = 1000) -> int:
    """Populate the FTS5 table with existing events.

    Args:
        db: The database session.
        batch_size: Number of events to process per batch.

    Returns:
        Number of events indexed.
    """
    from sqlalchemy import select

    from app.deepspace.models.conversations.session_event import DeepSpaceSessionEvent

    total = db.execute(select(func.count(DeepSpaceSessionEvent.id))).scalar() or 0

    offset = 0
    indexed = 0
    while offset < total:
        rows = (
            db.execute(
                select(DeepSpaceSessionEvent)
                .order_by(DeepSpaceSessionEvent.id)
                .limit(batch_size)
                .offset(offset)
            )
            .scalars()
            .all()
        )

        if not rows:
            break

        for event in rows:
            pt = _payload_text(event.payload)
            db.execute(
                text(f"""
                INSERT INTO {FTS5_TABLE} (rowid, tenant_id, user_id, conversation_id, event_type, tool_name, payload_text)
                VALUES (:rowid, :tenant_id, :user_id, :conversation_id, :event_type, :tool_name, :payload_text)
            """),
                {
                    "rowid": event.id,
                    "tenant_id": str(event.tenant_id),
                    "user_id": str(event.user_id),
                    "conversation_id": str(event.conversation_id),
                    "event_type": event.event_type or "",
                    "tool_name": event.tool_name or "",
                    "payload_text": pt,
                },
            )
        db.commit()
        indexed += len(rows)
        offset += batch_size

    return indexed


def fts5_search_sessions(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    query: str,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Fast full-text search for sessions using FTS5.

    Uses the FTS5 virtual table for fast full-text search across all
    event fields, then groups by conversation.
    """
    from sqlalchemy import text

    terms = _terms(query)
    if not terms:
        return []

    # Build FTS5 query - use phrase matching for exact phrases, OR for terms
    fts_query = " ".join(f'"{term}"' for term in terms)

    sql = text(f"""
        SELECT DISTINCT fts.conversation_id,
               MAX(dse.created_at) as last_event,
               MAX(dse.seq) as max_seq,
               SNIPPET({FTS5_TABLE}, 0, '<mark>', '</mark>', '…', 32) as snippet
        FROM {FTS5_TABLE} fts
        JOIN deepspace_session_event dse ON fts.rowid = dse.id
        WHERE fts.tenant_id = :tenant_id
          AND fts.user_id = :user_id
          AND {FTS5_TABLE} MATCH :query
        GROUP BY fts.conversation_id
        ORDER BY MAX(dse.created_at) DESC
        LIMIT :limit
    """)

    rows = db.execute(
        sql,
        {
            "tenant_id": str(tenant_id),
            "user_id": str(user_id),
            "query": fts_query,
            "limit": max(1, min(limit, MAX_SESSION_RESULTS)),
        },
    ).all()

    results = []
    for row in rows:
        results.append(
            {
                "conversation_id": str(row.conversation_id),
                "title": "",  # Filled by caller
                "matched_event": {
                    "snippet": row.snippet,
                },
            }
        )
    return results


def fts5_search_events(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    query: str,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Fast full-text search for events within one conversation."""
    from sqlalchemy import text

    terms = _terms(query)
    if not terms:
        return []

    fts_query = " ".join(f'"{term}"' for term in _terms(query))

    sql = text(f"""
        SELECT fts.rowid, fts.event_type, fts.tool_name,
               SNIPPET({FTS5_TABLE}, 0, '<mark>', '</mark>', '…', 32) as snippet,
               dse.seq, dse.turn, dse.step, dse.created_at
        FROM {FTS5_TABLE} fts
        JOIN deepspace_session_event dse ON fts.rowid = dse.id
        WHERE fts.tenant_id = :tenant_id
          AND fts.user_id = :user_id
          AND fts.conversation_id = :conversation_id
          AND {FTS5_TABLE} MATCH :query
        ORDER BY dse.seq ASC
        LIMIT :limit
    """)

    rows = db.execute(
        sql,
        {
            "tenant_id": str(tenant_id),
            "user_id": str(user_id),
            "conversation_id": str(conversation_id),
            "query": fts_query,
            "limit": max(1, min(limit, MAX_EVENT_RESULTS)),
        },
    ).all()

    return [
        {
            "seq": int(row.seq),
            "event_type": row.event_type,
            "tool_name": row.tool_name,
            "turn": row.turn,
            "step": row.step,
            "excerpt": row.snippet,
        }
        for row in rows
    ]


def extract_tool_observations(
    events: list[DeepSpaceSessionEvent],
) -> list[ToolObservation]:
    """Extract structured observations from tool call/result events.

    Matches TOOL_CALL with its corresponding TOOL_RESULT and extracts
    a structured summary of what the tool did, its input, output, and outcome.
    """
    calls_by_seq: dict[int, DeepSpaceSessionEvent] = {}
    results_by_call: dict[int, DeepSpaceSessionEvent] = {}

    for event in events:
        if event.event_type == TOOL_CALL:
            calls_by_seq[event.seq] = event
        elif event.event_type == TOOL_RESULT:
            payload = dict(event.payload or {})
            call_seq = payload.get("call_seq")
            if isinstance(call_seq, int | str) and call_seq:
                results_by_call[int(call_seq)] = event

    observations = []
    for call_seq, call_event in sorted(calls_by_seq.items()):
        result_event = results_by_call.get(call_seq)

        call_payload = dict(call_event.payload or {})
        result_payload = dict(result_event.payload or {}) if result_event else {}

        status = "called"
        if result_event:
            status = str(result_payload.get("status") or "completed")
            if status in ("failed", "error"):
                status = "failed"

        # Summarize input
        input_summary = _summarize_tool_input(call_event.tool_name, call_payload)

        # Summarize output
        output_summary = ""
        error = None
        if result_event:
            output_summary = _summarize_tool_output(result_event.tool_name, result_payload)
            if status == "failed":
                error = str(
                    result_payload.get("error") or result_payload.get("message") or "Unknown error"
                )

        # Calculate duration
        duration_ms = None
        if result_event and call_event.created_at and result_event.created_at:
            duration_ms = int(
                (result_event.created_at - call_event.created_at).total_seconds() * 1000
            )

        from .query_service import ToolObservation

        observations.append(
            ToolObservation(
                tool_name=call_event.tool_name or "unknown",
                call_seq=call_seq,
                result_seq=result_event.seq if result_event else None,
                turn=call_event.turn if call_event.turn is not None else 0,
                step=call_event.step if call_event.step is not None else 0,
                status=status,
                input_summary=input_summary,
                output_summary=output_summary,
                duration_ms=duration_ms,
                error=error,
            )
        )

    return observations


def _summarize_tool_input(tool_name: str | None, payload: dict[str, Any]) -> str:
    """Create a one-line summary of tool input."""
    if not tool_name:
        return "unknown tool"

    # Tool-specific summarizers
    summarizers: dict[str, Callable[[dict[str, Any]], str]] = {
        "bash": lambda p: f"cmd: {p.get('command', '')[:80]}",
        "pwsh": lambda p: f"cmd: {p.get('command', '')[:80]}",
        "fs_read": lambda p: f"read {p.get('path', '')}",
        "fs_write": lambda p: f"write {p.get('path', '')} ({len(p.get('content', ''))} chars)",
        "fs_list": lambda p: f"list {p.get('path', '')}",
        "web_search": lambda p: f"search: {p.get('query', '')[:80]}",
        "web_fetch": lambda p: f"fetch {p.get('url', '')}",
        "subagent": lambda p: f"delegated: {p.get('description') or p.get('task', '')[:80]}",
        "ssh_run": lambda p: f"ssh {p.get('host', '')}: {p.get('command', '')[:80]}",
        "terminal_write": lambda p: f"term input: {p.get('data', '')[:80]}",
    }

    if tool_name in summarizers:
        return summarizers[tool_name](payload)

    # Generic: first few keys
    keys = list(payload.keys())[:3]
    return f"{tool_name}({', '.join(keys)})"


def _summarize_tool_output(tool_name: str | None, payload: dict[str, Any]) -> str:
    """Create a one-line summary of tool output."""
    status = str(payload.get("status") or "completed")
    if status in ("failed", "error"):
        error = payload.get("error") or payload.get("message") or "unknown error"
        return f"failed: {error[:120]}"

    output = payload.get("output") or payload.get("result") or ""
    if isinstance(output, str):
        return output[:200]
    if isinstance(output, dict):
        keys = list(output.keys())[:5]
        return f"object with keys: {', '.join(keys)}"
    return str(output)[:200]


def _raw_event_row(event: DeepSpaceSessionEvent) -> dict[str, Any]:
    """Return one event as a raw row with all fields."""
    return {
        "id": str(event.id),
        "seq": int(event.seq),
        "event_type": str(event.event_type or ""),
        "tool_name": str(event.tool_name) if event.tool_name else None,
        "turn": event.turn,
        "step": event.step,
        "run_id": str(event.run_id) if event.run_id else None,
        "subagent_id": str(event.subagent_id) if event.subagent_id else None,
        "created_at": event.created_at.isoformat() if event.created_at else None,
        "payload": dict(event.payload or {}),
    }


def trace_full_lineage(
    service: SessionQueryService,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    seq: int,
) -> dict[str, Any] | None:
    """Read the complete lineage of one event with full context.

    Returns the full ancestry chain: conversation → turn → step → events,
    plus all sibling events in the same step, plus subagent children.
    """
    if (
        service._conversation(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id)
        is None
    ):
        return None

    target = service._event_at(
        tenant_id=tenant_id,
        user_id=user_id,
        conversation_id=conversation_id,
        seq=seq,
    )
    if target is None:
        return None

    # Get full conversation events
    events = service._conversation_events(
        tenant_id=tenant_id,
        user_id=user_id,
        conversation_id=conversation_id,
    )

    # Build turn/step hierarchy
    turns: list[dict[str, Any]] = []
    current_turn: dict[str, Any] | None = None
    current_step: dict[str, Any] | None = None

    for event in events:
        if event.event_type == TURN_START:
            current_turn = {
                "seq": int(event.seq),
                "turn": event.turn,
                "start_time": event.created_at.isoformat() if event.created_at else None,
                "steps": [],
            }
            turns.append(current_turn)
            current_step = None
        elif event.event_type == TURN_END and current_turn:
            current_turn["end_time"] = event.created_at.isoformat() if event.created_at else None
            current_turn = None
            current_step = None
        elif event.event_type == STEP_START:
            current_step = {
                "seq": int(event.seq),
                "step": event.step,
                "turn": event.turn,
                "start_time": event.created_at.isoformat() if event.created_at else None,
                "events": [],
            }
            if current_turn:
                current_turn["steps"].append(current_step)
        elif event.event_type == STEP_END and current_step:
            current_step["end_time"] = event.created_at.isoformat() if event.created_at else None
            current_step = None

        # Add event to current step
        if current_step:
            current_step["events"].append(_event_row(event))

    # Find target's position
    target_turn = None
    target_step = None
    for turn in turns:
        if turn["seq"] <= target.seq:
            target_turn = turn
        for step in turn.get("steps", []):
            if step["seq"] <= target.seq:
                target_step = step

    return {
        "target": _full_event(target),
        "conversation_id": str(conversation_id),
        "turns": turns,
        "target_turn": target_turn,
        "target_step": target_step,
        "lineage": {
            "turn": target.turn,
            "step": target.step,
            "ancestors": _collect_ancestors(events, target),
        },
    }


def _collect_ancestors(
    events: list[DeepSpaceSessionEvent],
    target: DeepSpaceSessionEvent,
) -> list[dict[str, Any]]:
    """Collect all ancestor events leading to the target."""
    ancestors = []
    for event in events:
        if int(event.seq) < int(target.seq):
            ancestors.append(_event_row(event))
    return ancestors


EXPORT_CSS = """
/* DeepSpace Session Export Styles */
body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; line-height: 1.6; max-width: 900px; margin: 0 auto; padding: 2rem; color: #1a1a2e; }
h1 { color: #0f172a; border-bottom: 2px solid #3b82f6; padding-bottom: 0.5rem; }
h2 { color: #1e293b; margin-top: 2rem; }
h3 { color: #334155; }
code { background: #f1f5f9; padding: 0.125rem 0.375rem; border-radius: 0.25rem; font-family: 'Monaco', 'Menlo', monospace; font-size: 0.875rem; }
pre { background: #0f172a; color: #e2e8f0; padding: 1rem; border-radius: 0.5rem; overflow-x: auto; }
pre code { background: transparent; padding: 0; }
.blockquote { border-left: 4px solid #3b82f6; padding-left: 1rem; margin: 1rem 0; color: #475569; font-style: italic; }
.turn { border: 1px solid #e2e8f0; border-radius: 0.5rem; margin: 1.5rem 0; padding: 1rem; background: #fafafa; }
.turn-header { display: flex; gap: 1rem; margin-bottom: 0.5rem; font-size: 0.875rem; color: #64748b; }
.turn-number { font-weight: 600; color: #3b82f6; }
.tool-call { background: #fef3c7; border-left: 4px solid #f59e0b; padding: 0.75rem; margin: 0.5rem 0; border-radius: 0.25rem; }
.tool-call-header { font-weight: 600; color: #92400e; margin-bottom: 0.25rem; }
.tool-result { background: #dcfce7; border-left: 4px solid #22c55e; padding: 0.75rem; margin: 0.5rem 0; border-radius: 0.25rem; }
.tool-result.error { background: #fef2f2; border-left-color: #ef4444; }
.tool-name { font-family: monospace; font-weight: 600; color: #1e293b; }
.tool-status { font-size: 0.75rem; padding: 0.125rem 0.375rem; border-radius: 0.25rem; }
.tool-status.completed { background: #dcfce7; color: #166534; }
.tool-status.failed { background: #fef2f2; color: #991b1b; }
.tool-status.called { background: #fef3c7; color: #92400e; }
.tool-duration { font-size: 0.75rem; color: #64748b; }
.observation { background: #f0f9ff; border-left: 4px solid #0ea5e9; padding: 0.75rem; margin: 0.5rem 0; border-radius: 0.25rem; }
.observation-input { color: #0369a1; }
.observation-output { color: #0c4a6e; }
.observation-error { color: #dc2626; }
.event-row { font-family: monospace; font-size: 0.8125rem; padding: 0.25rem 0; border-bottom: 1px solid #f1f5f9; }
.event-seq { color: #94a3b8; }
.event-type { color: #3b82f6; font-weight: 600; }
.event-tool { color: #8b5cf6; }
.attachment { border: 1px dashed #cbd5e1; padding: 0.75rem; border-radius: 0.25rem; margin: 0.5rem 0; }
.attachment-name { font-weight: 600; }
.attachment-meta { font-size: 0.8125rem; color: #64748b; }
.export-meta { background: #f8fafc; border: 1px solid #e2e8f0; padding: 1rem; border-radius: 0.5rem; margin-bottom: 2rem; font-size: 0.875rem; color: #475569; }
"""

EXPORT_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>{css}</style>
</head>
<body>
    <div class="export-meta">
        <strong>Conversation:</strong> {title} ({conversation_id})<br>
        <strong>Exported:</strong> {export_time}<br>
        <strong>Turns:</strong> {turn_count} | <strong>Messages:</strong> {message_count} | <strong>Events:</strong> {event_count}
    </div>
    {content}
</body>
</html>
"""

__all__ = [
    "ASSISTANT_MESSAGE",
    "Any",
    "BindParameter",
    "Callable",
    "ColumnElement",
    "Conversation",
    "DeepSpaceSessionEvent",
    "EXCERPT_CHARS",
    "EXPORT_CSS",
    "EXPORT_HTML_TEMPLATE",
    "FTS5_TABLE",
    "FTS5_TRIGGERS",
    "Literal",
    "MAX_EVENT_RESULTS",
    "MAX_SEARCH_SCAN",
    "MAX_SESSION_RESULTS",
    "MAX_TRACE_EVENTS",
    "Message",
    "PLAN_REVIEWED",
    "PLAN_SUBMITTED",
    "STEP_END",
    "STEP_START",
    "SUBAGENT_DESCRIPTOR",
    "SUBAGENT_END",
    "SUBAGENT_PRESET",
    "SUBAGENT_RESULT",
    "SUBAGENT_SPAWN",
    "SUBAGENT_START",
    "SUMMARY_CHARS",
    "Session",
    "TOOL_CALL",
    "TOOL_RESULT",
    "TURN_END",
    "TURN_START",
    "TYPE_CHECKING",
    "Text",
    "UTC",
    "_LIKE_ESCAPE",
    "_STEP_EVENTS",
    "_TURN_EVENTS",
    "_collect_ancestors",
    "_event_parts",
    "_event_row",
    "_event_time",
    "_excerpt",
    "_full_event",
    "_like_pattern",
    "_matches",
    "_payload_is_searchable",
    "_payload_text",
    "_raw_event_row",
    "_strongest",
    "_summarize_tool_input",
    "_summarize_tool_output",
    "_summary",
    "_term_condition",
    "_term_conditions",
    "_terms",
    "bindparam",
    "cast",
    "dataclass",
    "datetime",
    "extract_tool_observations",
    "fts5_search_events",
    "fts5_search_sessions",
    "func",
    "get_settings",
    "initialize_fts5",
    "json",
    "or_",
    "populate_fts5",
    "select",
    "text",
    "trace_full_lineage",
    "uuid",
]
