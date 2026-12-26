"""Query retrieval directly from the canonical SQLite document tables."""

from __future__ import annotations

import json
import logging
import math
import re
import time
import uuid
from collections import Counter
from datetime import datetime
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.documents.models.chunk_embedding import ChunkEmbedding
from app.documents.models.document import Document
from app.documents.models.document_chunk import DocumentChunk
from app.documents.repositories.chunks import ChunksRepository, RetrievedChunkRow
from app.documents.repositories.documents import DocumentsRepository
from app.local_vector.services import LocalEmbeddingService
from app.query.services.indexing.edge_vector_index import CanonicalEdgeVectorIndex
from app.query.services.indexing.sqlite_vector_index import CanonicalSQLiteVectorIndex
from app.query.services.retrieval.reranker_service import RerankerService
from app.query.services.retrieval.retrieval_service import RetrievalService, RetrievedChunk
from app.query.services.synthesis.trace_service import TraceCollector
from app.system.services.metrics_service import observe_db_query

_TOKEN_RE = re.compile(r"[\w]+", re.UNICODE)
logger = logging.getLogger(__name__)


class SQLiteQueryRetrievalService(RetrievalService):
    """Use canonical chunks and embeddings; local vector tables are not authoritative."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.embeddings: Any = LocalEmbeddingService(settings, db=db)
        self.reranker: Any = RerankerService(db, settings)
        self.chunks = ChunksRepository(db)
        self.documents = DocumentsRepository(db)
        self._query_fts_available: bool | None = None

    def _ensure_query_fts_index(self) -> bool:
        """Create and maintain a rebuildable FTS5 index over canonical chunks."""

        if self._query_fts_available is not None:
            return self._query_fts_available
        if self.db.get_bind().dialect.name != "sqlite":
            self._query_fts_available = False
            return False
        try:
            connection = self.db.connection()
            exists = (
                connection.execute(
                    sql_text(
                        "SELECT 1 FROM sqlite_master WHERE type='table' "
                        "AND name='query_document_chunks_fts'"
                    )
                ).first()
                is not None
            )
            connection.execute(
                sql_text(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS query_document_chunks_fts USING fts5("
                    "content, content='document_chunks', content_rowid='rowid', "
                    "tokenize='porter unicode61')"
                )
            )
            connection.execute(
                sql_text(
                    "CREATE TABLE IF NOT EXISTS query_search_index_metadata ("
                    "name TEXT PRIMARY KEY, version INTEGER NOT NULL)"
                )
            )
            connection.execute(
                sql_text(
                    "CREATE TRIGGER IF NOT EXISTS query_document_chunks_fts_ai "
                    "AFTER INSERT ON document_chunks BEGIN "
                    "INSERT INTO query_document_chunks_fts(rowid, content) "
                    "VALUES (new.rowid, new.content); END"
                )
            )
            connection.execute(
                sql_text(
                    "CREATE TRIGGER IF NOT EXISTS query_document_chunks_fts_ad "
                    "AFTER DELETE ON document_chunks BEGIN "
                    "INSERT INTO query_document_chunks_fts(query_document_chunks_fts, rowid, content) "
                    "VALUES ('delete', old.rowid, old.content); END"
                )
            )
            connection.execute(
                sql_text(
                    "CREATE TRIGGER IF NOT EXISTS query_document_chunks_fts_au "
                    "AFTER UPDATE OF content ON document_chunks BEGIN "
                    "INSERT INTO query_document_chunks_fts(query_document_chunks_fts, rowid, content) "
                    "VALUES ('delete', old.rowid, old.content); "
                    "INSERT INTO query_document_chunks_fts(rowid, content) "
                    "VALUES (new.rowid, new.content); END"
                )
            )
            indexed_version = connection.execute(
                sql_text(
                    "SELECT version FROM query_search_index_metadata "
                    "WHERE name='canonical_document_chunks_fts'"
                )
            ).scalar_one_or_none()
            if not exists or indexed_version != 1:
                connection.execute(
                    sql_text(
                        "INSERT INTO query_document_chunks_fts(query_document_chunks_fts) "
                        "VALUES ('rebuild')"
                    )
                )
                connection.execute(
                    sql_text(
                        "INSERT INTO query_search_index_metadata(name, version) "
                        "VALUES ('canonical_document_chunks_fts', 1) "
                        "ON CONFLICT(name) DO UPDATE SET version=excluded.version"
                    )
                )
            self._query_fts_available = True
        except Exception as exc:  # noqa: BLE001
            # FTS5 is an optimization. Keep the existing exact lexical fallback
            # available on SQLite builds that do not provide the FTS5 module.
            logger.warning(
                "Canonical Query FTS5 index is unavailable; using exact fallback: %s", exc
            )
            self._query_fts_available = False
        return self._query_fts_available

    def _search_bm25_index(
        self,
        *,
        query: str,
        top_k: int,
        tenant_id: uuid.UUID,
        document_ids: set[uuid.UUID],
        created_at_from: datetime | None,
        created_at_to: datetime | None,
        source_types: list[str] | None,
        min_extraction_coverage: float | None,
        max_extraction_coverage: float | None,
    ) -> list[RetrievedChunkRow] | None:
        """Rank only FTS matches while retaining the canonical authorization filters."""

        if not self._ensure_query_fts_index():
            return None
        terms = list(dict.fromkeys(token for token in _TOKEN_RE.findall(query)))
        if not terms:
            return []
        match_query = " OR ".join(f'"{term.replace(chr(34), chr(34) * 2)}"' for term in terms)
        params: dict[str, Any] = {
            "query": match_query,
            "tenant_id": tenant_id.hex,
            "top_k": max(1, top_k),
        }
        document_params = []
        for index, document_id in enumerate(sorted(document_ids, key=str)):
            key = f"document_id_{index}"
            document_params.append(f":{key}")
            params[key] = document_id.hex
        conditions = [
            "dc.tenant_id = :tenant_id",
            "d.tenant_id = :tenant_id",
            "d.is_deleted = 0",
            "d.quarantined = 0",
            f"dc.document_id IN ({', '.join(document_params)})",
        ]
        if created_at_from is not None:
            conditions.append("d.created_at >= :created_at_from")
            params["created_at_from"] = created_at_from.replace(tzinfo=None).isoformat(sep=" ")
        if created_at_to is not None:
            conditions.append("d.created_at <= :created_at_to")
            params["created_at_to"] = created_at_to.replace(tzinfo=None).isoformat(sep=" ")
        if min_extraction_coverage is not None:
            conditions.append("d.extraction_coverage_score >= :min_extraction_coverage")
            params["min_extraction_coverage"] = min_extraction_coverage
        if max_extraction_coverage is not None:
            conditions.append("d.extraction_coverage_score <= :max_extraction_coverage")
            params["max_extraction_coverage"] = max_extraction_coverage
        if source_types:
            source_params = []
            for index, source_type in enumerate(source_types):
                key = f"source_type_{index}"
                source_params.append(f":{key}")
                params[key] = source_type.casefold()
            conditions.append(
                "lower(json_extract(dc.metadata, '$.mode')) IN (" + ", ".join(source_params) + ")"
            )
        statement = sql_text(
            "SELECT dc.id, dc.document_id, dc.content, dc.metadata, dc.chunk_index, "
            "dc.quality_score, d.filename, bm25(query_document_chunks_fts) AS rank_score "
            "FROM query_document_chunks_fts "
            "JOIN document_chunks dc ON dc.rowid=query_document_chunks_fts.rowid "
            "JOIN documents d ON d.id=dc.document_id "
            "WHERE query_document_chunks_fts MATCH :query AND "
            + " AND ".join(conditions)
            + " ORDER BY rank_score ASC LIMIT :top_k"
        )
        rows = self.db.execute(statement, params).mappings().all()
        result: list[RetrievedChunkRow] = []
        for index, row in enumerate(rows):
            raw_metadata = row["metadata"]
            if isinstance(raw_metadata, str):
                try:
                    raw_metadata = json.loads(raw_metadata)
                except (TypeError, ValueError):
                    raw_metadata = {}
            metadata = raw_metadata if isinstance(raw_metadata, dict) else {}
            chunk_index = int(row["chunk_index"] or 0)
            result.append(
                RetrievedChunkRow(
                    document_id=uuid.UUID(str(row["document_id"])),
                    chunk_id=uuid.UUID(str(row["id"])),
                    filename=str(row["filename"]),
                    content=str(row["content"]),
                    similarity_score=1.0 - (index / (len(rows) + 1)),
                    source_type=str(metadata.get("mode", "text")),
                    chunk_index=chunk_index,
                    section_header=metadata.get("header_1") or metadata.get("header_2"),
                    page_number=metadata.get("page_number", (chunk_index // 4) + 1),
                    quality_score=(
                        float(row["quality_score"]) if row["quality_score"] is not None else None
                    ),
                )
            )
        return result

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
    def _embedding_matches_model(
        provider: str,
        model: str,
        *,
        active_provider: str,
        active_model: str,
    ) -> bool:
        return bool(provider and model) and (provider == active_provider and model == active_model)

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
    def _uuid_batches(values: set[uuid.UUID], size: int = 300) -> list[list[uuid.UUID]]:
        ordered = sorted(values, key=str)
        return [ordered[index : index + size] for index in range(0, len(ordered), size)]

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
        search_limit = depth_plan.retrieve_top_k * (
            self.HYBRID_MULTIPLIER if mode == "hybrid" else 1
        )
        indexed_keyword_rows = (
            self._search_bm25_index(
                query=query,
                top_k=search_limit,
                tenant_id=tenant_id,
                document_ids=scoped_ids,
                created_at_from=created_at_from,
                created_at_to=created_at_to,
                source_types=source_types,
                min_extraction_coverage=min_extraction_coverage,
                max_extraction_coverage=max_extraction_coverage,
            )
            if mode in {"keyword", "hybrid"}
            else None
        )
        stmt = (
            select(
                DocumentChunk,
                Document.filename,
                ChunkEmbedding.embedding,
                ChunkEmbedding.provider,
                ChunkEmbedding.model,
            )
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

        allowed_types = {item.casefold() for item in source_types or []}
        vector_rows: list[RetrievedChunkRow] = []
        keyword_rows: list[RetrievedChunkRow] = list(indexed_keyword_rows or [])
        vector_search_ran = False
        semantic_fallback_to_keyword = False
        bm25_backend = "none"
        vector_search_backend = "not_run"
        query_result = None
        query_vector: list[float] = []
        active_provider = ""
        active_model = ""
        vector_index_hits: dict[uuid.UUID, float] = {}
        vector_index_used = False
        candidates: list[tuple[DocumentChunk, str, list[float], dict[str, Any], str, str]] = []
        candidate_rows: list[tuple[DocumentChunk, str, Any, Any, Any]] | None = None

        def load_canonical_rows(chunk_ids: set[uuid.UUID] | None = None) -> list[Any]:
            nonlocal candidate_rows
            if chunk_ids is None and candidate_rows is not None:
                return candidate_rows
            started = time.perf_counter()
            fetched: list[Any] = []
            if chunk_ids is None:
                with observe_db_query("query.sqlite_canonical_retrieval"):
                    fetched = list(self.db.execute(stmt).all())
                candidate_rows = fetched
            else:
                for id_batch in self._uuid_batches(chunk_ids):
                    if not id_batch:
                        continue
                    with observe_db_query("query.sqlite_canonical_retrieval"):
                        fetched.extend(
                            self.db.execute(stmt.where(DocumentChunk.id.in_(id_batch))).all()
                        )
            self._observe_metric("canonical_chunk_load", started)
            return fetched

        def build_candidates(
            rows: list[Any],
        ) -> list[tuple[DocumentChunk, str, list[float], dict[str, Any], str, str]]:
            built = []
            for chunk, filename, raw_embedding, embedding_provider, embedding_model in rows:
                metadata = self._metadata(chunk)
                source_type = str(metadata.get("mode", "text"))
                if allowed_types and source_type.casefold() not in allowed_types:
                    continue
                built.append(
                    (
                        chunk,
                        filename,
                        self._vector(raw_embedding),
                        metadata,
                        str(embedding_provider or ""),
                        str(embedding_model or ""),
                    )
                )
            return built

        if mode in {"semantic", "hybrid"}:
            embed_started = time.perf_counter()
            query_result = None
            try:
                query_result = self.embeddings.embed_many_with_metadata(
                    [query], tenant_id=tenant_id, actor_user_id=user_id, input_type="query"
                )
                if len(query_result.vectors) != 1:
                    raise RuntimeError("Embedding provider returned no query vector")
            except Exception as exc:  # noqa: BLE001
                from app.query.services.retrieval.retrieval_quality import note_degraded_search

                note_degraded_search("embedding_provider_unavailable")
                if trace is not None:
                    trace.set_metadata(embedding_failure_reason=type(exc).__name__)
            if query_result is not None:
                vector_search_ran = True
                query_vector = query_result.vectors[0]
                active_provider = query_result.metadata.provider
                active_model = query_result.metadata.model
                stale_embedding_count: int | None = None
                # Embedded Qdrant Edge provides filtered HNSW candidates for
                # corpus-scale search. SQLite remains authoritative; the Edge
                # shard stores vectors and IDs only and is rebuildable.
                # Filters not represented in Edge retain exact canonical search.
                if not any(
                    value
                    for value in (
                        created_at_from,
                        created_at_to,
                        source_types,
                        min_extraction_coverage,
                        max_extraction_coverage,
                    )
                ):
                    edge_result = CanonicalEdgeVectorIndex(self.db).search(
                        tenant_id=tenant_id,
                        document_ids=scoped_ids,
                        query_vector=query_vector,
                        provider=active_provider,
                        model=active_model,
                        top_k=search_limit,
                    )
                    if edge_result is not None:
                        vector_index_used = True
                        vector_search_backend = "qdrant_edge"
                        if trace is not None:
                            trace.set_metadata(
                                vector_index_algorithm=edge_result.algorithm,
                                vector_indexed_vectors=edge_result.indexed_vectors,
                                vector_index_point_count=edge_result.point_count,
                                vector_candidate_count=len(edge_result.hits),
                            )
                        indexed_hits = edge_result.hits
                        vector_index_hits = dict(indexed_hits)
                        hit_rows = load_canonical_rows(set(vector_index_hits))
                        candidates = build_candidates(hit_rows)
                        candidate_by_id = {item[0].id: item for item in candidates}
                        vector_rows = [
                            self._to_row(
                                candidate_by_id[chunk_id][0],
                                candidate_by_id[chunk_id][1],
                                candidate_by_id[chunk_id][3],
                                self._cosine_similarity(query_vector, candidate_by_id[chunk_id][2]),
                            )
                            for chunk_id, score in indexed_hits
                            if chunk_id in candidate_by_id
                        ]

                    if edge_result is None:
                        fallback_indexed_hits = CanonicalSQLiteVectorIndex(self.db).search(
                            tenant_id=tenant_id,
                            document_ids=scoped_ids,
                            query_vector=query_vector,
                            provider=active_provider,
                            model=active_model,
                            top_k=search_limit,
                        )
                        if fallback_indexed_hits is not None:
                            vector_index_used = True
                            vector_search_backend = "sqlite_vec_knn"
                            vector_index_hits = dict(fallback_indexed_hits)
                            hit_rows = load_canonical_rows(set(vector_index_hits))
                            candidates = build_candidates(hit_rows)
                            candidate_by_id = {item[0].id: item for item in candidates}
                            vector_rows = [
                                self._to_row(
                                    candidate_by_id[chunk_id][0],
                                    candidate_by_id[chunk_id][1],
                                    candidate_by_id[chunk_id][3],
                                    self._cosine_similarity(
                                        query_vector, candidate_by_id[chunk_id][2]
                                    ),
                                )
                                for chunk_id, _score in fallback_indexed_hits
                                if chunk_id in candidate_by_id
                            ]

                if not vector_index_used:
                    vector_search_backend = "python_exact"
                    candidates = build_candidates(load_canonical_rows())
                    semantic: list[RetrievedChunkRow] = []
                    stale_embedding_count = 0
                    for chunk, filename, embedding, metadata, provider, model in candidates:
                        if not embedding:
                            continue
                        if not self._embedding_matches_model(
                            provider,
                            model,
                            active_provider=active_provider,
                            active_model=active_model,
                        ) or len(embedding) != len(query_vector):
                            stale_embedding_count += 1
                            continue
                        score = self._cosine_similarity(query_vector, embedding)
                        semantic.append(self._to_row(chunk, filename, metadata, score))
                    vector_rows = sorted(
                        semantic, key=lambda row: row.similarity_score, reverse=True
                    )[:search_limit]
                    if stale_embedding_count:
                        from app.query.services.retrieval.retrieval_quality import (
                            note_degraded_search,
                        )

                        note_degraded_search("embedding_index_model_mismatch")
                if trace is not None:
                    trace.set_metadata(
                        embedding_provider=active_provider,
                        embedding_model=active_model,
                        vector_search_backend=vector_search_backend,
                        vector_index_used=vector_index_used,
                        # Indexes filter by the active model identity, but do not
                        # scan the corpus to count vectors that were excluded.
                        stale_embedding_count=stale_embedding_count,
                        stale_embedding_count_scope=(
                            "not_counted_by_index" if vector_index_used else "canonical_scan"
                        ),
                    )
            if mode == "semantic" and not vector_rows:
                semantic_fallback_to_keyword = True
                from app.query.services.retrieval.retrieval_quality import note_degraded_search

                note_degraded_search("semantic_to_keyword_fallback")
                if trace is not None:
                    trace.set_metadata(semantic_fallback="keyword")
            self._observe_metric("embed_query", embed_started)

        if mode in {"keyword", "hybrid"} or semantic_fallback_to_keyword:
            if indexed_keyword_rows is None and (mode != "keyword" or vector_index_used):
                indexed_keyword_rows = self._search_bm25_index(
                    query=query,
                    top_k=search_limit,
                    tenant_id=tenant_id,
                    document_ids=scoped_ids,
                    created_at_from=created_at_from,
                    created_at_to=created_at_to,
                    source_types=source_types,
                    min_extraction_coverage=min_extraction_coverage,
                    max_extraction_coverage=max_extraction_coverage,
                )
            if indexed_keyword_rows:
                keyword_rows = indexed_keyword_rows
                bm25_backend = "fts5"
            elif mode == "keyword" and indexed_keyword_rows is not None:
                keyword_rows = []
                bm25_backend = "fts5"
            else:
                # Retain exact lexical matching for empty/unavailable FTS
                # results. This path is less common but preserves legacy
                # token behavior for punctuation-heavy identifiers.
                if candidate_rows is None:
                    candidates = build_candidates(load_canonical_rows())
                lexical_scores = self._bm25_scores(query, [item[0].content for item in candidates])
                lexical = [
                    self._to_row(chunk, filename, metadata, score)
                    for (chunk, filename, _embedding, metadata, _provider, _model), score in zip(
                        candidates, lexical_scores, strict=True
                    )
                    if score > 0.0
                ]
                keyword_rows = sorted(lexical, key=lambda row: row.similarity_score, reverse=True)[
                    :search_limit
                ]
                bm25_backend = "python_exact"

        if not candidates and not vector_rows and not keyword_rows:
            if trace is not None:
                trace.record_retrieval(searched=0, evaluated=0, selected=0, strategy=mode)
                trace.set_metadata(
                    retrieval_source="canonical_sqlite_tables",
                    retrieval_method=mode,
                    vector_search_ran=vector_search_ran,
                    vector_search_backend=vector_search_backend,
                    vector_index_used=vector_index_used,
                    bm25_search_ran=(mode in {"keyword", "hybrid"} or semantic_fallback_to_keyword),
                    semantic_candidate_count=0,
                    bm25_candidate_count=0,
                    fusion_method="none",
                    bm25_backend=bm25_backend,
                )
            return []

        if mode == "hybrid" and not vector_rows and keyword_rows and trace is not None:
            trace.set_metadata(semantic_fallback="keyword")

        if mode == "semantic":
            ranked = keyword_rows if semantic_fallback_to_keyword else vector_rows
        elif mode == "keyword":
            ranked = keyword_rows
        elif vector_rows and keyword_rows:
            ranked = self._rrf_combine(vector_rows, keyword_rows, depth_plan.retrieve_top_k)
        else:
            # A single available leg is already ranked; preserve its order
            # and score instead of labeling or normalizing it as a fusion.
            ranked = vector_rows or keyword_rows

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
            evaluated_count = len(candidates) if candidates else len(keyword_rows)
            trace.record_retrieval(
                searched=total,
                evaluated=evaluated_count,
                selected=len(expanded),
                rejected=max(0, evaluated_count - len(expanded)),
                strategy=mode,
            )
            trace.set_metadata(
                retrieval_source="canonical_sqlite_tables",
                document_scope_count=len(scoped_ids),
                retrieval_method=mode,
                vector_search_ran=vector_search_ran,
                vector_search_backend=vector_search_backend,
                vector_index_used=vector_index_used,
                bm25_search_ran=mode in {"keyword", "hybrid"} or semantic_fallback_to_keyword,
                semantic_candidate_count=len(vector_rows),
                bm25_candidate_count=len(keyword_rows),
                bm25_backend=bm25_backend,
                fusion_method=("rrf" if vector_rows and keyword_rows else "none"),
                reranking_enabled=rerank.metadata.enabled,
                reranking_applied=rerank.metadata.applied,
                reranker_provider=rerank.metadata.provider,
                reranker_model=rerank.metadata.model,
                reranker_candidate_count=rerank.metadata.candidate_count,
                reranker_selected_count=rerank.metadata.selected_count,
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
