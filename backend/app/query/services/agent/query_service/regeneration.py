from __future__ import annotations

import logging
import re
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from app.auth.dependencies import AuthContext
from app.core.errors import ApiError
from app.providers.services.core.types import ProviderSelectionCandidate
from app.query.services.retrieval.retrieval_service import RetrievedChunk
from app.query.services.synthesis.answer_service import AnswerService, StreamEvent

logger = logging.getLogger(__name__)
UTC = getattr(datetime, "UTC", timezone.utc)  # noqa: UP017

_DOCUMENT_COUNT_QUERY_RE = re.compile(
    r"(?i)(?:\bhow many\b|\bnumber of\b|\bcount\b).*\b(?:documents?|files?|pdfs?)\b|"
    r"\b(?:documents?|files?|pdfs?)\b.*\b(?:count|total|number)\b"
)
_DOCUMENT_LIST_QUERY_RE = re.compile(
    r"(?i)\b(?:which|what|list|show)\b.*\b(?:documents?|files?|pdfs?)\b|"
    r"\bwhat documents do you have\b|"
    r"\bwhich documents do you have\b"
)
_DOCUMENT_METADATA_QUERY_RE = re.compile(
    r"(?i)\b(latest|last uploaded|recent|indexed|failed|queued|embedding model|embedder|storage|size|sizes|total storage|uploaded today|uploaded yesterday|this week|this month|named|name contains|filename)\b"
)
_DOC_STATUS_RE = re.compile(
    r"(?i)\b(indexed|failed|dead[_ -]?lettered|queued|embedding|chunking|parsing|downloading)\b"
)
_NAMED_FILTER_RE = re.compile(
    r'(?i)\b(?:named|filename|name contains)\s+"([^"]+)"|\b(?:named|filename|name contains)\s+([^\n]+)$'
)
_COLLECTION_QUERY_RE = re.compile(r"(?i)\bcollection[s]?\b")
_QUALITY_QUERY_RE = re.compile(r"(?i)\b(low quality|quality|confidence|yield|quarantined)\b")
_OCR_VISION_QUERY_RE = re.compile(r"(?i)\b(ocr|vision)\b")
_FAILURE_DIAG_QUERY_RE = re.compile(
    r"(?i)\b(why did .* fail|failed ingestion|failure reason|last error|dead letter)\b"
)
_CONTENT_FILTER_QUERY_RE = re.compile(
    r"(?i)\b(mention|mentions|contains|contain|talk about|discuss|about)\b"
)
_QUOTED_TERM_RE = re.compile(r'"([^"]+)"')
_COMPARISON_QUERY_RE = re.compile(
    r"(?i)\b(compare|comparison|differences?|versus|vs\.?|side[- ]by[- ]side)\b"
)
_DOCUMENT_CONTENT_OVERRIDE_RE = re.compile(
    r"(?i)\b(?:inside|within|from|in|across)\s+(?:the\s+|my\s+)?(?:indexed\s+)?(?:pdf|document|documents|file|files|paper|papers)\b|"
    r"\b(?:title|topic|summary|abstract|introduction|section|findings?|insights?|takeaways?)\b.*\b(?:inside|within|from|in|across)\b|"
    r"\bwhat is the title of\b.*\b(?:pdf|document|paper|content)\b|"
    r"\btext inside\b|\bcontent inside\b|"
    r"\b(?:heading|headings|subheading|subheadings|outline|section headings?)\b"
)
_DOCUMENT_CONTENT_INTENT_RE = re.compile(
    r"(?i)\b("
    r"explain|summari[sz]e|describe|tell me about|walk me through|interpret|analy[sz]e|"
    r"what does|why does|how does|compare|contrast|outline|headings?|subheadings?|"
    r"sections?|table\b|figure\b|diagram\b|chart\b|line\b|paragraph\b|quote\b|passage\b|"
    r"topic\b|abstract\b|introduction\b|conclusion\b|method(?:s)?\b|results?\b|discussion\b"
    r")\b"
)
_DOCUMENT_OPERATIONAL_METADATA_RE = re.compile(
    r"(?i)\b("
    r"how many|number of|count|which documents do you have|what documents do you have|"
    r"list all uploaded|uploaded|latest|last uploaded|recent|indexed|failed|queued|"
    r"storage|size|sizes|total storage|collection|collections|embedding model|embedder|"
    r"provider|runtime|filename|named|name contains|status"
    r")\b"
)
_DOCUMENT_OUTLINE_QUERY_RE = re.compile(
    r"(?i)\b(?:show|list|give|extract|what are)\b.*\b(?:heading|headings|subheading|subheadings|outline|sections?)\b|"
    r"\b(?:heading|headings|subheading|subheadings|outline|table of contents)\b"
)
_SECTION_HEADING_LINE_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\s+)?(?:abstract|introduction|background|preliminar(?:y|ies)|related work|method(?:s)?|approach|architecture|experiments?|results?|discussion|conclusion|references|appendix\b.*)$",
    re.IGNORECASE,
)
_TITLE_CANDIDATE_RE = re.compile(r"^[A-Z][A-Za-z0-9,:;()'\"/+& -]{12,140}$")
_COLLECTION_ANALYSIS_QUERY_RE = re.compile(
    r"(?i)\b(best collection|strongest collection|collection summary|qel connect summary|"
    r"summari[sz]e .*(?:collection|qel connect)|strongest coverage|best collection for|"
    r"best collection to|which collection .*coverage|qel connect .*coverage)\b"
)
_COLLECTION_FILTER_RE = re.compile(
    r'(?i)\b(?:in|from|inside)\s+collection\s+"([^"]+)"|'
    r"\bcollection\s+named\s+\"([^\"]+)\"|"
    r"\bcollection\s+([a-z0-9][a-z0-9 _/\-]{1,80})|"
    r'\b(?:in|from|inside)\s+qel\s+connect\s+"([^"]+)"|'
    r"\bqel\s+connect\s+named\s+\"([^\"]+)\"|"
    r"\bqel\s+connect\s+([a-z0-9][a-z0-9 _/\-]{1,80})"
)
_EMBEDDING_MODEL_FILTER_RE = re.compile(
    r'(?i)\b(?:using|use|with)\s+(?:embedding model|embedder)\s+"([^"]+)"|'
    r"\b(?:using|use|with)\s+(?:embedding model|embedder)\s+([a-z0-9._:/\-]+)|"
    r"\b(?:embedding model|embedder)\s+\"([^\"]+)\""
)
_BATCH_QUESTION_SPLIT_RE = re.compile(r"\n+")
_FALLBACK_LIST_RE = re.compile(r"(?i)\b(if not|otherwise|else|if none|if no match)\b")
_EXACT_DATASET_QUERY_RE = re.compile(
    r"(?i)\b(count|how many|sum|total|average|avg|mean|minimum|maximum|min|max|"
    r"filter|sort|order|group|rank|top\s+\d+|bottom\s+\d+|calculate|percentage|"
    r"distinct|unique values?|rows? matching|matching rows?|show|list|display|find|"
    r"select|which|who|where|highest|lowest|largest|smallest|greater than|less than|"
    r"between|breakdown|distribution)\b"
)
UTC = getattr(datetime, "UTC", timezone.utc)  # noqa: UP017


