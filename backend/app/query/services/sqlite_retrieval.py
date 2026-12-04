"""Query retrieval directly from the canonical SQLite document tables."""

from __future__ import annotations

import json
import math
import re
import time
import uuid
from collections import Counter
from datetime import datetime
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.documents.models.chunk_embedding import ChunkEmbedding
from app.documents.models.document import Document
from app.documents.models.document_chunk import DocumentChunk
from app.documents.repositories.chunks import ChunksRepository, RetrievedChunkRow
from app.documents.repositories.documents import DocumentsRepository
from app.local_vector.services import LocalEmbeddingService, LocalRerankerService
from app.query.services.retrieval_service import RetrievalService, RetrievedChunk
from app.query.services.trace_service import TraceCollector
from app.system.services.metrics_service import observe_db_query

_TOKEN_RE = re.compile(r"[\w]+", re.UNICODE)


class SQLiteQueryRetrievalService(RetrievalService):
    """Use canonical chunks and embeddings; local vector tables are not authoritative."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.embeddings: Any = LocalEmbeddingService(settings, db=db)
        self.reranker: Any = LocalRerankerService(db, settings)
        self.chunks = ChunksRepository(db)
        self.documents = DocumentsRepository(db)

    @staticmethod
    def _vector(value: Any) -> list[float]:
        tolist = getattr(value, "tolist", None)
        if not isinstance(value, list | tuple) and callable(tolist):
            value = tolist()
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except (TypeError, ValueError):
                return []
        if not isinstance(value, list | tuple):
            return []
        try:
            return [float(item) for item in value]
        except (TypeError, ValueError):
            return []

    @staticmethod
    def _cosine_similarity(left: list[float], right: list[float]) -> float:
        if not left or len(left) != len(right):
            return 0.0
        dot = sum(a * b for a, b in zip(left, right, strict=True))
        norm_left = math.sqrt(sum(value * value for value in left))
        norm_right = math.sqrt(sum(value * value for value in right))
        if norm_left == 0.0 or norm_right == 0.0:
            return 0.0
        return max(0.0, min(1.0, dot / (norm_left * norm_right)))

    @staticmethod
    def _metadata(chunk: DocumentChunk) -> dict[str, Any]:
        return chunk.chunk_metadata

    @staticmethod
    def _bm25_scores(query: str, texts: list[str]) -> list[float]:
        terms = list(dict.fromkeys(token.lower() for token in _TOKEN_RE.findall(query)))
        if not terms or not texts:
            return [0.0] * len(texts)

        tokenized = [Counter(token.lower() for token in _TOKEN_RE.findall(text)) for text in texts]
        document_frequency = {
            term: sum(1 for counts in tokenized if counts.get(term, 0) > 0) for term in terms
        }
        average_length = max(1.0, sum(sum(counts.values()) for counts in tokenized) / len(texts))
        total = len(texts)
        scores: list[float] = []
        for counts in tokenized:
            length = sum(counts.values())
            score = 0.0
            for term in terms:
                frequency = counts.get(term, 0)
                if frequency == 0:
                    continue
                df = document_frequency[term]
                inverse_frequency = math.log1p((total - df + 0.5) / (df + 0.5))
                denominator = frequency + 1.2 * (0.25 + 0.75 * length / average_length)
                score += inverse_frequency * (frequency * 2.2) / denominator
            scores.append(score / (1.0 + score))
        return scores

    def retrieve(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        query: str,
        top_k: int,
        document_ids: list[uuid.UUID] | None,
        created_at_from: datetime | None,
        created_at_to: datetime | None,
        source_types: list[str] | None,
        min_extraction_coverage: float | None,
        max_extraction_coverage: float | None,
        search_mode: str = "hybrid",
        trace: TraceCollector | None = None,
    ) -> list[RetrievedChunk]:
        mode = self._validate_search_mode(search_mode)
        accessible_ids = self.documents.get_accessible_document_ids(
            tenant_id=tenant_id,
            user_id=user_id,
        )
        scoped_ids = (
            accessible_ids if document_ids is None else accessible_ids.intersection(document_ids)
        )
        if not scoped_ids:
            if trace is not None:
                trace.record_retrieval(searched=0, evaluated=0, selected=0, strategy=mode)
            return []

        depth_plan = self._build_depth_plan(
            query=query,
            requested_top_k=top_k,
            search_mode=mode,
            document_scope_count=len(scoped_ids),
        )
        stmt = (
            select(DocumentChunk, Document.filename, ChunkEmbedding.embedding)
            .join(
                Document,
                and_(
                    Document.id == DocumentChunk.document_id,
                    Document.tenant_id == tenant_id,
                    Document.is_deleted.is_(False),
                    Document.quarantined.is_(False),
                ),
            )
            .outerjoin(
                ChunkEmbedding,
                and_(
                    ChunkEmbedding.chunk_id == DocumentChunk.id,
                    ChunkEmbedding.tenant_id == tenant_id,
                    ChunkEmbedding.document_id == DocumentChunk.document_id,
                ),
            )
            .where(
                DocumentChunk.tenant_id == tenant_id,
                DocumentChunk.document_id.in_(scoped_ids),
            )
            .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
        )
        if created_at_from is not None:
            stmt = stmt.where(Document.created_at >= created_at_from)
        if created_at_to is not None:
            stmt = stmt.where(Document.created_at <= created_at_to)
        if min_extraction_coverage is not None:
            stmt = stmt.where(Document.extraction_coverage_score >= min_extraction_coverage)
        if max_extraction_coverage is not None:
            stmt = stmt.where(Document.extraction_coverage_score <= max_extraction_coverage)

        started = time.perf_counter()
        with observe_db_query("query.sqlite_canonical_retrieval"):
            rows = self.db.execute(stmt).all()
        self._observe_metric("canonical_chunk_load", started)

        candidates: list[tuple[DocumentChunk, str, list[float], dict[str, Any]]] = []
        allowed_types = {item.casefold() for item in source_types or []}
        for chunk, filename, raw_embedding in rows:
            metadata = self._metadata(chunk)
            source_type = str(metadata.get("mode", "text"))
            if allowed_types and source_type.casefold() not in allowed_types:
                continue
            candidates.append((chunk, filename, self._vector(raw_embedding), metadata))

        if not candidates:
            if trace is not None:
                trace.record_retrieval(searched=0, evaluated=0, selected=0, strategy=mode)
            return []

        search_limit = depth_plan.retrieve_top_k * (
            self.HYBRID_MULTIPLIER if mode == "hybrid" else 1
        )
        vector_rows: list[RetrievedChunkRow] = []
        keyword_rows: list[RetrievedChunkRow] = []

        if mode in {"semantic", "hybrid"}:
            embed_started = time.perf_counter()
            query_vector = self.embeddings.embed_many(
                [query], tenant_id=tenant_id, input_type="query"
            )[0]
            self._observe_metric("embed_query", embed_started)
            semantic: list[RetrievedChunkRow] = []
            for chunk, filename, embedding, metadata in candidates:
                if not embedding:
                    continue
                score = self._cosine_similarity(query_vector, embedding)
                semantic.append(self._to_row(chunk, filename, metadata, score))
            vector_rows = sorted(semantic, key=lambda row: row.similarity_score, reverse=True)[
                :search_limit
            ]

        if mode in {"keyword", "hybrid"}:
            lexical_scores = self._bm25_scores(query, [item[0].content for item in candidates])
            lexical = [
                self._to_row(chunk, filename, metadata, score)
                for (chunk, filename, _embedding, metadata), score in zip(
                    candidates, lexical_scores, strict=True
                )
                if score > 0.0
            ]
            keyword_rows = sorted(lexical, key=lambda row: row.similarity_score, reverse=True)[
                :search_limit
            ]

        if mode == "semantic":
            ranked = vector_rows
        elif mode == "keyword":
            ranked = keyword_rows
        else:
            ranked = self._rrf_combine(vector_rows, keyword_rows, depth_plan.retrieve_top_k)

        self._apply_quality_boost(ranked)
        ranked.sort(key=lambda row: row.similarity_score, reverse=True)
        rerank = self.reranker.rerank_chunks(
            tenant_id=tenant_id,
            workspace_id=None,
            actor_user_id=user_id,
            query=query,
            chunks=ranked[: depth_plan.rerank_top_k],
            top_n=depth_plan.answer_top_k,
        )
        expanded = self._expand_and_cluster(rerank.chunks)
        if trace is not None:
            total = len(vector_rows) + len(keyword_rows)
            trace.record_retrieval(
                searched=total,
                evaluated=len(candidates),
                selected=len(expanded),
                rejected=max(0, len(candidates) - len(expanded)),
                strategy=mode,
            )
            trace.set_metadata(
                retrieval_source="canonical_sqlite_tables",
                document_scope_count=len(scoped_ids),
                reranking_applied=rerank.metadata.applied,
                reranker_provider=rerank.metadata.provider,
                reranker_model=rerank.metadata.model,
                reranker_failure_reason=rerank.metadata.failure_reason,
            )
        return expanded

    @staticmethod
    def _to_row(
        chunk: DocumentChunk,
        filename: str,
        metadata: dict[str, Any],
        score: float,
    ) -> RetrievedChunkRow:
        return RetrievedChunkRow(
            document_id=chunk.document_id,
            chunk_id=chunk.id,
            filename=filename,
            content=chunk.content,
            similarity_score=score,
            source_type=str(metadata.get("mode", "text")),
            chunk_index=chunk.chunk_index,
            section_header=metadata.get("header_1") or metadata.get("header_2"),
            page_number=metadata.get("page_number", (chunk.chunk_index // 4) + 1),
            quality_score=chunk.quality_score,
        )

    def get_document_references(
        self,
        *,
        tenant_id: uuid.UUID,
        document_ids: list[uuid.UUID],
    ) -> list[RetrievedChunk]:
        if not document_ids:
            return []
        stmt = (
            select(DocumentChunk, Document.filename)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                Document.tenant_id == tenant_id,
                Document.is_deleted.is_(False),
                Document.quarantined.is_(False),
                DocumentChunk.tenant_id == tenant_id,
                DocumentChunk.document_id.in_(document_ids),
            )
            .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
        )
        rows = self.db.execute(stmt).all()
        references: list[RetrievedChunk] = []
        for chunk, filename in rows:
            metadata = self._metadata(chunk)
            heading = " ".join(
                str(metadata.get(key, "")) for key in ("header_1", "header_2")
            ).casefold()
            if "referen" not in heading and "bibliograph" not in heading:
                continue
            references.append(
                RetrievedChunk(
                    document_id=chunk.document_id,
                    chunk_id=chunk.id,
                    filename=filename,
                    content=chunk.content,
                    similarity_score=1.0,
                    source_type=str(metadata.get("mode", "text")),
                    section_header=metadata.get("header_1") or metadata.get("header_2"),
                    page_number=metadata.get("page_number", (chunk.chunk_index // 4) + 1),
                )
            )
        return references
