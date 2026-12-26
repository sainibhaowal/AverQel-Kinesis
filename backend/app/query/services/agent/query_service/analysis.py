from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from app.auth.dependencies import AuthContext
from app.query.schemas.structured_response import (
    StructuredAnswerResponse,
)
from app.query.services.retrieval.snippet_service import SnippetService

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


from .types import DocumentWorkspaceRecord, QueryExecutionResult  # noqa: E402


class QueryAnalysisMixin:
    """Document comparison, collection analysis, health, and persistence helpers."""

    def _maybe_build_document_comparison_answer(
        self,
        *,
        query_text: str,
        records: list[DocumentWorkspaceRecord],
        tenant_id: uuid.UUID,
    ) -> str | None:
        explicit_needles = self._extract_named_comparison_needles(query_text)
        if not self._has_explicit_comparison_intent(
            query_text=query_text,
            records=records,
            explicit_needles=explicit_needles,
        ):
            return None

        comparison_records = self._select_records_for_comparison(
            query_text=query_text,
            records=records,
            explicit_needles=explicit_needles,
        )
        if len(comparison_records) < 2:
            return None

        evidence_term = self._extract_content_filter_term(query_text)
        evidence_hits = self._collect_evidence_hits(
            tenant_id=tenant_id,
            records=comparison_records,
            evidence_term=evidence_term,
        )
        scored = [
            (record, self._compute_document_health(record)) for record in comparison_records[:5]
        ]
        healthiest = max(scored, key=lambda item: item[1]["score"])
        weakest = min(scored, key=lambda item: item[1]["score"])

        lines = [
            f"Compared {len(scored)} documents across content evidence, ingestion health, extraction quality, and runtime setup.",
            f"Healthiest overall: {healthiest[0].document.filename} ({healthiest[1]['score']}/100).",
            f"Most at risk: {weakest[0].document.filename} ({weakest[1]['score']}/100).",
            "",
        ]
        for record, health in scored:
            doc = record.document
            extraction_bits = self._describe_extraction(record)
            runtime_bits = self._describe_runtime(record)
            lines.append(
                f"- {doc.filename}: status {doc.status}, health {health['score']}/100 ({health['band']})"
            )
            lines.append(f"  Extraction: {extraction_bits}")
            lines.append(f"  Runtime: {runtime_bits}")
            if health["reasons"]:
                lines.append(f"  Signals: {', '.join(health['reasons'])}")
            for evidence in evidence_hits.get(doc.id, []):
                lines.append(f"  Evidence: {evidence}")
        return "\n".join(lines)

    def _maybe_build_collection_analysis_answer(
        self,
        *,
        query_text: str,
        records: list[DocumentWorkspaceRecord],
    ) -> str | None:
        collection_index: dict[str, list[DocumentWorkspaceRecord]] = {}
        for record in records:
            for name in record.collections:
                collection_index.setdefault(name, []).append(record)

        if not collection_index:
            return None

        collection_name = self._extract_collection_filter(query_text, records)
        if collection_name and (
            "summary" in query_text or "summarize" in query_text or "overview" in query_text
        ):
            return self._format_collection_summary(
                collection_name=collection_name,
                records=collection_index.get(collection_name, []),
            )

        coverage_term = self._extract_collection_topic(query_text)
        if coverage_term:
            ranked_collections = sorted(
                (
                    (
                        name,
                        self._score_collection_coverage(
                            records=collection_records,
                            query_term=coverage_term,
                        ),
                    )
                    for name, collection_records in collection_index.items()
                ),
                key=lambda item: item[1]["score"],
                reverse=True,
            )
            best_name, best_payload = ranked_collections[0]
            lines = [
                f'The strongest Qel Connect space for "{coverage_term}" is {best_name}.',
                f"Coverage score: {best_payload['score']:.1f}",
                f"Matching documents: {best_payload['matched_docs']}/{best_payload['document_count']}",
            ]
            if best_payload["evidence"]:
                lines.append("Evidence:")
                for evidence in best_payload["evidence"][:3]:
                    lines.append(f"- {evidence}")
            if len(ranked_collections) > 1:
                runner_up_name, runner_up_payload = ranked_collections[1]
                lines.append(f"Runner-up: {runner_up_name} ({runner_up_payload['score']:.1f})")
            return "\n".join(lines)

        return None

    def _maybe_answer_metadata_content_query(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        records: list[DocumentWorkspaceRecord],
    ) -> str | None:
        if not self._is_explicit_metadata_content_filter_query(query_text):
            return None

        term = self._extract_content_filter_term(query_text)
        if not term:
            return None

        retrieved = self.chunks.search_document_text(
            tenant_id=auth.tenant_id,
            query=term,
            document_ids=[record.document.id for record in records],
            limit=min(max(len(records) * 3, 6), 30),
        )
        if not retrieved:
            return f'No documents in the current filtered set matched "{term}".'

        matched: dict[uuid.UUID, DocumentWorkspaceRecord] = {
            record.document.id: record
            for record in records
            if any(hit.document_id == record.document.id for hit in retrieved)
        }
        if not matched:
            return f'No documents in the current filtered set matched "{term}".'

        scope = self._describe_filter_scope(records=records, query_text=query_text)
        lines = [f'Documents matching "{term}" {scope}:']
        hits_by_document: dict[uuid.UUID, list[Any]] = {}
        for hit in retrieved:
            hits_by_document.setdefault(hit.document_id, []).append(hit)

        for record in matched.values():
            doc = record.document
            lines.append(f"- {doc.filename} ({doc.status})")
            for hit in hits_by_document.get(doc.id, [])[:2]:
                snippet = SnippetService.clean(hit.content, max_chars=180)
                page = f" p.{hit.page_number}" if hit.page_number is not None else ""
                lines.append(f"  Evidence{page}: {snippet}")
        return "\n".join(lines)

    @staticmethod
    def _extract_content_filter_term(query_text: str) -> str | None:
        quoted = _QUOTED_TERM_RE.search(query_text)
        if quoted:
            return quoted.group(1).strip()

        for marker in (
            "mention ",
            "mentions ",
            "contains ",
            "contain ",
            "about ",
            "discuss ",
        ):
            if marker in query_text:
                term = query_text.split(marker, 1)[1].strip().strip("?").strip()
                return term or None
        return None

    @staticmethod
    def _is_explicit_metadata_content_filter_query(query_text: str) -> bool:
        normalized = query_text.strip().lower()
        if not _CONTENT_FILTER_QUERY_RE.search(normalized):
            return False
        if _QUOTED_TERM_RE.search(normalized):
            return True
        explicit_prefixes = (
            "which documents mention ",
            "which documents mentions ",
            "which documents contain ",
            "which documents contains ",
            "which documents talk about ",
            "which documents discuss ",
            "which documents are about ",
            "show documents that mention ",
            "show documents containing ",
            "show documents about ",
            "list documents that mention ",
            "list documents containing ",
            "list documents about ",
            "what documents mention ",
            "what documents contain ",
            "what documents are about ",
            "which files mention ",
            "which files contain ",
            "which pdfs mention ",
            "which pdfs contain ",
        )
        return any(prefix in normalized for prefix in explicit_prefixes)

    def _extract_collection_filter(
        self,
        query_text: str,
        records: list[DocumentWorkspaceRecord],
    ) -> str | None:
        available_collections = {
            collection.lower(): collection
            for record in records
            for collection in record.collections
        }
        if not available_collections:
            return None

        explicit_match = _COLLECTION_FILTER_RE.search(query_text)
        if explicit_match:
            raw_value = next((group for group in explicit_match.groups() if group), "")
            candidate = raw_value.strip().strip("?").strip()
            if candidate and candidate.lower() not in {
                "do you have",
                "contains",
                "membership",
            }:
                for lowered, original in available_collections.items():
                    if candidate.lower() in lowered or lowered in candidate.lower():
                        return original

        for lowered, original in available_collections.items():
            if lowered in query_text:
                return original
        return None

    @staticmethod
    def _extract_embedding_model_filter(query_text: str) -> str | None:
        explicit_match = _EMBEDDING_MODEL_FILTER_RE.search(query_text)
        if explicit_match:
            candidate = next((group for group in explicit_match.groups() if group), "")
            candidate = candidate.strip().strip("?").strip()
            if candidate and candidate.lower() not in {
                "per",
                "per document",
                "used",
                "was used",
            }:
                return candidate
        return None

    def _quality_signals(self, record: DocumentWorkspaceRecord) -> list[str]:
        doc = record.document
        quality_reasons: list[str] = []
        if doc.quarantined:
            quality_reasons.append("quarantined")
        if doc.information_yield is not None and doc.information_yield < 70:
            quality_reasons.append(f"yield {round(doc.information_yield)}%")
        if doc.extraction_coverage_score is not None and doc.extraction_coverage_score < 0.5:
            quality_reasons.append(f"coverage {round(doc.extraction_coverage_score * 100)}%")
        if record.embedded_chunk_count == 0 and doc.status != "indexed":
            quality_reasons.append("no embedded chunks")
        if not quality_reasons:
            quality_reasons.append("no major low-quality signal recorded")
        return quality_reasons

    def _render_failure_record(self, record: DocumentWorkspaceRecord) -> list[str]:
        doc = record.document
        job = record.ingestion_job
        reason = (
            getattr(job, "last_error_message", None)
            or getattr(job, "dead_letter_reason", None)
            or getattr(job, "last_error_code", None)
            or "No explicit error message recorded."
        )
        code = getattr(job, "last_error_code", None) if job is not None else None
        attempts = (
            f"{job.attempt_count}/{job.max_attempts}"
            if job is not None and getattr(job, "max_attempts", None)
            else None
        )
        stage = getattr(job, "status", None) if job is not None else None

        lines = [f"- {doc.filename} ({doc.status})"]
        if stage:
            lines.append(f"  Stage: {stage}")
        lines.append(f"  Progress: {doc.processing_progress}%")
        if attempts:
            lines.append(f"  Attempts: {attempts}")
        if code:
            lines.append(f"  Error code: {code}")
        lines.append(f"  Reason: {reason}")
        if doc.extraction_warnings:
            lines.append(f"  Extraction warnings: {', '.join(doc.extraction_warnings)}")
        return lines

    def _describe_filter_scope(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        query_text: str,
    ) -> str:
        scope_parts: list[str] = []
        status_matches = {
            match.group(1).lower().replace(" ", "_").replace("-", "_")
            for match in _DOC_STATUS_RE.finditer(query_text)
        }
        if len(status_matches) == 1:
            scope_parts.append(f"within {next(iter(status_matches))} documents")

        collection_name = self._extract_collection_filter(query_text, records)
        if collection_name:
            scope_parts.append(f'in collection "{collection_name}"')

        embedding_model = self._extract_embedding_model_filter(query_text)
        if embedding_model:
            scope_parts.append(f'using embedding model "{embedding_model}"')

        if _OCR_VISION_QUERY_RE.search(query_text):
            if "ocr" in query_text and "vision" not in query_text:
                scope_parts.append("using OCR")
            elif "vision" in query_text and "ocr" not in query_text:
                scope_parts.append("using vision extraction")

        if _QUALITY_QUERY_RE.search(query_text):
            scope_parts.append("within the low-quality slice")

        if not scope_parts:
            return "after metadata filtering"
        return "in the filtered workspace slice (" + ", ".join(scope_parts) + ")"

    def _select_records_for_comparison(
        self,
        *,
        query_text: str,
        records: list[DocumentWorkspaceRecord],
        explicit_needles: list[str] | None = None,
    ) -> list[DocumentWorkspaceRecord]:
        resolved_needles = explicit_needles or self._extract_named_comparison_needles(query_text)
        matched = []
        for record in records:
            filename = record.document.filename.lower()
            basename = filename.rsplit(".", 1)[0]
            if filename in query_text or basename in query_text:
                matched.append(record)
                continue
            if any(needle in filename or needle in basename for needle in resolved_needles):
                matched.append(record)

        if len(matched) >= 2:
            deduped: dict[uuid.UUID, DocumentWorkspaceRecord] = {}
            for record in matched:
                deduped[record.document.id] = record
            return list(deduped.values())

        return records[: min(len(records), 5)]

    @staticmethod
    def _extract_named_comparison_needles(query_text: str) -> list[str]:
        return [match.group(1).strip().lower() for match in _QUOTED_TERM_RE.finditer(query_text)]

    def _has_explicit_comparison_intent(
        self,
        *,
        query_text: str,
        records: list[DocumentWorkspaceRecord],
        explicit_needles: list[str],
    ) -> bool:
        if any(
            token in query_text for token in ("compare", "comparison", "difference", "side by side")
        ):
            return True

        if any(token in query_text for token in ("versus", " vs ", " vs.", " vs?")):
            return (
                any(
                    record.document.filename.lower() in query_text
                    or record.document.filename.lower().rsplit(".", 1)[0] in query_text
                    for record in records
                )
                or len(explicit_needles) >= 2
            )

        return False

    def _collect_evidence_hits(
        self,
        *,
        tenant_id: uuid.UUID,
        records: list[DocumentWorkspaceRecord],
        evidence_term: str | None,
    ) -> dict[uuid.UUID, list[str]]:
        if evidence_term:
            hits = self.chunks.search_document_text(
                tenant_id=tenant_id,
                document_ids=[record.document.id for record in records],
                query=evidence_term,
                limit=min(max(len(records) * 2, 4), 20),
            )
            grouped: dict[uuid.UUID, list[str]] = {}
            for hit in hits:
                snippet = SnippetService.clean(hit.content, max_chars=170)
                page = f"p.{hit.page_number}" if hit.page_number is not None else "snippet"
                grouped.setdefault(hit.document_id, []).append(f"{page}: {snippet}")
            return grouped

        grouped = {}
        for record in records:
            preview_chunks = self.chunks.get_by_document_id(
                tenant_id=tenant_id,
                document_id=record.document.id,
                limit=1,
            )
            if not preview_chunks:
                continue
            grouped[record.document.id] = [
                SnippetService.clean(preview_chunks[0].content, max_chars=170)
            ]
        return grouped

    @staticmethod
    def _extract_collection_topic(query_text: str) -> str | None:
        for marker in (
            "best collection for ",
            "best collection to answer ",
            "strongest coverage for ",
            "which collection has the strongest coverage for ",
            "which collection is best for ",
        ):
            if marker in query_text:
                term = (
                    query_text.split(marker, 1)[1].strip().strip("?").strip().strip('"').strip("'")
                )
                return term or None
        return None

    def _score_collection_coverage(
        self,
        *,
        records: list[DocumentWorkspaceRecord],
        query_term: str,
    ) -> dict[str, Any]:
        hits = self.chunks.search_document_text(
            tenant_id=records[0].document.tenant_id,
            document_ids=[record.document.id for record in records],
            query=query_term,
            limit=min(max(len(records) * 4, 8), 30),
        )
        matched_doc_ids = {hit.document_id for hit in hits}
        avg_health = (
            sum(self._compute_document_health(record)["score"] for record in records) / len(records)
            if records
            else 0.0
        )
        evidence = []
        for hit in hits[:4]:
            snippet = SnippetService.clean(hit.content, max_chars=160)
            evidence.append(f"{hit.filename}: {snippet}")
        score = (len(matched_doc_ids) * 10.0) + (len(hits) * 2.0) + (avg_health * 0.1)
        return {
            "score": score,
            "matched_docs": len(matched_doc_ids),
            "document_count": len(records),
            "evidence": evidence,
        }

    def _format_collection_summary(
        self,
        *,
        collection_name: str,
        records: list[DocumentWorkspaceRecord],
    ) -> str:
        if not records:
            return f'No documents were found in Qel Connect space "{collection_name}".'

        total_size = sum(record.document.size_bytes for record in records)
        avg_health = sum(
            self._compute_document_health(record)["score"] for record in records
        ) / len(records)
        statuses: dict[str, int] = {}
        for record in records:
            statuses[record.document.status] = statuses.get(record.document.status, 0) + 1

        lines = [
            f'Qel Connect summary for "{collection_name}":',
            f"- Documents: {len(records)}",
            f"- Total storage: {self._format_bytes(total_size)}",
            f"- Average document health: {avg_health:.1f}/100",
            f"- Status mix: {', '.join(f'{status}={count}' for status, count in sorted(statuses.items()))}",
            "Documents:",
        ]
        for record in records[:6]:
            health = self._compute_document_health(record)
            lines.append(
                f"- {record.document.filename}: {record.document.status}, health {health['score']}/100, "
                f"embedding {record.embedding_model or 'not embedded'}"
            )
        return "\n".join(lines)

    def _compute_document_health(self, record: DocumentWorkspaceRecord) -> dict[str, Any]:
        doc = record.document
        score = 100.0
        reasons: list[str] = []

        if doc.status in {"failed", "dead_lettered"}:
            score -= 40
            reasons.append("failed ingestion")
        elif doc.status in {
            "queued",
            "downloading",
            "parsing",
            "chunking",
            "embedding",
        }:
            score -= 15
            reasons.append(f"in-progress ({doc.status})")
        elif doc.status == "needs_reingestion":
            score -= 25
            reasons.append("needs re-ingestion")

        if doc.quarantined:
            score -= 20
            reasons.append("quarantined")
        if doc.information_yield is not None:
            if doc.information_yield < 70:
                score -= min(25.0, (70 - doc.information_yield) * 0.5)
                reasons.append(f"low yield {round(doc.information_yield)}%")
        else:
            score -= 8
            reasons.append("missing yield score")
        if doc.extraction_coverage_score is not None:
            if doc.extraction_coverage_score < 0.5:
                score -= min(20.0, (0.5 - doc.extraction_coverage_score) * 40)
                reasons.append(f"low coverage {round(doc.extraction_coverage_score * 100)}%")
        else:
            score -= 6
            reasons.append("missing coverage score")

        if doc.extraction_warnings:
            score -= min(12.0, len(doc.extraction_warnings) * 4.0)
            reasons.append(f"{len(doc.extraction_warnings)} extraction warning(s)")
        if record.embedded_chunk_count == 0:
            score -= 18
            reasons.append("no embedded chunks")
        if record.chunk_count == 0:
            score -= 12
            reasons.append("no text chunks")
        if record.avg_chunk_quality is not None and record.avg_chunk_quality < 0:
            score -= min(10.0, abs(record.avg_chunk_quality) * 10.0)
            reasons.append(f"negative citation feedback ({record.avg_chunk_quality:.2f})")

        final_score = max(0, min(100, int(round(score))))
        if final_score >= 85:
            band = "strong"
        elif final_score >= 70:
            band = "healthy"
        elif final_score >= 50:
            band = "watch"
        elif final_score >= 30:
            band = "at-risk"
        else:
            band = "critical"
        return {"score": final_score, "band": band, "reasons": reasons}

    def _describe_extraction(self, record: DocumentWorkspaceRecord) -> str:
        doc = record.document
        method = doc.extraction_method or "unknown method"
        coverage = (
            f"coverage {round(doc.extraction_coverage_score * 100)}%"
            if doc.extraction_coverage_score is not None
            else "coverage n/a"
        )
        yield_text = (
            f"yield {round(doc.information_yield)}%"
            if doc.information_yield is not None
            else "yield n/a"
        )
        modality = []
        if doc.extraction_ocr_used:
            modality.append("OCR")
        if doc.extraction_vision_used:
            modality.append("Vision")
        if not modality:
            modality.append("native text")
        return f"{method}, {coverage}, {yield_text}, {', '.join(modality)}"

    def _describe_runtime(self, record: DocumentWorkspaceRecord) -> str:
        embedding = (
            f"{record.embedding_provider} / {record.embedding_model}"
            if record.embedding_model
            else "not embedded"
        )
        collections = (
            ", ".join(record.collections) if record.collections else "no Qel Connect space"
        )
        quality = (
            f", avg chunk quality {record.avg_chunk_quality:.2f}"
            if record.avg_chunk_quality is not None
            else ""
        )
        return (
            f"{embedding}, chunks {record.chunk_count}, embedded {record.embedded_chunk_count}, "
            f"Qel Connect spaces {collections}{quality}"
        )

    @staticmethod
    def _format_bytes(size_bytes: int) -> str:
        value = float(size_bytes)
        units = ["B", "KB", "MB", "GB", "TB"]
        for unit in units:
            if value < 1024 or unit == units[-1]:
                if unit == "B":
                    return f"{int(value)} {unit}"
                return f"{value:.2f} {unit}"
            value /= 1024
        return f"{size_bytes} B"

    def _persist_inventory_query_result(
        self,
        *,
        auth: AuthContext,
        query_text: str,
        normalized_query: str,
        normalized_filters: dict[str, Any],
        top_k: int,
        answer: str | StructuredAnswerResponse,
        conversation_id: uuid.UUID,
        conversation_kind: str = "query",
        search_mode: str,
        confidence: float = 1.0,
        followup_items: list[str] | None = None,
        provider_metadata: dict[str, Any] | None = None,
    ) -> QueryExecutionResult:
        trace_id = self._resolve_trace_id()
        citations: list[dict[str, Any]] = []

        self.queries.create_query(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            query_text=query_text,
            normalized_query=normalized_query,
            filters=normalized_filters,
            top_k=top_k,
            cache_hit=False,
            answer=self._answer_to_storage_text(answer),
            confidence=confidence,
            trace_id=trace_id,
        )
        self.chat.add_message(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            kind=conversation_kind,
            role="assistant",
            content=self._answer_to_followup_text(answer),
            metadata_json={
                "trace_id": trace_id,
                "confidence": confidence,
                "citations": citations,
                "search_mode": search_mode,
                "provider": provider_metadata
                or {
                    "type": "system",
                    "model": "document_inventory",
                },
                "reasoning_trace": None,
                "status_history": self._followup_status_history(list(followup_items or [])),
                "files": [],
                "output": [],
                "follow_up_suggestions": list(followup_items or []),
            },
        )
        self._maybe_commit()

        return QueryExecutionResult(
            answer=answer,
            confidence=confidence,
            citations=citations,
            trace_id=trace_id,
            cached=False,
            conversation_id=conversation_id,
            reasoning_trace=None,
        )

    @staticmethod
    def _merge_unique_structured_blocks(
        existing: list[dict[str, Any]],
        incoming: dict[str, Any],
    ) -> list[dict[str, Any]]:
        incoming_type = str(incoming.get("type", "")).strip()
        incoming_id = str(incoming.get("id", "")).strip()
        if not incoming_type or not incoming_id:
            return existing
        next_blocks = list(existing)
        for index, block in enumerate(next_blocks):
            if (
                str(block.get("type", "")).strip() == incoming_type
                and str(block.get("id", "")).strip() == incoming_id
            ):
                next_blocks[index] = incoming
                return next_blocks
        next_blocks.append(incoming)
        return next_blocks

    def _build_persisted_block_payloads(
        self,
        answer: StructuredAnswerResponse | None,
    ) -> list[dict[str, Any]]:
        if answer is None:
            return []
        blocks: list[dict[str, Any]] = []
        if answer.comparison_table is not None:
            blocks.append(self.answer._build_table_payload(answer.comparison_table, index=1))
        if answer.chart is not None:
            blocks.append(self.answer._build_chart_payload(answer.chart, index=1))
        if answer.diagram is not None:
            blocks.append(self.answer._build_diagram_payload(answer.diagram, index=1))
        return blocks