class QueryRegenerationMixin:
    """Message edit/regeneration streaming helpers for QueryService."""

    async def regenerate_message_stream(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        assistant_message_id: uuid.UUID,
        conversation_kind: str = "query",
        top_k: int,
        search_mode: str,
        document_id: uuid.UUID | None = None,
        thinking_enabled: bool = False,
    ) -> AsyncIterator[str]:
        user_message, assistant_message = self.chat.get_latest_turn_pair(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=conversation_kind,
        )
        if user_message is None or assistant_message is None:
            raise ApiError(
                code="TURN_NOT_FOUND",
                message="Latest conversation turn was not found.",
                status_code=404,
            )
        if assistant_message.id != assistant_message_id:
            raise ApiError(
                code="MESSAGE_REGENERATE_NOT_ALLOWED",
                message="Only the latest assistant message can be regenerated.",
                status_code=409,
            )
        async for chunk in self.stream_execute(
            auth=auth,
            query_text=self._message_display_content(user_message),
            top_k=top_k,
            filters={},
            document_ids=[document_id] if document_id is not None else None,
            created_at_from=None,
            created_at_to=None,
            source_types=None,
            min_extraction_coverage=None,
            max_extraction_coverage=None,
            conversation_id=conversation_id,
            conversation_kind=conversation_kind,
            search_mode=search_mode,
            thinking_enabled=thinking_enabled,
            operation="regenerate",
            existing_assistant_message_id=assistant_message.id,
            persist_user_message=False,
            history_through_message_id=user_message.id,
            response_directive=self._build_regeneration_directive(
                operation="regenerate",
                assistant_message=assistant_message,
            ),
            temperature_override=max(float(self.settings.llm_temperature), 0.2),
        ):
            yield chunk

    async def edit_and_regenerate_message_stream(
        self,
        *,
        auth: AuthContext,
        conversation_id: uuid.UUID,
        user_message_id: uuid.UUID,
        conversation_kind: str = "query",
        updated_content: str,
        top_k: int,
        search_mode: str,
        document_id: uuid.UUID | None = None,
        thinking_enabled: bool = False,
    ) -> AsyncIterator[str]:
        user_message, assistant_message = self.chat.get_latest_turn_pair(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=conversation_kind,
        )
        if user_message is None or assistant_message is None:
            raise ApiError(
                code="TURN_NOT_FOUND",
                message="Latest conversation turn was not found.",
                status_code=404,
            )
        if user_message.id != user_message_id:
            raise ApiError(
                code="MESSAGE_EDIT_NOT_ALLOWED",
                message="Only the latest user message can be edited.",
                status_code=409,
            )

        self.chat.create_message_version(
            tenant_id=auth.tenant_id,
            message_id=user_message.id,
            content=updated_content,
            metadata_json=self._message_active_metadata(user_message),
            source_type="user_edit",
            activate=True,
        )
        self._maybe_commit()
        refreshed_user = self.chat.get_message(
            tenant_id=auth.tenant_id,
            message_id=user_message.id,
            user_id=auth.user_id,
        )
        if refreshed_user is None:
            raise ApiError(
                code="MESSAGE_NOT_FOUND",
                message="Edited user message could not be reloaded.",
                status_code=404,
            )
        async for chunk in self.stream_execute(
            auth=auth,
            query_text=updated_content,
            top_k=top_k,
            filters={},
            document_ids=[document_id] if document_id is not None else None,
            created_at_from=None,
            created_at_to=None,
            source_types=None,
            min_extraction_coverage=None,
            max_extraction_coverage=None,
            conversation_id=conversation_id,
            conversation_kind=conversation_kind,
            search_mode=search_mode,
            thinking_enabled=thinking_enabled,
            operation="edit_regenerate",
            existing_assistant_message_id=assistant_message.id,
            persist_user_message=False,
            history_through_message_id=user_message.id,
            response_directive=self._build_regeneration_directive(
                operation="edit_regenerate",
                assistant_message=assistant_message,
            ),
            temperature_override=max(float(self.settings.llm_temperature), 0.2),
        ):
            yield chunk

    def _message_display_content(self, message: Any) -> str:
        active_version = getattr(message, "active_version", None)
        if active_version is not None and isinstance(active_version.content, str):
            return active_version.content
        return str(getattr(message, "content", ""))

    def _message_active_metadata(self, message: Any) -> dict[str, Any]:
        active_version = getattr(message, "active_version", None)
        if active_version is not None and isinstance(active_version.metadata_json, dict):
            return dict(active_version.metadata_json)
        return dict(getattr(message, "metadata_json", {}) or {})

    def _build_previous_messages_until(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        conversation_kind: str = "query",
        through_message_id: uuid.UUID,
    ) -> list[dict[str, str]]:
        history = self.chat.get_messages(
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            kind=conversation_kind,
            limit=100,
        )
        previous_messages: list[dict[str, str]] = []
        for message in history:
            previous_messages.append(
                {
                    "role": message.role,
                    "content": self._message_content_to_text(
                        self._message_display_content(message)
                    ),
                }
            )
            if message.id == through_message_id:
                break
        return previous_messages[-10:]

    async def _stream_answer_events(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        query_type: Any,
        retrieved_chunks: list[RetrievedChunk],
        previous_messages: list[dict[str, str]],
        citations: list[dict[str, Any]],
        provider_candidates: list[ProviderSelectionCandidate],
        response_directive: str | None = None,
        temperature_override: float | None = None,
        thinking_enabled: bool = False,
        agentic_messages: list[dict[str, Any]] | None = None,
        usage_out: dict[str, int] | None = None,
    ) -> AsyncIterator[str]:
        for citation in citations:
            yield AnswerService.encode_sse_event(
                StreamEvent(event="citation", data={"item": citation})
            )

        async for event in self.answer.stream_synthesize_events_async(
            retrieved_chunks=retrieved_chunks,
            query_text=query_text,
            tenant_id=auth.tenant_id,
            previous_messages=previous_messages,
            query_type=query_type,
            provider_candidates=provider_candidates,
            response_directive=response_directive,
            temperature_override=temperature_override,
            thinking_enabled=thinking_enabled,
            agentic_messages=agentic_messages,
        ):
            if event.event == "usage":
                if usage_out is not None and isinstance(event.data, dict):
                    for key, value in event.data.items():
                        if isinstance(value, int | float):
                            usage_out[str(key)] = int(value)
                continue
            if event.event == "thinking":
                # Query exposes concise planner/synthesis activity, never raw
                # provider reasoning content.
                continue
            yield AnswerService.encode_sse_event(event)

    def _build_regeneration_directive(
        self,
        *,
        operation: str,
        assistant_message: Any,
    ) -> str | None:
        if operation not in {"regenerate", "edit_regenerate"}:
            return None
        previous_answer = self._message_content_to_text(
            self._message_display_content(assistant_message)
        ).strip()
        directive = (
            "This is a regenerated answer for the same conversation turn. "
            "Stay grounded in the retrieved evidence, but produce a meaningfully different response shape, wording, and emphasis. "
            "Do not repeat the previous answer verbatim."
        )
        if previous_answer:
            snippet = previous_answer[:1500]
            directive += f"\nAvoid repeating this earlier answer verbatim:\n{snippet}"
        return directive
