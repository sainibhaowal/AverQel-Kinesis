from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.auth.dependencies import AuthContext
from app.core.ids import generate_uuid7_with_fallback
from app.query.services.retrieval.retrieval_service import RetrievedChunk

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


from .types import DocumentWorkspaceRecord  # noqa: E402


class QueryInventoryMixin:
    """Document inventory, outline grounding, and metadata filter builders."""

    def _maybe_build_document_inventory_answer(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        document_ids: list[uuid.UUID] | None,
        created_at_from: datetime | None,
        created_at_to: datetime | None,
    ) -> str | None:
        normalized = query_text.strip().lower()
        if not self._should_route_to_document_inventory(
            query_text=normalized,
            document_ids=document_ids,
        ):
            return None

        batch_answer = self._maybe_build_batched_inventory_answer(
            auth=auth,
            query_text=query_text,
            document_ids=document_ids,
            created_at_from=created_at_from,
            created_at_to=created_at_to,
        )
        if batch_answer is not None:
            return batch_answer

        accessible_ids = self.documents.get_accessible_document_ids_global(
            user_id=auth.user_id,
            include_quarantined=True,
        )
        if document_ids is not None:
            scoped_ids = [doc_id for doc_id in document_ids if doc_id in accessible_ids]
        else:
            scoped_ids = list(accessible_ids)

        documents = self.documents.list_by_ids_global(document_ids=scoped_ids)
        if created_at_from is not None:
            documents = [doc for doc in documents if doc.created_at >= created_at_from]
        if created_at_to is not None:
            documents = [doc for doc in documents if doc.created_at <= created_at_to]

        workspace_records = self._build_workspace_records(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            documents=documents,
        )
        workspace_records = self._apply_metadata_question_filters(
            records=workspace_records,
            query_text=normalized,
        )

        if not workspace_records:
            return self._format_empty_inventory_result(
                query_text=normalized,
                all_records=self._build_workspace_records(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    documents=documents,
                ),
            )

        content_filtered_answer = self._maybe_answer_metadata_content_query(
            auth=auth,
            query_text=normalized,
            records=workspace_records,
        )
        if content_filtered_answer is not None:
            return content_filtered_answer

        if _COMPARISON_QUERY_RE.search(normalized):
            comparison_answer = self._maybe_build_document_comparison_answer(
                query_text=normalized,
                records=workspace_records,
                tenant_id=auth.tenant_id,
            )
            if comparison_answer is not None:
                return comparison_answer

        if _COLLECTION_ANALYSIS_QUERY_RE.search(normalized):
            collection_analysis_answer = self._maybe_build_collection_analysis_answer(
                query_text=normalized,
                records=workspace_records,
            )
            if collection_analysis_answer is not None:
                return collection_analysis_answer

        embedding_model_filter = self._extract_embedding_model_filter(normalized)
        if embedding_model_filter and (
            normalized.startswith("which ")
            or normalized.startswith("show ")
            or normalized.startswith("list ")
        ):
            if "indexed" in normalized or "failed" in normalized or "queued" in normalized:
                return self._format_status_answer(records=workspace_records)
            return self._format_inventory_list_answer(records=workspace_records)

        if "embedding model" in normalized or "embedder" in normalized:
            return self._format_embedding_model_answer(records=workspace_records)

        if "total storage" in normalized or "storage used" in normalized:
            total_size = sum(record.document.size_bytes for record in workspace_records)
            return self._format_storage_answer(records=workspace_records, total_size=total_size)

        if "size" in normalized or "sizes" in normalized:
            return self._format_storage_answer(
                records=workspace_records,
                total_size=sum(record.document.size_bytes for record in workspace_records),
                include_per_document=True,
            )

        if "latest" in normalized or "last uploaded" in normalized or "most recent" in normalized:
            latest = max(workspace_records, key=lambda item: item.document.created_at).document
            return (
                f"The latest uploaded document is {latest.filename}.\n"
                f"Status: {latest.status}\n"
                f"Uploaded: {latest.created_at.astimezone(UTC).strftime('%Y-%m-%d %H:%M UTC')}\n"
                f"Size: {self._format_bytes(latest.size_bytes)}"
            )

        if _FAILURE_DIAG_QUERY_RE.search(normalized):
            return self._format_failure_diagnosis_answer(records=workspace_records)

        if _OCR_VISION_QUERY_RE.search(normalized):
            return self._format_ocr_vision_answer(records=workspace_records, query_text=normalized)

        if _QUALITY_QUERY_RE.search(normalized):
            return self._format_quality_answer(records=workspace_records)

        if _COLLECTION_QUERY_RE.search(normalized):
            return self._format_collection_answer(records=workspace_records, query_text=normalized)

        if "indexed" in normalized or "failed" in normalized or "queued" in normalized:
            return self._format_status_answer(records=workspace_records)

        indexed_count = sum(
            1 for record in workspace_records if record.document.status == "indexed"
        )
        return self._format_inventory_list_answer(
            records=workspace_records,
            indexed_count=indexed_count,
        )

    def _maybe_build_document_outline_grounding(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        document_ids: list[uuid.UUID] | None,
        created_at_from: datetime | None,
        created_at_to: datetime | None,
    ) -> str | None:
        normalized = query_text.strip().lower()
        if not self._is_document_outline_query(normalized):
            return None

        accessible_ids = self.documents.get_accessible_document_ids_global(
            user_id=auth.user_id,
            include_quarantined=True,
        )
        if document_ids is not None:
            scoped_ids = [doc_id for doc_id in document_ids if doc_id in accessible_ids]
        else:
            scoped_ids = list(accessible_ids)

        documents = self.documents.list_by_ids_global(document_ids=scoped_ids)
        if created_at_from is not None:
            documents = [doc for doc in documents if doc.created_at >= created_at_from]
        if created_at_to is not None:
            documents = [doc for doc in documents if doc.created_at <= created_at_to]
        if not documents:
            return None

        lines = [
            "Document content outline snapshot. Treat this as extracted structure from the uploaded files.",
            "- Answer naturally from this outline snapshot only.",
            "- If the user asks for headings or subheadings, return the extracted titles and section hierarchy.",
            "",
        ]
        found_any = False
        for document in sorted(documents, key=lambda item: item.created_at, reverse=True):
            chunks = self.chunks.get_by_document_id(
                tenant_id=auth.tenant_id,
                document_id=document.id,
                limit=80,
                offset=0,
            )
            title, headings = self._extract_document_outline_from_chunks(
                [chunk.content for chunk in chunks]
            )
            if title is None and not headings:
                continue
            found_any = True
            lines.append(f"Document: {document.filename}")
            if title:
                lines.append(f"Title: {title}")
            if headings:
                lines.append("Headings:")
                for heading in headings[:20]:
                    lines.append(f"- {heading}")
            lines.append("")

        if not found_any:
            return None
        return "\n".join(lines).strip()

    def _maybe_build_batched_inventory_answer(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        document_ids: list[uuid.UUID] | None,
        created_at_from: datetime | None,
        created_at_to: datetime | None,
    ) -> str | None:
        raw_lines = [
            line.strip() for line in _BATCH_QUESTION_SPLIT_RE.split(query_text) if line.strip()
        ]
        if len(raw_lines) < 2:
            return None

        inventory_lines = [
            line
            for line in raw_lines
            if self._should_route_to_document_inventory(
                query_text=line.lower(),
                document_ids=document_ids,
            )
        ]
        if len(inventory_lines) < 2:
            return None

        responses: list[str] = []
        for line in inventory_lines:
            answer = self._build_single_inventory_answer(
                auth=auth,
                query_text=line,
                document_ids=document_ids,
                created_at_from=created_at_from,
                created_at_to=created_at_to,
            )
            if answer is None:
                continue
            responses.append(f"Q: {line}\n{answer}")

        if not responses:
            return None
        return "\n\n".join(responses)

    def _build_single_inventory_answer(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        document_ids: list[uuid.UUID] | None,
        created_at_from: datetime | None,
        created_at_to: datetime | None,
    ) -> str | None:
        normalized = query_text.strip().lower()
        if not self._should_route_to_document_inventory(
            query_text=normalized,
            document_ids=document_ids,
        ):
            return None

        accessible_ids = self.documents.get_accessible_document_ids_global(
            user_id=auth.user_id,
            include_quarantined=True,
        )
        if document_ids is not None:
            scoped_ids = [doc_id for doc_id in document_ids if doc_id in accessible_ids]
        else:
            scoped_ids = list(accessible_ids)

        documents = self.documents.list_by_ids_global(document_ids=scoped_ids)
        if created_at_from is not None:
            documents = [doc for doc in documents if doc.created_at >= created_at_from]
        if created_at_to is not None:
            documents = [doc for doc in documents if doc.created_at <= created_at_to]

        workspace_records = self._build_workspace_records(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            documents=documents,
        )
        workspace_records = self._apply_metadata_question_filters(
            records=workspace_records,
            query_text=normalized,
        )

        if not workspace_records:
            return self._format_empty_inventory_result(
                query_text=normalized,
                all_records=self._build_workspace_records(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    documents=documents,
                ),
            )

        content_filtered_answer = self._maybe_answer_metadata_content_query(
            auth=auth,
            query_text=normalized,
            records=workspace_records,
        )
        if content_filtered_answer is not None:
            return content_filtered_answer

        if _COMPARISON_QUERY_RE.search(normalized):
            comparison_answer = self._maybe_build_document_comparison_answer(
                query_text=normalized,
                records=workspace_records,
                tenant_id=auth.tenant_id,
            )
            if comparison_answer is not None:
                return comparison_answer

        if _COLLECTION_ANALYSIS_QUERY_RE.search(normalized):
            collection_analysis_answer = self._maybe_build_collection_analysis_answer(
                query_text=normalized,
                records=workspace_records,
            )
            if collection_analysis_answer is not None:
                return collection_analysis_answer

        embedding_model_filter = self._extract_embedding_model_filter(normalized)
        if embedding_model_filter and (
            normalized.startswith("which ")
            or normalized.startswith("show ")
            or normalized.startswith("list ")
        ):
            if "indexed" in normalized or "failed" in normalized or "queued" in normalized:
                return self._format_status_answer(records=workspace_records)
            return self._format_inventory_list_answer(records=workspace_records)

        if "embedding model" in normalized or "embedder" in normalized:
            return self._format_embedding_model_answer(records=workspace_records)

        if "total storage" in normalized or "storage used" in normalized:
            total_size = sum(record.document.size_bytes for record in workspace_records)
            return self._format_storage_answer(records=workspace_records, total_size=total_size)

        if "size" in normalized or "sizes" in normalized:
            return self._format_storage_answer(
                records=workspace_records,
                total_size=sum(record.document.size_bytes for record in workspace_records),
                include_per_document=True,
            )

        if "latest" in normalized or "last uploaded" in normalized or "most recent" in normalized:
            latest = max(workspace_records, key=lambda item: item.document.created_at).document
            return (
                f"The latest uploaded document is {latest.filename}.\n"
                f"Status: {latest.status}\n"
                f"Uploaded: {latest.created_at.astimezone(UTC).strftime('%Y-%m-%d %H:%M UTC')}\n"
                f"Size: {self._format_bytes(latest.size_bytes)}"
            )

        if _FAILURE_DIAG_QUERY_RE.search(normalized):
            return self._format_failure_diagnosis_answer(records=workspace_records)

        if _OCR_VISION_QUERY_RE.search(normalized):
            return self._format_ocr_vision_answer(records=workspace_records, query_text=normalized)

        if _QUALITY_QUERY_RE.search(normalized):
            return self._format_quality_answer(records=workspace_records)

        if _COLLECTION_QUERY_RE.search(normalized):
            return self._format_collection_answer(records=workspace_records, query_text=normalized)

        if "indexed" in normalized or "failed" in normalized or "queued" in normalized:
            return self._format_status_answer(records=workspace_records)

        indexed_count = sum(
            1 for record in workspace_records if record.document.status == "indexed"
        )
        return self._format_inventory_list_answer(
            records=workspace_records,
            indexed_count=indexed_count,
        )

    @staticmethod
    def _is_document_inventory_query(query_text: str) -> bool:
        if _DOCUMENT_CONTENT_OVERRIDE_RE.search(query_text):
            return False
        return bool(
            _DOCUMENT_COUNT_QUERY_RE.search(query_text)
            or _DOCUMENT_LIST_QUERY_RE.search(query_text)
            or _DOCUMENT_METADATA_QUERY_RE.search(query_text)
            or _COLLECTION_QUERY_RE.search(query_text)
            or _COLLECTION_ANALYSIS_QUERY_RE.search(query_text)
            or _QUALITY_QUERY_RE.search(query_text)
            or _OCR_VISION_QUERY_RE.search(query_text)
            or _FAILURE_DIAG_QUERY_RE.search(query_text)
            or _COMPARISON_QUERY_RE.search(query_text)
        )

    @classmethod
    def _should_route_to_document_inventory(
        cls,
        *,
        query_text: str,
        document_ids: list[uuid.UUID] | None,
    ) -> bool:
        if not cls._is_document_inventory_query(query_text):
            return False
        if not document_ids:
            return True
        if cls._is_explicit_document_metadata_query(query_text):
            return True
        if cls._is_selected_document_content_query(query_text):
            return False
        return False

    @staticmethod
    def _is_explicit_document_metadata_query(query_text: str) -> bool:
        normalized = query_text.strip().lower()
        if _DOCUMENT_CONTENT_OVERRIDE_RE.search(normalized):
            return False
        if _DOCUMENT_CONTENT_INTENT_RE.search(normalized):
            return False
        if _DOCUMENT_OPERATIONAL_METADATA_RE.search(normalized):
            return True
        return bool(
            _DOCUMENT_COUNT_QUERY_RE.search(normalized)
            or _DOCUMENT_LIST_QUERY_RE.search(normalized)
            or _DOCUMENT_METADATA_QUERY_RE.search(normalized)
        )

    @staticmethod
    def _is_selected_document_content_query(query_text: str) -> bool:
        normalized = query_text.strip().lower()
        if _DOCUMENT_CONTENT_OVERRIDE_RE.search(normalized):
            return True
        if _DOCUMENT_OUTLINE_QUERY_RE.search(normalized):
            return True
        if _DOCUMENT_CONTENT_INTENT_RE.search(normalized):
            return True
        if _QUOTED_TERM_RE.search(normalized) and _CONTENT_FILTER_QUERY_RE.search(normalized):
            return True
        return ":" in normalized and any(
            token in normalized for token in ("table", "figure", "diagram", "chart", "section")
        )

    @staticmethod
    def _is_document_outline_query(query_text: str) -> bool:
        return bool(_DOCUMENT_OUTLINE_QUERY_RE.search(query_text))

    def _build_workspace_records(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        documents: list[Any],
    ) -> list[DocumentWorkspaceRecord]:
        if not documents:
            return []

        document_ids = [doc.id for doc in documents]
        embedding_summaries = self.chunks.get_embedding_summaries_by_document_ids(
            tenant_id=tenant_id,
            document_ids=document_ids,
        )
        chunk_stats = self.chunks.get_chunk_stats_by_document_ids(
            tenant_id=tenant_id,
            document_ids=document_ids,
        )
        ingestion_jobs = self.jobs.get_by_document_ids(
            tenant_id=tenant_id,
            document_ids=document_ids,
        )
        collection_names = self.collections.get_document_collection_names_global(
            user_id=user_id,
            document_ids=document_ids,
        )

        results = []
        for doc in documents:
            summary = embedding_summaries.get(doc.id)
            stats = chunk_stats.get(doc.id)
            results.append(
                DocumentWorkspaceRecord(
                    document=doc,
                    embedding_provider=summary.provider if summary else None,
                    embedding_model=summary.model if summary else None,
                    embedded_chunk_count=summary.embedded_chunk_count if summary else 0,
                    chunk_count=stats.chunk_count if stats else 0,
                    avg_chunk_quality=stats.avg_quality_score if stats else None,
                    ingestion_job=ingestion_jobs.get(doc.id),
                    collections=collection_names.get(doc.id, []),
                )
            )
        return results

    def _apply_metadata_question_filters(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        query_text: str,
    ) -> list[DocumentWorkspaceRecord]:
        next_documents = list(records)

        status_matches = [
            match.group(1).lower().replace(" ", "_").replace("-", "_")
            for match in _DOC_STATUS_RE.finditer(query_text)
        ]
        if any(token in query_text for token in ("embedding model", "embedder")):
            status_matches = [status for status in status_matches if status != "embedding"]
        if (
            len(set(status_matches)) == 1
            and (
                query_text.startswith("show ")
                or query_text.startswith("list ")
                or query_text.startswith("which ")
            )
            and " vs " not in query_text
            and " or " not in query_text
        ):
            requested = status_matches[0]
            next_documents = [
                record for record in next_documents if record.document.status == requested
            ]

        named_match = _NAMED_FILTER_RE.search(query_text)
        if named_match:
            raw = named_match.group(1) or named_match.group(2) or ""
            needle = raw.strip().strip("?").strip().lower()
            if needle:
                next_documents = [
                    record
                    for record in next_documents
                    if needle in record.document.filename.lower()
                ]

        collection_name = self._extract_collection_filter(query_text, next_documents)
        if collection_name:
            collection_needle = collection_name.lower()
            next_documents = [
                record
                for record in next_documents
                if any(collection_needle in collection.lower() for collection in record.collections)
            ]

        embedding_model = self._extract_embedding_model_filter(query_text)
        if embedding_model:
            embedding_needle = embedding_model.lower()
            next_documents = [
                record
                for record in next_documents
                if record.embedding_model is not None
                and embedding_needle in record.embedding_model.lower()
            ]

        now = datetime.now(tz=UTC)
        if "uploaded today" in query_text or re.search(r"(?i)\btoday\b", query_text):
            today = now.date()
            next_documents = [
                record
                for record in next_documents
                if record.document.created_at.astimezone(UTC).date() == today
            ]
        elif "uploaded yesterday" in query_text or re.search(r"(?i)\byesterday\b", query_text):
            yesterday = (now - timedelta(days=1)).date()
            next_documents = [
                record
                for record in next_documents
                if record.document.created_at.astimezone(UTC).date() == yesterday
            ]
        elif "this week" in query_text:
            week_start = (now - timedelta(days=now.weekday())).date()
            next_documents = [
                record
                for record in next_documents
                if record.document.created_at.astimezone(UTC).date() >= week_start
            ]
        elif "this month" in query_text:
            next_documents = [
                record
                for record in next_documents
                if (
                    record.document.created_at.astimezone(UTC).year == now.year
                    and record.document.created_at.astimezone(UTC).month == now.month
                )
            ]

        return next_documents

    def _format_embedding_model_answer(self, *, records: list[DocumentWorkspaceRecord]) -> str:
        lines = ["Embedding runtime by document:"]
        for record in records:
            doc = record.document
            if record.embedding_model is None:
                lines.append(f"- {doc.filename}: not embedded yet")
                continue
            lines.append(
                f"- {doc.filename}: {record.embedding_provider} / {record.embedding_model} "
                f"({record.embedded_chunk_count} chunks)"
            )
        return "\n".join(lines)

    def _format_status_answer(self, *, records: list[DocumentWorkspaceRecord]) -> str:
        by_status: dict[str, list[Any]] = {}
        for record in records:
            by_status.setdefault(record.document.status, []).append(record.document)

        lines = [f"Document status summary for {len(records)} documents:"]
        for status in sorted(by_status):
            lines.append(f"- {status}: {len(by_status[status])}")

        lines.append("")
        lines.append("Documents:")
        for record in records:
            doc = record.document
            lines.append(f"- {doc.filename} ({doc.status})")
        return "\n".join(lines)

    def _format_storage_answer(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        total_size: int,
        include_per_document: bool = False,
    ) -> str:
        lines = [
            f"Total storage used by {len(records)} documents: {self._format_bytes(total_size)}"
        ]
        if include_per_document:
            lines.append("")
            lines.append("Per-document sizes:")
            for record in records:
                doc = record.document
                lines.append(f"- {doc.filename}: {self._format_bytes(doc.size_bytes)}")
        return "\n".join(lines)

    def _format_inventory_list_answer(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        indexed_count: int | None = None,
    ) -> str:
        resolved_indexed = indexed_count
        if resolved_indexed is None:
            resolved_indexed = sum(1 for record in records if record.document.status == "indexed")

        lines = [f"You currently have {len(records)} documents in this workspace."]
        if resolved_indexed == len(records):
            lines.append("All of them are indexed and ready for querying.")
        else:
            lines.append(f"{resolved_indexed} of them are indexed and query-ready.")
        lines.append("")
        lines.append("Available documents:")
        for record in records:
            doc = record.document
            lines.append(f"- {doc.filename} ({doc.status})")
        return "\n".join(lines)

    def _format_empty_inventory_result(
        self,
        *,
        query_text: str,
        all_records: list[DocumentWorkspaceRecord],
    ) -> str:
        if not all_records:
            return "You currently have no available documents in this workspace."

        named_match = _NAMED_FILTER_RE.search(query_text)
        if named_match:
            raw = named_match.group(1) or named_match.group(2) or ""
            needle = raw.strip().strip("?").strip()
            if needle:
                lines = [f'No documents matched the filename filter "{needle}".']
                if _FALLBACK_LIST_RE.search(query_text) or "what documents" in query_text:
                    lines.append("")
                    lines.append(self._format_inventory_list_answer(records=all_records))
                return "\n".join(lines)

        collection_name = self._extract_collection_filter(query_text, all_records)
        if collection_name:
            return f'No documents matched Qel Connect space "{collection_name}" in the current workspace slice.'

        embedding_model = self._extract_embedding_model_filter(query_text)
        if embedding_model:
            return f'No documents matched embedding model "{embedding_model}" in the current workspace slice.'

        status_matches = [
            match.group(1).lower().replace(" ", "_").replace("-", "_")
            for match in _DOC_STATUS_RE.finditer(query_text)
        ]
        if status_matches:
            requested = status_matches[0]
            return f'No documents matched the requested status filter "{requested}".'

        return "No documents matched the requested workspace filters."

    def _build_inventory_grounding_chunks(
        self,
        *,
        query_text: str,
        grounding_text: str,
    ) -> list[RetrievedChunk]:
        metadata_content = (
            "Workspace metadata snapshot. Treat this as the source of truth for the current question.\n"
            "Rules:\n"
            "- Answer naturally, but only from the metadata in this snapshot.\n"
            "- Use fluent prose instead of copying the snapshot labels verbatim.\n"
            "- If the user asks for each document separately, organize the answer by document with clear sections.\n"
            "- Prefer complete sentences, direct wording, and concrete detail from the snapshot.\n"
            "- Never claim the workspace is empty unless the snapshot explicitly says there are no documents.\n"
            "- If a requested filename or filter has no match, say that clearly.\n"
            "- If the user asks what documents are available instead, list the available documents from this snapshot.\n\n"
            f"User request:\n{query_text}\n\n"
            f"Grounded workspace facts:\n{grounding_text}"
        )
        return [
            RetrievedChunk(
                document_id=generate_uuid7_with_fallback(),
                chunk_id=generate_uuid7_with_fallback(),
                filename="workspace-metadata",
                content=metadata_content,
                similarity_score=1.0,
                source_type="workspace",
                section_header="document_inventory",
                page_number=None,
            )
        ]

    @staticmethod
    def _build_inventory_llm_query(query_text: str) -> str:
        return (
            f"{query_text}\n\n"
            "Answer from the workspace metadata snapshot only. "
            "Keep the wording natural, direct, and non-template-like. "
            "Write like an intelligent assistant, not like a status dump. "
            "When the user asks for detailed information separately, break the answer into per-document sections. "
            "If no filename/filter matches, say that explicitly instead of saying the workspace is empty."
        )

    def _build_outline_grounding_chunks(
        self,
        *,
        query_text: str,
        grounding_text: str,
    ) -> list[RetrievedChunk]:
        outline_content = (
            "Document outline snapshot. Treat this as the source of truth for the current question.\n"
            "- Answer naturally, but only from the outline in this snapshot.\n"
            "- If the user asks for document titles or section headings, state them directly.\n\n"
            f"User request:\n{query_text}\n\n"
            f"Grounded outline facts:\n{grounding_text}"
        )
        return [
            RetrievedChunk(
                document_id=generate_uuid7_with_fallback(),
                chunk_id=generate_uuid7_with_fallback(),
                filename="document-outline",
                content=outline_content,
                similarity_score=1.0,
                source_type="workspace",
                section_header="document_outline",
                page_number=None,
            )
        ]

    @staticmethod
    def _build_outline_llm_query(query_text: str) -> str:
        return (
            f"{query_text}\n\n"
            "Answer from the document outline snapshot only. "
            "If titles or section headings are available, present them clearly and naturally."
        )

    def _extract_document_outline_from_chunks(
        self,
        chunk_contents: list[str],
    ) -> tuple[str | None, list[str]]:
        title: str | None = None
        headings: list[str] = []
        seen: set[str] = set()

        for chunk in chunk_contents[:12]:
            for raw_line in chunk.splitlines():
                line = " ".join(raw_line.split()).strip(" -\t")
                if not line or len(line) < 3:
                    continue
                if title is None and self._looks_like_document_title(line):
                    title = line
                    continue
                if self._looks_like_section_heading(line):
                    normalized = line.rstrip(".")
                    if normalized.lower() in seen:
                        continue
                    seen.add(normalized.lower())
                    headings.append(normalized)
        return title, headings

    @staticmethod
    def _looks_like_document_title(line: str) -> bool:
        lowered = line.lower()
        if any(
            token in lowered
            for token in (
                "published as",
                "conference paper",
                "cornell university",
                "{",
                "@",
                "arxiv",
            )
        ):
            return False
        if line.endswith("."):
            return False
        if _SECTION_HEADING_LINE_RE.match(line):
            return False
        return bool(_TITLE_CANDIDATE_RE.match(line))

    @staticmethod
    def _looks_like_section_heading(line: str) -> bool:
        compact = line.strip()
        if len(compact) > 120:
            return False
        if compact.endswith(".") and len(compact.split()) > 6:
            return False
        if _SECTION_HEADING_LINE_RE.match(compact):
            return True
        return bool(re.match(r"^\d+(?:\.\d+)*\s+[A-Z][A-Za-z0-9 ,:/()'\-]{2,80}$", compact))

    def _format_failure_diagnosis_answer(self, *, records: list[DocumentWorkspaceRecord]) -> str:
        failures = [
            record
            for record in records
            if record.document.status in {"failed", "dead_lettered"}
            or (record.ingestion_job is not None and record.ingestion_job.last_error_message)
        ]
        if not failures:
            return "No failed or dead-lettered documents were found in this workspace."

        lines = ["Failed ingestion diagnostics:"]
        for record in failures:
            lines.extend(self._render_failure_record(record))
        return "\n".join(lines)

    def _format_ocr_vision_answer(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        query_text: str,
    ) -> str:
        target = (
            "ocr"
            if "ocr" in query_text and "vision" not in query_text
            else ("vision" if "vision" in query_text and "ocr" not in query_text else "both")
        )
        if target == "ocr":
            filtered = [record for record in records if record.document.extraction_ocr_used]
            label = "OCR"
        elif target == "vision":
            filtered = [record for record in records if record.document.extraction_vision_used]
            label = "Vision"
        else:
            filtered = [
                record
                for record in records
                if record.document.extraction_ocr_used or record.document.extraction_vision_used
            ]
            label = "OCR/Vision"

        if not filtered:
            return f"No documents using {label} were found."

        lines = [f"Documents using {label}:"]
        for record in filtered:
            doc = record.document
            details: list[str] = []
            if doc.extraction_ocr_used:
                details.append("OCR")
            if doc.extraction_vision_used:
                details.append("Vision")
            extra: list[str] = []
            if doc.extraction_method:
                extra.append(doc.extraction_method)
            if doc.extraction_coverage_score is not None:
                extra.append(f"coverage {round(doc.extraction_coverage_score * 100)}%")
            suffix = f" | {', '.join(extra)}" if extra else ""
            lines.append(f"- {doc.filename} ({', '.join(details)}){suffix}")
        return "\n".join(lines)

    def _format_quality_answer(self, *, records: list[DocumentWorkspaceRecord]) -> str:
        low_quality = [
            record
            for record in records
            if record.document.quarantined
            or (
                record.document.information_yield is not None
                and record.document.information_yield < 70
            )
            or (
                record.document.extraction_coverage_score is not None
                and record.document.extraction_coverage_score < 0.5
            )
        ]
        if not low_quality:
            return "No low-quality documents were detected in the current workspace."

        lines = ["Low-quality document signals:"]
        for record in low_quality:
            doc = record.document
            quality_reasons = self._quality_signals(record)
            lines.append(f"- {doc.filename}: {', '.join(quality_reasons)}")
            if doc.extraction_warnings:
                lines.append(f"  Warnings: {', '.join(doc.extraction_warnings)}")
        return "\n".join(lines)

    def _format_collection_answer(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        query_text: str,
    ) -> str:
        collection_name = self._extract_collection_filter(query_text, records)
        if collection_name:
            filtered = [
                record
                for record in records
                if any(
                    collection_name.lower() in collection.lower()
                    for collection in record.collections
                )
            ]
            if not filtered:
                return f'No documents were found in Qel Connect space "{collection_name}".'

            lines = [f'Documents in Qel Connect space "{collection_name}":']
            for record in filtered:
                lines.append(f"- {record.document.filename} ({record.document.status})")
            return "\n".join(lines)

        if "which collection" in query_text or "what collection" in query_text:
            lines = ["Qel Connect membership by document:"]
            for record in records:
                doc = record.document
                if record.collections:
                    lines.append(f"- {doc.filename}: {', '.join(record.collections)}")
                else:
                    lines.append(f"- {doc.filename}: no Qel Connect space")
            return "\n".join(lines)

        collection_index: dict[str, list[str]] = {}
        for record in records:
            for name in record.collections:
                collection_index.setdefault(name, []).append(record.document.filename)
        if not collection_index:
            return "No Qel Connect memberships were found for the current document set."

        lines = ["Qel Connect spaces in this workspace slice:"]
        for name in sorted(collection_index):
            lines.append(f"- {name}: {len(collection_index[name])} documents")
        return "\n".join(lines)
