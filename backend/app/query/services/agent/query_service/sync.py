from __future__ import annotations

import logging
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, cast

from app.auth.dependencies import AuthContext
from app.core.errors import ApiError
from app.core.ids import generate_uuid7_with_fallback
from app.query.models.query_citation import QueryCitation
from app.query.schemas.structured_response import (
    ReasoningTraceModel,
    StructuredAnswerResponse,
)
from app.query.services.retrieval.query_classifier import QueryClassifier
from app.query.services.synthesis.trace_service import TraceCollector
from app.system.services.metrics_service import (
    QUERY_CACHE_EVENTS_TOTAL,
    QUERY_PIPELINE_DURATION_SECONDS,
)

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


from .types import QueryExecutionResult  # noqa: E402


class QuerySyncMixin:
    """Synchronous query execution path."""

    def execute(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        top_k: int,
        filters: dict[str, Any],
        document_ids: list[uuid.UUID] | None,
        created_at_from: datetime | None,
        created_at_to: datetime | None,
        source_types: list[str] | None,
        min_extraction_coverage: float | None,
        max_extraction_coverage: float | None,
        collection_id: uuid.UUID | None = None,
        conversation_id: uuid.UUID | None = None,
        conversation_kind: str = "query",
        search_mode: str = "hybrid",
        retrieval_depth: str = "adaptive",
        thinking_enabled: bool = False,
        attached_document_ids: list[uuid.UUID] | None = None,
        web_search_enabled: bool = False,
    ) -> QueryExecutionResult:
        del web_search_enabled
        self._enforce_quota(auth)
        self._validate_top_k(top_k)

        document_ids = self._resolve_collection_scope(
            auth=auth,
            collection_id=collection_id,
            document_ids=document_ids,
        )
        document_ids = self._include_attached_documents(
            auth=auth,
            document_ids=document_ids,
            attached_document_ids=attached_document_ids,
        )

        normalized_query = self.normalize_query(query_text)
        normalized_filters = self.normalize_filters(filters)
        embedding_selection = self.provider_selection.resolve_embeddings(
            tenant_id=auth.tenant_id,
            workspace_id=None,
            actor_user_id=auth.user_id,
        )
        embedding_candidate = (
            embedding_selection.candidates[0] if embedding_selection.candidates else None
        )

        conversation = self._resolve_or_create_conversation(
            auth=auth,
            query_text=query_text,
            conversation_id=conversation_id,
            conversation_kind=conversation_kind,
        )
        resolved_conversation_id = conversation.id

        previous_messages = self._build_previous_messages(
            tenant_id=auth.tenant_id,
            conversation_id=resolved_conversation_id,
            conversation_kind=conversation_kind,
        )
        self.chat.add_message(
            tenant_id=auth.tenant_id,
            conversation_id=resolved_conversation_id,
            kind=conversation_kind,
            role="user",
            content=query_text,
        )

        outline_grounding = self._maybe_build_document_outline_grounding(
            auth=auth,
            query_text=query_text,
            document_ids=document_ids,
            created_at_from=created_at_from,
            created_at_to=created_at_to,
        )
        if outline_grounding is not None:
            provider_candidates = self.provider_selection.resolve_chat(
                tenant_id=auth.tenant_id,
                workspace_id=None,
                actor_user_id=auth.user_id,
            ).candidates
            if not provider_candidates:
                raise ApiError(
                    code="LLM_UNAVAILABLE",
                    message="A chat model is required for document outline answers.",
                    status_code=503,
                )
            outline_chunks = self._build_outline_grounding_chunks(
                query_text=query_text,
                grounding_text=outline_grounding,
            )
            answer_result = self.answer.synthesize(
                retrieved_chunks=outline_chunks,
                query_text=self._build_outline_llm_query(query_text),
                tenant_id=auth.tenant_id,
                previous_messages=previous_messages,
                query_type=QueryClassifier.classify(query_text),
                provider_candidates=provider_candidates,
            )
            return self._persist_inventory_query_result(
                auth=auth,
                query_text=query_text,
                normalized_query=normalized_query,
                normalized_filters=normalized_filters,
                top_k=top_k,
                answer=answer_result.answer,
                conversation_id=resolved_conversation_id,
                conversation_kind=conversation_kind,
                search_mode=search_mode,
                confidence=answer_result.confidence,
                followup_items=self._generate_followups(
                    query_text=query_text,
                    answer_text=self._answer_to_followup_text(answer_result.answer),
                    tenant_id=auth.tenant_id,
                    previous_messages=previous_messages,
                    provider_candidates=provider_candidates,
                ),
                provider_metadata=self._provider_metadata(answer_result)
                or {
                    "type": "llm_grounded",
                    "model": "document_outline",
                },
            )

        inventory_answer = self._maybe_build_document_inventory_answer(
            auth=auth,
            query_text=query_text,
            document_ids=document_ids,
            created_at_from=created_at_from,
            created_at_to=created_at_to,
        )
        if inventory_answer is not None:
            provider_candidates = self.provider_selection.resolve_chat(
                tenant_id=auth.tenant_id,
                workspace_id=None,
                actor_user_id=auth.user_id,
            ).candidates
            if not provider_candidates:
                return self._persist_inventory_query_result(
                    auth=auth,
                    query_text=query_text,
                    normalized_query=normalized_query,
                    normalized_filters=normalized_filters,
                    top_k=top_k,
                    answer=inventory_answer,
                    conversation_id=resolved_conversation_id,
                    conversation_kind=conversation_kind,
                    search_mode=search_mode,
                    confidence=1.0,
                    followup_items=self._generate_followups(
                        query_text=query_text,
                        answer_text=self._answer_to_followup_text(inventory_answer),
                        tenant_id=auth.tenant_id,
                        previous_messages=previous_messages,
                        provider_candidates=[],
                    ),
                    provider_metadata={
                        "type": "system",
                        "model": "document_inventory_fallback",
                    },
                )
            inventory_chunks = self._build_inventory_grounding_chunks(
                query_text=query_text,
                grounding_text=inventory_answer,
            )
            answer_result = self.answer.synthesize(
                retrieved_chunks=inventory_chunks,
                query_text=self._build_inventory_llm_query(query_text),
                tenant_id=auth.tenant_id,
                previous_messages=previous_messages,
                query_type=QueryClassifier.classify(query_text),
                provider_candidates=provider_candidates,
            )
            return self._persist_inventory_query_result(
                auth=auth,
                query_text=query_text,
                normalized_query=normalized_query,
                normalized_filters=normalized_filters,
                top_k=top_k,
                answer=answer_result.answer,
                conversation_id=resolved_conversation_id,
                conversation_kind=conversation_kind,
                search_mode=search_mode,
                confidence=answer_result.confidence,
                followup_items=self._generate_followups(
                    query_text=query_text,
                    answer_text=self._answer_to_followup_text(answer_result.answer),
                    tenant_id=auth.tenant_id,
                    previous_messages=previous_messages,
                    provider_candidates=provider_candidates,
                ),
                provider_metadata=self._provider_metadata(answer_result)
                or {
                    "type": "llm_grounded",
                    "model": "document_inventory",
                },
            )

        provider_candidates = self.provider_selection.resolve_chat(
            tenant_id=auth.tenant_id,
            workspace_id=None,
            actor_user_id=auth.user_id,
        ).candidates
        dataset_chunks = self._build_dataset_operation_chunks(
            auth=auth,
            query_text=query_text,
            attached_document_ids=attached_document_ids,
            provider_candidates=provider_candidates,
        )

        # A cached answer is safe only for a standalone turn whose document
        # access scope and indexed document versions are part of the key.
        # Follow-up turns must always see their conversation context.
        cache_key: str | None = None
        if not previous_messages and not dataset_chunks:
            accessible_document_ids = self.documents.get_accessible_document_ids_global(
                user_id=auth.user_id,
            )
            access_scope_version = self._build_access_scope_version(
                accessible_document_ids=accessible_document_ids,
            )
            selected_chat_provider = provider_candidates[0] if provider_candidates else None
            cache_key = self.build_cache_key(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                access_scope_version=access_scope_version,
                normalized_query=normalized_query,
                normalized_filters=normalized_filters,
                top_k=top_k,
                embedding_provider=(
                    embedding_candidate.provider_type
                    if embedding_candidate is not None
                    else self.settings.embedding_provider
                ),
                embedding_model=(
                    embedding_candidate.model_name
                    if embedding_candidate is not None
                    else self.settings.embedding_model
                ),
                chat_provider=(
                    selected_chat_provider.provider_type
                    if selected_chat_provider is not None
                    else self.settings.llm_provider
                ),
                chat_model=(
                    selected_chat_provider.model_name
                    if selected_chat_provider is not None
                    else self.settings.llm_model
                ),
                search_mode=search_mode,
            )

        cached_payload = self.cache.get(cache_key) if cache_key is not None else None
        cached = cached_payload is not None
        QUERY_CACHE_EVENTS_TOTAL.labels(event="hit" if cached else "miss").inc()

        answer_result = None  # type: ignore[assignment]
        trace = None

        if cached_payload is not None:
            answer = cast(
                str | StructuredAnswerResponse,
                cached_payload.get("answer", self.settings.query_no_result_answer_text),
            )
            confidence = float(cached_payload.get("confidence", 0.0))
            citations = cast(list[dict[str, Any]], list(cached_payload.get("citations", [])))
            retrieval_duration_ms = None
            answer_duration_ms = None
            retrieved_chunks = []
        else:
            retrieval_phase_start = time.perf_counter()
            retrieval_result = self._retrieve_with_trace(
                auth=auth,
                normalized_query=normalized_query,
                top_k=self._depth_top_k(top_k, retrieval_depth),
                document_ids=document_ids,
                created_at_from=created_at_from,
                created_at_to=created_at_to,
                source_types=source_types,
                min_extraction_coverage=min_extraction_coverage,
                max_extraction_coverage=max_extraction_coverage,
                search_mode=search_mode,
            )
            retrieved_chunks = retrieval_result["retrieved_chunks"]
            if dataset_chunks:
                retrieved_chunks = [*dataset_chunks, *retrieved_chunks]
            trace = cast(TraceCollector, retrieval_result["trace"])
            retrieval_duration_ms = (time.perf_counter() - retrieval_phase_start) * 1000

            answer_start = time.perf_counter()
            answer_result = self.answer.synthesize(
                retrieved_chunks=retrieved_chunks,
                query_text=query_text,
                tenant_id=auth.tenant_id,
                previous_messages=previous_messages,
                query_type=QueryClassifier.classify(query_text),
                provider_candidates=provider_candidates,
            )
            QUERY_PIPELINE_DURATION_SECONDS.labels(segment="answer").observe(
                time.perf_counter() - answer_start
            )
            answer_duration_ms = (time.perf_counter() - answer_start) * 1000

            answer = answer_result.answer
            confidence = answer_result.confidence
            citations = [
                {
                    "document_id": citation.document_id,
                    "chunk_id": citation.chunk_id,
                    "filename": citation.filename,
                    "snippet": citation.snippet,
                    "similarity_score": citation.similarity_score,
                    "source_type": citation.source_type,
                    "section_header": citation.section_header,
                    "page_number": citation.page_number,
                    "source_row_numbers": list(citation.source_row_numbers or []),
                    "matched_row_count": citation.matched_row_count,
                }
                for citation in answer_result.citations
            ]

            if cache_key is not None:
                self.cache.set(
                    key=cache_key,
                    value={
                        "answer": self._serialize_answer_for_cache(answer),
                        "confidence": confidence,
                        "citations": citations,
                    },
                    ttl_seconds=self.settings.query_cache_ttl_seconds,
                )

        trace_id = self._resolve_trace_id()
        persist_start = time.perf_counter()

        query_row = self.queries.create_query(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            query_text=query_text,
            normalized_query=normalized_query,
            filters=normalized_filters,
            top_k=top_k,
            cache_hit=cached,
            answer=self._answer_to_storage_text(answer),
            confidence=confidence,
            trace_id=trace_id,
        )

        citation_rows: list[QueryCitation] = []
        for index, citation in enumerate(citations, start=1):
            if citation.get("source_type") == "dataset":
                # Dataset references point to real documents and source rows but
                # have no document_chunks row to satisfy QueryCitation's FK.
                continue
            citation_rows.append(
                QueryCitation(
                    id=generate_uuid7_with_fallback(),
                    tenant_id=auth.tenant_id,
                    query_id=query_row.id,
                    document_id=uuid.UUID(str(citation["document_id"])),
                    chunk_id=uuid.UUID(str(citation["chunk_id"])),
                    snippet=str(citation["snippet"]),
                    similarity_score=float(citation["similarity_score"]),
                    rank=index,
                )
            )
        if citation_rows:
            self.queries.create_citations(tenant_id=auth.tenant_id, citations=citation_rows)

        usage = answer_result.usage if answer_result is not None else None
        if not cached and usage:
            self.billing.record_usage(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                query_id=query_row.id,
                operation="query_execution",
                input_tokens=usage.get("prompt_tokens", 0),
                output_tokens=usage.get("completion_tokens", 0),
                model_name=(
                    answer_result.model_name
                    if answer_result is not None and answer_result.model_name is not None
                    else self.settings.llm_model
                ),
            )

        reasoning_trace_data: dict[str, Any] | None = None
        if not cached and trace is not None:
            reasoning_trace_data = trace.to_dict()
            reasoning_trace_data["trace_id"] = trace_id

        followup_items = self._generate_followups(
            query_text=query_text,
            answer_text=self._answer_to_followup_text(answer),
            tenant_id=auth.tenant_id,
            previous_messages=previous_messages,
            provider_candidates=provider_candidates,
        )
        persisted_blocks = (
            self._build_persisted_block_payloads(answer)
            if isinstance(answer, StructuredAnswerResponse)
            else []
        )
        status_history = self._build_query_status_history(
            previous_message_count=len(previous_messages),
            cached=cached,
            search_mode=search_mode,
            top_k=top_k,
            retrieved_chunks=retrieved_chunks,
            citations=citations,
            trace=trace,
            answer_text=self._answer_to_storage_text(answer),
            followup_items=followup_items,
            persisted_blocks=persisted_blocks,
            retrieval_duration_ms=retrieval_duration_ms,
            answer_duration_ms=answer_duration_ms,
        )

        self.chat.add_message(
            tenant_id=auth.tenant_id,
            conversation_id=resolved_conversation_id,
            kind=conversation_kind,
            role="assistant",
            content=self._answer_to_storage_text(answer),
            metadata_json={
                "trace_id": trace_id,
                "confidence": confidence,
                "citations": citations,
                "search_mode": search_mode,
                "provider": self._provider_metadata(answer_result),
                "reasoning_trace": reasoning_trace_data,
                "structured_answer": (
                    answer.model_dump(mode="json")
                    if isinstance(answer, StructuredAnswerResponse)
                    else None
                ),
                "blocks": persisted_blocks,
                "status_history": status_history,
                "files": [],
                "output": self._build_output_summary_from_blocks(persisted_blocks),
                "follow_up_suggestions": followup_items,
            },
        )

        self._maybe_commit()
        QUERY_PIPELINE_DURATION_SECONDS.labels(segment="persist").observe(
            time.perf_counter() - persist_start
        )

        reasoning_trace_model: ReasoningTraceModel | None = None
        if reasoning_trace_data is not None:
            reasoning_trace_model = ReasoningTraceModel(**reasoning_trace_data)

        return QueryExecutionResult(
            answer=answer,
            confidence=confidence,
            citations=citations,
            trace_id=trace_id,
            cached=cached,
            conversation_id=resolved_conversation_id,
            reasoning_trace=reasoning_trace_model,
        )
