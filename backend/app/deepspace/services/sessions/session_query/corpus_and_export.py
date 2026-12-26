from __future__ import annotations

from typing import Literal

from .query_service import SessionQueryService
from .shared import (
    _LIKE_ESCAPE,
    EXPORT_CSS,
    EXPORT_HTML_TEMPLATE,
    UTC,
    Any,
    Conversation,
    DeepSpaceSessionEvent,
    Session,
    _excerpt,
    _like_pattern,
    _raw_event_row,
    _summary,
    _terms,
    datetime,
    func,
    uuid,
)  # noqa: F401


class ColdReadService:
    """Direct, low-level access to the raw event store.

    Unlike the high-level query service, this exposes the raw event
    rows with minimal transformation, for debugging and audit.
    """

    def __init__(self, db: Session):
        self.db = db

    def read_raw_events(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID | None = None,
        event_types: list[str] | None = None,
        seq_range: tuple[int, int] | None = None,
        time_range: tuple[datetime, datetime] | None = None,
        limit: int = 1000,
        offset: int = 0,
        order: Literal["asc", "desc"] = "asc",
    ) -> list[dict[str, Any]]:
        """Read raw event rows with minimal transformation.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: Optional conversation to filter.
            event_types: Event types to include.
            seq_range: Inclusive (start, end) sequence range.
            time_range: Inclusive (start, end) time range.
            limit: Maximum rows.
            offset: Pagination offset.
            order: Sequence order.

        Returns:
            Raw event rows with all fields.
        """
        from sqlalchemy import select

        conditions = [
            DeepSpaceSessionEvent.tenant_id == tenant_id,
            DeepSpaceSessionEvent.user_id == user_id,
        ]

        if conversation_id:
            conditions.append(DeepSpaceSessionEvent.conversation_id == conversation_id)

        if event_types:
            conditions.append(DeepSpaceSessionEvent.event_type.in_(event_types))

        if seq_range:
            conditions.append(DeepSpaceSessionEvent.seq.between(seq_range[0], seq_range[1]))

        if time_range:
            conditions.append(
                DeepSpaceSessionEvent.created_at.between(time_range[0], time_range[1])
            )

        order_by = (
            DeepSpaceSessionEvent.seq.asc() if order == "asc" else DeepSpaceSessionEvent.seq.desc()
        )

        rows = (
            self.db.execute(
                select(DeepSpaceSessionEvent)
                .where(*conditions)
                .order_by(order_by)
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )

        return [_raw_event_row(event) for event in rows]

    def count_events(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID | None = None,
        event_types: list[str] | None = None,
        seq_range: tuple[int, int] | None = None,
        time_range: tuple[datetime, datetime] | None = None,
    ) -> int:
        """Count events matching criteria."""
        from sqlalchemy import select

        conditions = [
            DeepSpaceSessionEvent.tenant_id == tenant_id,
            DeepSpaceSessionEvent.user_id == user_id,
        ]

        if conversation_id:
            conditions.append(DeepSpaceSessionEvent.conversation_id == conversation_id)
        if event_types:
            conditions.append(DeepSpaceSessionEvent.event_type.in_(event_types))
        if seq_range:
            conditions.append(DeepSpaceSessionEvent.seq.between(seq_range[0], seq_range[1]))

        return (
            self.db.execute(
                select(func.count(DeepSpaceSessionEvent.id)).where(*conditions)
            ).scalar()
            or 0
        )

    def get_event_stats(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        """Get aggregate statistics about the event store."""
        from sqlalchemy import select

        conditions = [
            DeepSpaceSessionEvent.tenant_id == tenant_id,
            DeepSpaceSessionEvent.user_id == user_id,
        ]
        if conversation_id:
            conditions.append(DeepSpaceSessionEvent.conversation_id == conversation_id)

        total = (
            self.db.execute(
                select(func.count(DeepSpaceSessionEvent.id)).where(*conditions)
            ).scalar()
            or 0
        )

        by_type: dict[str | None, int] = {}
        for event_type, count in self.db.execute(
            select(DeepSpaceSessionEvent.event_type, func.count(DeepSpaceSessionEvent.id))
            .where(*conditions)
            .group_by(DeepSpaceSessionEvent.event_type)
        ).all():
            by_type[event_type] = int(count)

        by_tool: dict[str | None, int] = {}
        for tool_name, count in self.db.execute(
            select(DeepSpaceSessionEvent.tool_name, func.count(DeepSpaceSessionEvent.id))
            .where(*conditions)
            .where(DeepSpaceSessionEvent.tool_name.isnot(None))
            .group_by(DeepSpaceSessionEvent.tool_name)
            .order_by(func.count(DeepSpaceSessionEvent.id).desc())
            .limit(20)
        ).all():
            by_tool[tool_name] = int(count)

        return {
            "total_events": total,
            "by_type": by_type,
            "top_tools": by_tool,
        }


class CorpusSearchService:
    """Unified search across events, messages, and attachments."""

    def __init__(self, db: Session):
        self.db = db
        self.event_service = SessionQueryService(db)

    def search(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        query: str,
        sources: list[str] | None = None,
        conversation_id: uuid.UUID | None = None,
        limit: int = 20,
    ) -> dict[str, list[dict[str, Any]]]:
        """Search across all available sources.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            query: The search text.
            sources: Sources to search ("events", "messages", "attachments").
            conversation_id: Optional conversation to limit search.
            limit: Max results per source.

        Returns:
            Dict with results per source.
        """
        available_sources = sources or ["events", "messages", "attachments"]
        results = {}

        if "events" in available_sources:
            if conversation_id:
                events = self.event_service.search_events(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    query=query,
                    limit=limit,
                )
            else:
                events = self.event_service.search_sessions(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    query=query,
                    limit=limit,
                )
            results["events"] = events or []

        if "messages" in available_sources:
            results["messages"] = self._search_messages(
                tenant_id, user_id, query, conversation_id, limit
            )

        if "attachments" in available_sources:
            results["attachments"] = self._search_attachments(
                tenant_id, user_id, query, conversation_id, limit
            )

        return results

    def _search_messages(
        self,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        query: str,
        conversation_id: uuid.UUID | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        from sqlalchemy import Text, cast, or_, select

        from app.deepspace.models.conversations.message import Message

        terms = _terms(query)
        if not terms:
            return []

        conditions = [
            Conversation.tenant_id == tenant_id,
            Conversation.user_id == user_id,
        ]
        if conversation_id:
            conditions.append(Message.conversation_id == conversation_id)

        # Build LIKE conditions for message content
        from sqlalchemy import bindparam

        patterns = [_like_pattern(term) for term in terms]
        conditions.append(
            or_(
                *[
                    cast(Message.content, Text).ilike(
                        bindparam(f"msg_term_{i}"), escape=_LIKE_ESCAPE
                    )
                    for i in range(len(patterns))
                ]
            )
        )

        params = {f"msg_term_{i}": _like_pattern(term) for i, term in enumerate(terms)}

        rows = (
            self.db.execute(
                select(Message)
                .join(Conversation, Message.conversation_id == Conversation.id)
                .where(*conditions)
                .order_by(Message.created_at.desc())
                .limit(limit)
                .params(**params)
            )
            .scalars()
            .all()
        )

        return [
            {
                "id": str(msg.id),
                "conversation_id": str(msg.conversation_id),
                "role": msg.role,
                "content_excerpt": _excerpt(msg.content or "", terms),
                "created_at": msg.created_at.isoformat() if msg.created_at else None,
            }
            for msg in rows
        ]

    def _search_attachments(
        self,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        query: str,
        conversation_id: uuid.UUID | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        # Attachment search would require attachment model
        # Placeholder for future implementation
        return []


class SessionExportService:
    """Export conversations to rich HTML/Markdown with styling."""

    def __init__(self, db: Session):
        self.db = db
        self.query_service = SessionQueryService(db)

    async def export_conversation(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        format: Literal["html", "markdown"] = "html",
        include_events: bool = True,
        include_observations: bool = True,
    ) -> tuple[str, str]:
        """Export a conversation to HTML or Markdown.

        Returns:
            Tuple of (content, filename)
        """
        # Get conversation metadata
        conversation = self.query_service._conversation(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        if conversation is None:
            raise ValueError("Conversation not found")

        # Get trace with turns
        trace = await self.query_service.get_trace(
            conversation_id=conversation_id,
            auth=type("Auth", (), {"tenant_id": tenant_id, "user_id": user_id})(),
            limit=1000,
        )
        if trace is None:
            raise ValueError("Could not read conversation trace")

        # Get events if requested
        events = []
        observations = []
        if include_events:
            events = self.query_service._conversation_events(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
            )

        if include_observations and events:
            from app.deepspace.services.sessions.session_query import extract_tool_observations

            observations = extract_tool_observations(events)

        if format == "html":
            content = self._render_html(trace, events, observations, conversation)
            filename = (
                f"deepspace-{conversation.id}-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.html"
            )
            return content, filename
        else:
            content = self._render_markdown(trace, events, observations, conversation)
            filename = (
                f"deepspace-{conversation.id}-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.md"
            )
            return content, filename

    def _render_html(
        self,
        trace: dict[str, Any],
        events: list[DeepSpaceSessionEvent],
        observations: list[Any],
        conversation: Conversation,
    ) -> str:
        parts = []

        # Turns
        for turn in trace.get("turns", []):
            parts.append('<div class="turn">')
            parts.append('<div class="turn-header">')
            parts.append(f'<span class="turn-number">Turn {turn["turn"]}</span>')
            parts.append(
                f'<span class="tool-duration">{len(turn.get("tool_calls", []))} tool calls</span>'
            )
            parts.append("</div>")

            if turn.get("user_message"):
                parts.append(
                    f'<div class="blockquote"><strong>User:</strong> {self._escape(turn["user_message"])}</div>'
                )

            if turn.get("assistant_message"):
                parts.append(
                    f'<div class="blockquote"><strong>Assistant:</strong> {self._escape(turn["assistant_message"])}</div>'
                )

            for tc in turn.get("tool_calls", []):
                status = tc.get("status", "called")
                parts.append('<div class="tool-call">')
                parts.append('<div class="tool-call-header">')
                parts.append(f'<span class="tool-name">{self._escape(tc.get("tool", ""))}</span>')
                parts.append(f'<span class="tool-status {status}">{status}</span>')
                parts.append("</div>")
                parts.append("</div>")

            parts.append("</div>")

        # Observations
        if observations:
            parts.append("<h2>Tool Observations</h2>")
            for obs in observations:
                parts.append('<div class="observation">')
                parts.append(
                    f'<div class="observation-input"><strong>{self._escape(obs.tool_name)}</strong> (turn {obs.turn}, step {obs.step})</div>'
                )
                parts.append(
                    f'<div class="observation-input">Input: {self._escape(obs.input_summary)}</div>'
                )
                if obs.output_summary:
                    parts.append(
                        f'<div class="observation-output">Output: {self._escape(obs.output_summary)}</div>'
                    )
                if obs.error:
                    parts.append(
                        f'<div class="observation-error">Error: {self._escape(obs.error)}</div>'
                    )
                if obs.duration_ms:
                    parts.append(f'<div class="tool-duration">Duration: {obs.duration_ms}ms</div>')
                parts.append("</div>")

        # Events timeline
        parts.append("<h2>Event Timeline</h2>")
        for event in events:
            parts.append('<div class="event-row">')
            parts.append(f'<span class="event-seq">#{event.seq}</span>')
            parts.append(f'<span class="event-type">{event.event_type}</span>')
            if event.tool_name:
                parts.append(f'<span class="event-tool">{event.tool_name}</span>')
            parts.append(f"<span>{_summary(event)}</span>")
            parts.append("</div>")

        content = "\n".join(parts)

        return EXPORT_HTML_TEMPLATE.format(
            title=f"DeepSpace Conversation: {conversation.title or 'Untitled'}",
            conversation_id=str(conversation.id),
            export_time=datetime.now(UTC).isoformat(),
            turn_count=len(trace.get("turns", [])),
            message_count=trace.get("message_count", 0),
            event_count=len(events),
            css=EXPORT_CSS,
            content=content,
        )

    def _render_markdown(
        self,
        trace: dict[str, Any],
        events: list[DeepSpaceSessionEvent],
        observations: list[Any],
        conversation: Conversation,
    ) -> str:
        lines = [
            f"# {conversation.title or 'Untitled Conversation'}",
            f"**ID:** {conversation.id}  ",
            f"**Exported:** {datetime.now(UTC).isoformat()}  ",
            f"**Turns:** {len(trace.get('turns', []))}  ",
            f"**Events:** {len(events)}  ",
            "",
        ]

        for turn in trace.get("turns", []):
            lines.append(f"## Turn {turn['turn']}")
            if turn.get("user_message"):
                lines.append(f"> **User:** {turn['user_message']}")
                lines.append("")
            if turn.get("assistant_message"):
                lines.append(f"> **Assistant:** {turn['assistant_message']}")
                lines.append("")

            for tc in turn.get("tool_calls", []):
                status = tc.get("status", "called")
                lines.append(f"**Tool:** `{tc.get('tool', '')}` — *{status}*")
                lines.append("")

        if observations:
            lines.append("## Tool Observations")
            lines.append("")
            for obs in observations:
                lines.append(f"### {obs.tool_name} (turn {obs.turn}, step {obs.step})")
                lines.append(f"**Input:** {obs.input_summary}")
                if obs.output_summary:
                    lines.append(f"**Output:** {obs.output_summary}")
                if obs.error:
                    lines.append(f"**Error:** {obs.error}")
                if obs.duration_ms:
                    lines.append(f"**Duration:** {obs.duration_ms}ms")
                lines.append("")

        lines.append("## Event Timeline")
        for event in events:
            lines.append(
                f"- `#{event.seq}` **{event.event_type}** {event.tool_name or ''} — {_summary(event)}"
            )

        return "\n".join(lines)

    @staticmethod
    def _escape(text: str) -> str:
        return (
            text.replace("&", "&")
            .replace("<", "<")
            .replace(">", ">")
            .replace("\u0022", "\u0022")
            .replace("\u0027", "\u0027")
        )
