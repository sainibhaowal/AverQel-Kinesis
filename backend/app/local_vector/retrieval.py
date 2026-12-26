"""
Local retrieval service using sqlite-vec + FTS5.

Replaces PostgreSQL pgvector + TSVECTOR with pure SQLite implementation.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass, replace
from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.local_vector.models import (
    LocalDocument,
    LocalDocumentChunk,
    create_local_vector_tables,
    search_bm25_chunks,
    search_similar_chunks,
)
from app.local_vector.services import LocalEmbeddingService
from app.query.services.retrieval.query_classifier import QueryClassifier, QueryType
from app.query.services.retrieval.reranker_service import RerankerService
from app.query.services.synthesis.trace_service import TraceCollector
from app.system.services.metrics_service import QUERY_PIPELINE_DURATION_SECONDS

logger = logging.getLogger(__name__)

_STRUCTURAL_SECTION_QUERY_RE = re.compile(
    r"\b(unit|chapter|section)\s+((?:\d+(?:\.\d+)*)|(?:[ivxlcdm]+))\b",
    re.IGNORECASE,
)


@dataclass(slots=True, frozen=True)
class RetrievedChunk:
    document_id: uuid.UUID
    chunk_id: uuid.UUID
    filename: str
    content: str
    similarity_score: float
    source_type: str = "text"
    section_header: str | None = None
    page_number: int | None = None
    source_row_numbers: list[int] | None = None
    matched_row_count: int | None = None
    chunk_index: int = 0
    quality_score: float | None = None


@dataclass(slots=True, frozen=True)
class RetrievalDepthPlan:
    profile: str
    answer_top_k: int
    rerank_top_k: int
    retrieve_top_k: int


class LocalRetrievalService:
    """SQLite-local retrieval using sqlite-vec + FTS5."""

    RRF_K = 60
    HYBRID_MULTIPLIER = 2
    CLUSTER_GAP = 2
    NEIGHBOR_EXPANSION = 1
    QUALITY_BOOST_WEIGHT = 0.1
    MAX_SCORE = 1.0
    MIN_SCORE = 0.0

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.embeddings = LocalEmbeddingService(settings, db=db)
        self.reranker = RerankerService(db, settings)

        # Ensure local vector tables exist
        from app.platform.database.session import get_engine

        create_local_vector_tables(get_engine())

    def get_document_references(
        self,
        *,
        tenant_id: uuid.UUID,
        document_ids: list[uuid.UUID],
    ) -> list[RetrievedChunk]:
        """Return bibliography chunks for retrieved documents in local mode."""
        if not document_ids:
            return []

        stmt = (
            select(LocalDocumentChunk, LocalDocument.filename)
            .join(LocalDocument, LocalDocument.id == LocalDocumentChunk.document_id)
            .where(
                LocalDocumentChunk.tenant_id == tenant_id,
                LocalDocumentChunk.document_id.in_(document_ids),
                or_(
                    LocalDocumentChunk.chunk_metadata["header_1"].as_string().ilike("%referen%"),
                    LocalDocumentChunk.chunk_metadata["header_1"]
                    .as_string()
                    .ilike("%bibliograph%"),
                    LocalDocumentChunk.chunk_metadata["header_2"].as_string().ilike("%referen%"),
                    LocalDocumentChunk.chunk_metadata["header_2"]
                    .as_string()
                    .ilike("%bibliograph%"),
                ),
            )
            .order_by(LocalDocumentChunk.chunk_index.asc())
        )

        rows = self.db.execute(stmt).all()
        return [
            RetrievedChunk(
                document_id=chunk.document_id,
                chunk_id=chunk.id,
                filename=filename,
                content=chunk.content,
                similarity_score=1.0,
                source_type=chunk.chunk_metadata.get("mode", "text"),
                section_header=(
                    chunk.chunk_metadata.get("header_1") or chunk.chunk_metadata.get("header_2")
                ),
                page_number=chunk.chunk_metadata.get("page_number", (chunk.chunk_index // 4) + 1),
                chunk_index=chunk.chunk_index,
                quality_score=chunk.quality_score,
            )
            for chunk, filename in rows
        ]

    def _observe_metric(self, segment: str, start: float) -> None:
        try:
            QUERY_PIPELINE_DURATION_SECONDS.labels(segment=segment).observe(
                time.perf_counter() - start
            )
        except Exception:
            logger.debug("Failed to observe retrieval metric.", exc_info=True)

    def _rrf_combine(
        self,
        vector_results: list[RetrievedChunk],
        keyword_results: list[RetrievedChunk],
        top_k: int,
    ) -> list[RetrievedChunk]:
        scores: dict[uuid.UUID, float] = {}
        lookup: dict[uuid.UUID, RetrievedChunk] = {}

        for rank, row in enumerate(vector_results, start=1):
            scores[row.chunk_id] = scores.get(row.chunk_id, 0.0) + (1.0 / (self.RRF_K + rank))
            lookup[row.chunk_id] = row

        for rank, row in enumerate(keyword_results, start=1):
            scores[row.chunk_id] = scores.get(row.chunk_id, 0.0) + (1.0 / (self.RRF_K + rank))
            lookup.setdefault(row.chunk_id, row)

        sorted_ids = sorted(scores.keys(), key=lambda chunk_id: scores[chunk_id], reverse=True)
        max_rrf = (1.0 / (self.RRF_K + 1)) * 2

        fused: list[RetrievedChunk] = []
        for chunk_id in sorted_ids:
            row = lookup[chunk_id]
            fused.append(
                RetrievedChunk(
                    document_id=row.document_id,
                    chunk_id=row.chunk_id,
                    filename=row.filename,
                    content=row.content,
                    similarity_score=(round(scores[chunk_id] / max_rrf, 6) if max_rrf > 0 else 0.0),
                    source_type=row.source_type,
                    section_header=row.section_header,
                    page_number=row.page_number,
                    chunk_index=row.chunk_index,
                )
            )
        from app.query.services.retrieval.retrieval_quality import cut_by_record

        return cut_by_record(fused, top_k, record_of=lambda item: item.document_id)

    def _expand_and_cluster(
        self,
        base_results: list[RetrievedChunk],
        db: Session,
    ) -> list[RetrievedChunk]:
        if not base_results:
            return []

        hits_by_doc: dict[uuid.UUID, list[RetrievedChunk]] = {}
        for row in base_results:
            hits_by_doc.setdefault(row.document_id, []).append(row)

        final_results: list[RetrievedChunk] = []
        doc_indices: dict[uuid.UUID, list[int]] = {}

        for doc_id, hits in hits_by_doc.items():
            indices: set[int] = set()
            for hit in hits:
                for offset in range(-self.NEIGHBOR_EXPANSION, self.NEIGHBOR_EXPANSION + 1):
                    if hit.chunk_index + offset >= 0:
                        indices.add(hit.chunk_index + offset)
            doc_indices[doc_id] = sorted(indices)

        # Fetch adjacent chunks from local table
        adjacent_chunks = self._get_chunks_by_indices_global(db, doc_indices)

        chunk_map: dict[tuple[uuid.UUID, int], str] = {
            (chunk.document_id, chunk.chunk_index): chunk.content for chunk in adjacent_chunks
        }

        for doc_id, hits in hits_by_doc.items():
            hits.sort(key=lambda row: row.chunk_index)
            clusters: list[list[RetrievedChunk]] = []
            current_cluster: list[RetrievedChunk] = []

            for hit in hits:
                if not current_cluster:
                    current_cluster.append(hit)
                    continue

                if hit.chunk_index <= current_cluster[-1].chunk_index + self.CLUSTER_GAP:
                    current_cluster.append(hit)
                else:
                    clusters.append(current_cluster)
                    current_cluster = [hit]

            if current_cluster:
                clusters.append(current_cluster)

            for cluster in clusters:
                min_idx = cluster[0].chunk_index
                max_idx = cluster[-1].chunk_index

                merged_content: list[str] = []
                for idx in range(
                    min_idx - self.NEIGHBOR_EXPANSION,
                    max_idx + self.NEIGHBOR_EXPANSION + 1,
                ):
                    content = chunk_map.get((doc_id, idx))
                    if content:
                        merged_content.append(content)

                best_hit = max(cluster, key=lambda row: row.similarity_score)
                final_results.append(
                    RetrievedChunk(
                        document_id=doc_id,
                        chunk_id=best_hit.chunk_id,
                        filename=best_hit.filename,
                        content="\n\n".join(merged_content),
                        similarity_score=round(
                            max(
                                self.MIN_SCORE,
                                min(best_hit.similarity_score, self.MAX_SCORE),
                            ),
                            6,
                        ),
                        source_type=best_hit.source_type,
                        section_header=best_hit.section_header,
                        page_number=best_hit.page_number,
                        chunk_index=best_hit.chunk_index,
                    )
                )

        final_results.sort(key=lambda row: row.similarity_score, reverse=True)
        return final_results

    def _apply_quality_boost(
        self,
        results: list[RetrievedChunk],
    ) -> list[RetrievedChunk]:
        boosted_results: list[RetrievedChunk] = []
        for row in results:
            quality_score = row.quality_score
            if quality_score is None:
                boosted_results.append(row)
                continue

            boosted = row.similarity_score + (float(quality_score) * self.QUALITY_BOOST_WEIGHT)
            boosted_results.append(
                replace(
                    row,
                    similarity_score=max(self.MIN_SCORE, min(boosted, self.MAX_SCORE)),
                )
            )
        return boosted_results

    @staticmethod
    def _extract_structural_section_terms(query: str) -> list[str]:
        normalized_terms: list[str] = []
        seen: set[str] = set()
        for match in _STRUCTURAL_SECTION_QUERY_RE.finditer(query):
            label = match.group(1).lower()
            value = match.group(2).lower()
            term = f"{label} {value}"
            if term in seen:
                continue
            seen.add(term)
            normalized_terms.append(term)
        return normalized_terms

    def _retrieve_structural_section_hits(
        self,
        *,
        db: Session,
        document_ids: list[uuid.UUID],
        query: str,
        top_k: int,
    ) -> list[RetrievedChunk]:
        section_terms = self._extract_structural_section_terms(query)
        if not section_terms or not document_ids:
            return []

        exact_hits: list[RetrievedChunk] = []
        seen_chunk_ids: set[uuid.UUID] = set()
        per_term_limit = max(top_k, 8)

        for term in section_terms:
            for hit in self._search_document_text_local(
                db, document_ids=document_ids, query=term, limit=per_term_limit
            ):
                if hit.chunk_id in seen_chunk_ids:
                    continue
                seen_chunk_ids.add(hit.chunk_id)
                exact_hits.append(hit)

        if not exact_hits:
            return []

        exact_hits.sort(key=lambda row: (row.document_id, row.chunk_index))
        return self._expand_and_cluster(exact_hits[: max(top_k, len(section_terms))], db)

    @staticmethod
    def _validate_search_mode(search_mode: str) -> str:
        allowed = {"semantic", "keyword", "hybrid"}
        normalized = search_mode.strip().lower()
        if normalized not in allowed:
            raise ValueError(f"search_mode must be one of {sorted(allowed)}")
        return normalized

    def _build_depth_plan(
        self,
        *,
        query: str,
        requested_top_k: int,
        search_mode: str,
        document_scope_count: int,
    ) -> RetrievalDepthPlan:
        query_type = QueryClassifier.classify(query)
        max_limit = self.settings.query_top_k_max

        if query_type in {QueryType.COMPARISON, QueryType.SYNTHESIS}:
            profile = "broad_synthesis"
            answer_top_k = 10
            rerank_top_k = 18
            retrieve_top_k = 25
        elif query_type in {QueryType.SUMMARIZATION, QueryType.EXPLORATORY}:
            profile = "exploratory"
            answer_top_k = 8
            rerank_top_k = 16
            retrieve_top_k = 24
        elif query_type == QueryType.VERIFICATION:
            profile = "verification"
            answer_top_k = 6
            rerank_top_k = 12
            retrieve_top_k = 18
        else:
            profile = "factual"
            answer_top_k = 6
            rerank_top_k = 12
            retrieve_top_k = 16

        if document_scope_count <= 1:
            answer_top_k = max(5, answer_top_k - 1)
            rerank_top_k = max(answer_top_k + 3, rerank_top_k - 2)
            retrieve_top_k = max(rerank_top_k + 2, retrieve_top_k - 4)
            profile = f"{profile}_single_document"
        elif document_scope_count >= 10:
            rerank_top_k = min(max_limit, rerank_top_k + 2)
            retrieve_top_k = min(max_limit, retrieve_top_k + 1)
            profile = f"{profile}_wide_scope"

        if search_mode == "keyword":
            answer_top_k = max(5, answer_top_k - 1)
            rerank_top_k = max(answer_top_k + 2, rerank_top_k - 2)
            retrieve_top_k = max(rerank_top_k + 2, retrieve_top_k - 2)
            profile = f"{profile}_keyword"
        elif search_mode == "semantic":
            rerank_top_k = min(max_limit, rerank_top_k + 1)
            retrieve_top_k = min(max_limit, retrieve_top_k + 1)
            profile = f"{profile}_semantic"

        answer_top_k = min(max_limit, max(self.settings.reranking_top_k_answer, answer_top_k))
        rerank_top_k = min(
            max_limit,
            max(answer_top_k, self.settings.reranking_top_k_rerank, rerank_top_k),
        )
        retrieve_top_k = min(
            max_limit,
            max(rerank_top_k, self.settings.reranking_top_k_retrieve, retrieve_top_k),
        )

        # Cap by requested_top_k if provided
        if requested_top_k > 0:
            answer_top_k = min(answer_top_k, requested_top_k)
            rerank_top_k = min(rerank_top_k, max(requested_top_k, answer_top_k))
            retrieve_top_k = min(retrieve_top_k, max(requested_top_k, rerank_top_k))

        return RetrievalDepthPlan(
            profile=profile,
            answer_top_k=answer_top_k,
            rerank_top_k=rerank_top_k,
            retrieve_top_k=retrieve_top_k,
        )

    def _get_accessible_document_ids(
        self, tenant_id: uuid.UUID, user_id: uuid.UUID | None = None
    ) -> list[uuid.UUID]:
        """Get non-deleted, non-quarantined document IDs for the authenticated tenant."""
        del user_id
        from app.documents.models.document import Document

        stmt = select(Document.id).where(
            Document.tenant_id == tenant_id,
            Document.is_deleted.is_(False),
            Document.quarantined.is_(False),
        )
        return [row[0] for row in self.db.execute(stmt).all()]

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
        normalized_search_mode = self._validate_search_mode(search_mode)

        # Get accessible documents
        accessible_docs = self._get_accessible_document_ids(tenant_id, user_id)

        if document_ids is not None:
            final_doc_ids = list(set(document_ids) & set(accessible_docs))
            if not final_doc_ids and document_ids:
                return []
        else:
            final_doc_ids = list(accessible_docs)
            if not final_doc_ids:
                return []

        depth_plan = self._build_depth_plan(
            query=query,
            requested_top_k=top_k,
            search_mode=normalized_search_mode,
            document_scope_count=len(final_doc_ids),
        )
        answer_top_k = depth_plan.answer_top_k
        rerank_top_k = depth_plan.rerank_top_k
        retrieve_top_k = depth_plan.retrieve_top_k

        if trace is not None:
            trace.set_metadata(
                retrieval_depth_mode="adaptive",
                retrieval_depth_profile=depth_plan.profile,
                requested_top_k=top_k,
                effective_answer_top_k=answer_top_k,
                effective_rerank_top_k=rerank_top_k,
                effective_retrieve_top_k=retrieve_top_k,
                document_scope_count=len(final_doc_ids),
            )

        # Structural section match
        structural_hits = self._retrieve_structural_section_hits(
            db=self.db,
            document_ids=final_doc_ids,
            query=query,
            top_k=answer_top_k,
        )
        if structural_hits:
            if trace is not None:
                trace.record_retrieval(
                    searched=len(structural_hits),
                    evaluated=len(structural_hits),
                    selected=len(structural_hits),
                    rejected=0,
                    strategy="structural_section_match",
                )
                trace.set_metadata(
                    reranking_applied=False,
                    reranker_reason="structural_section_match_bypass",
                )
            return structural_hits[:answer_top_k]

        # Semantic + Keyword search
        vector_results: list[RetrievedChunk] = []
        keyword_results: list[RetrievedChunk] = []

        if normalized_search_mode in {"semantic", "hybrid"}:
            embed_start = time.perf_counter()
            try:
                query_embedding = self.embeddings.embed_many(
                    [query], tenant_id=tenant_id, input_type="query"
                )[0]
            except TypeError as exc:
                if "tenant_id" not in str(exc):
                    raise
                query_embedding = self.embeddings.embed_many([query])[0]
            self._observe_metric("embed_query", embed_start)

            semantic_start = time.perf_counter()
            from app.platform.database.session import get_engine

            engine = get_engine()

            raw_vector_results = search_similar_chunks(
                engine,
                query_embedding,
                top_k=retrieve_top_k
                * (self.HYBRID_MULTIPLIER if normalized_search_mode == "hybrid" else 1),
                tenant_id=tenant_id,
                document_ids=final_doc_ids,
            )
            self._observe_metric("semantic_search", semantic_start)

            vector_results = [
                RetrievedChunk(
                    document_id=uuid.UUID(row["document_id"]),
                    chunk_id=uuid.UUID(row["chunk_id"]),
                    filename=row["filename"],
                    content=row["content"],
                    similarity_score=round(1.0 / (1.0 + max(float(row["distance"]), 0.0)), 6),
                    source_type=row["chunk_metadata"].get("mode", "text"),
                    section_header=row["chunk_metadata"].get("header_1")
                    or row["chunk_metadata"].get("header_2"),
                    page_number=row["chunk_metadata"].get(
                        "page_number", (row["chunk_index"] // 4) + 1
                    ),
                    chunk_index=row["chunk_index"],
                )
                for row in raw_vector_results
            ]

            vector_results = self._apply_quality_boost(vector_results)
            vector_results.sort(key=lambda row: row.similarity_score, reverse=True)

            if normalized_search_mode == "semantic":
                rerank_result = self.reranker.rerank_chunks(
                    tenant_id=tenant_id,
                    workspace_id=None,
                    actor_user_id=user_id,
                    query=query,
                    chunks=vector_results[:rerank_top_k],
                    top_n=answer_top_k,
                )
                expanded = self._expand_and_cluster(rerank_result.chunks, self.db)
                if trace is not None:
                    trace.record_retrieval(
                        searched=len(vector_results),
                        evaluated=len(vector_results),
                        selected=len(expanded),
                        rejected=max(0, len(vector_results) - len(expanded)),
                        strategy=normalized_search_mode,
                    )
                    trace.set_metadata(
                        reranking_applied=rerank_result.metadata.applied,
                        reranker_provider=rerank_result.metadata.provider,
                        reranker_model=rerank_result.metadata.model,
                        reranker_latency_ms=rerank_result.metadata.latency_ms,
                        reranker_candidate_count=rerank_result.metadata.candidate_count,
                        reranker_selected_count=rerank_result.metadata.selected_count,
                        reranker_failure_reason=rerank_result.metadata.failure_reason,
                    )
                if rerank_result.metadata.failure_reason:
                    from app.query.services.retrieval.retrieval_quality import note_degraded_search

                    note_degraded_search(f"reranker:{rerank_result.metadata.failure_reason}")
                return expanded

        if normalized_search_mode in {"keyword", "hybrid"}:
            keyword_start = time.perf_counter()
            from app.platform.database.session import get_engine

            engine = get_engine()

            raw_keyword_results = search_bm25_chunks(
                engine,
                query,
                top_k=retrieve_top_k
                * (self.HYBRID_MULTIPLIER if normalized_search_mode == "hybrid" else 1),
                tenant_id=tenant_id,
                document_ids=final_doc_ids,
            )
            self._observe_metric("keyword_search", keyword_start)

            keyword_results = [
                RetrievedChunk(
                    document_id=uuid.UUID(row["document_id"]),
                    chunk_id=uuid.UUID(row["chunk_id"]),
                    filename=row["filename"],
                    content=row["content"],
                    similarity_score=float(row["rank_score"]),
                    source_type=row["chunk_metadata"].get("mode", "text"),
                    section_header=row["chunk_metadata"].get("header_1")
                    or row["chunk_metadata"].get("header_2"),
                    page_number=row["chunk_metadata"].get(
                        "page_number", (row["chunk_index"] // 4) + 1
                    ),
                    chunk_index=row["chunk_index"],
                )
                for row in raw_keyword_results
            ]

            keyword_results = self._apply_quality_boost(keyword_results)
            keyword_results.sort(key=lambda row: row.similarity_score, reverse=True)

            if normalized_search_mode == "keyword":
                rerank_result = self.reranker.rerank_chunks(
                    tenant_id=tenant_id,
                    workspace_id=None,
                    actor_user_id=user_id,
                    query=query,
                    chunks=keyword_results[:rerank_top_k],
                    top_n=answer_top_k,
                )
                expanded = self._expand_and_cluster(rerank_result.chunks, self.db)
                if trace is not None:
                    trace.record_retrieval(
                        searched=len(keyword_results),
                        evaluated=len(keyword_results),
                        selected=len(expanded),
                        rejected=max(0, len(keyword_results) - len(expanded)),
                        strategy=normalized_search_mode,
                    )
                    trace.set_metadata(
                        reranking_applied=rerank_result.metadata.applied,
                        reranker_provider=rerank_result.metadata.provider,
                        reranker_model=rerank_result.metadata.model,
                        reranker_latency_ms=rerank_result.metadata.latency_ms,
                        reranker_candidate_count=rerank_result.metadata.candidate_count,
                        reranker_selected_count=rerank_result.metadata.selected_count,
                        reranker_failure_reason=rerank_result.metadata.failure_reason,
                    )
                if rerank_result.metadata.failure_reason:
                    from app.query.services.retrieval.retrieval_quality import note_degraded_search

                    note_degraded_search(f"reranker:{rerank_result.metadata.failure_reason}")
                return expanded

        # Hybrid: RRF combine
        fused = self._rrf_combine(
            vector_results,
            keyword_results,
            top_k=retrieve_top_k,
        )
        rerank_result = self.reranker.rerank_chunks(
            tenant_id=tenant_id,
            workspace_id=None,
            actor_user_id=user_id,
            query=query,
            chunks=fused[:rerank_top_k],
            top_n=answer_top_k,
        )
        expanded = self._expand_and_cluster(rerank_result.chunks, self.db)

        if trace is not None:
            total_raw = len(vector_results) + len(keyword_results)
            trace.record_retrieval(
                searched=total_raw,
                evaluated=total_raw,
                selected=len(expanded),
                rejected=max(0, total_raw - len(expanded)),
                strategy=normalized_search_mode,
            )
            trace.set_metadata(
                reranking_applied=rerank_result.metadata.applied,
                reranker_provider=rerank_result.metadata.provider,
                reranker_model=rerank_result.metadata.model,
                reranker_latency_ms=rerank_result.metadata.latency_ms,
                reranker_candidate_count=rerank_result.metadata.candidate_count,
                reranker_selected_count=rerank_result.metadata.selected_count,
                reranker_failure_reason=rerank_result.metadata.failure_reason,
            )

        return expanded

    def _get_chunks_by_indices_global(
        self,
        db: Session,
        document_indices: dict[uuid.UUID, list[int]],
    ) -> list[LocalDocumentChunk]:
        if not document_indices:
            return []

        conditions = []
        for doc_id, indices in document_indices.items():
            if not indices:
                continue
            conditions.append(
                and_(
                    LocalDocumentChunk.document_id == doc_id,
                    LocalDocumentChunk.chunk_index.in_(indices),
                )
            )
        if not conditions:
            return []

        stmt = select(LocalDocumentChunk).where(and_(*conditions))
        rows = db.scalars(stmt).all()
        return list(rows)

    def _search_document_text_local(
        self,
        db: Session,
        *,
        document_ids: list[uuid.UUID],
        query: str,
        limit: int = 25,
    ) -> list[RetrievedChunk]:
        normalized_query = query.strip()
        if not document_ids or not normalized_query:
            return []

        stmt = (
            select(LocalDocumentChunk, LocalDocument.filename)
            .join(LocalDocument, LocalDocument.id == LocalDocumentChunk.document_id)
            .where(
                LocalDocumentChunk.document_id.in_(document_ids),
                LocalDocumentChunk.content.like(f"%{normalized_query}%"),
            )
            .order_by(LocalDocumentChunk.document_id.asc(), LocalDocumentChunk.chunk_index.asc())
            .limit(limit)
        )

        rows = db.execute(stmt).all()

        results: list[RetrievedChunk] = []
        for chunk, filename in rows:
            metadata = chunk.chunk_metadata or {}
            results.append(
                RetrievedChunk(
                    document_id=chunk.document_id,
                    chunk_id=chunk.id,
                    filename=filename,
                    content=chunk.content,
                    similarity_score=1.0,
                    source_type=metadata.get("mode", "text"),
                    section_header=metadata.get("header_1") or metadata.get("header_2"),
                    page_number=metadata.get("page_number", (chunk.chunk_index // 4) + 1),
                    chunk_index=chunk.chunk_index,
                )
            )
        return results
