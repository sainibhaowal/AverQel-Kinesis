from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.documents.repositories.documents import DocumentsRepository
from app.platform.database.session import _set_sqlite_pragma
from app.query.services.indexing.sqlite_vector_index import CanonicalSQLiteVectorIndex
from app.query.services.retrieval.retrieval_service import RetrievedChunk
from app.query.services.retrieval.sqlite_retrieval import SQLiteQueryRetrievalService
from app.query.services.synthesis.trace_service import TraceCollector

pytestmark = pytest.mark.unit_no_db


def test_query_sqlite_retrieves_canonical_chunks_without_local_vector_mirror(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.local_vector.services import EmbeddingRunMetadata, EmbeddingRunResult
    from app.query.services.retrieval.retrieval_quality import (
        get_degraded_search_reasons,
        track_degraded_search,
    )

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE documents (id CHAR(32) PRIMARY KEY, tenant_id CHAR(32) NOT NULL, "
                "filename TEXT NOT NULL, created_at TEXT, is_deleted BOOLEAN NOT NULL, "
                "quarantined BOOLEAN NOT NULL, extraction_coverage_score FLOAT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE document_chunks (id CHAR(32) PRIMARY KEY, tenant_id CHAR(32) "
                "NOT NULL, document_id CHAR(32) NOT NULL, chunk_index INTEGER NOT NULL, "
                "content TEXT NOT NULL, char_start INTEGER NOT NULL, char_end INTEGER NOT NULL, "
                "metadata JSON NOT NULL, created_at TEXT, quality_score FLOAT, search_vector TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE chunk_embeddings (id CHAR(32) PRIMARY KEY, tenant_id CHAR(32) "
                "NOT NULL, document_id CHAR(32) NOT NULL, chunk_id CHAR(32) NOT NULL, "
                "embedding TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL, created_at TEXT)"
            )
        )

    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    document_id = uuid.uuid4()
    chunk_id = uuid.uuid4()
    stale_chunk_id = uuid.uuid4()
    dimension_mismatch_chunk_id = uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO documents (id, tenant_id, filename, created_at, is_deleted, "
                "quarantined, extraction_coverage_score) VALUES (:id, :tenant, :filename, "
                "CURRENT_TIMESTAMP, 0, 0, 1.0)"
            ),
            {
                "id": document_id.hex,
                "tenant": tenant_id.hex,
                "filename": "architecture.txt",
            },
        )
        conn.execute(
            text(
                "INSERT INTO document_chunks (id, tenant_id, document_id, chunk_index, content, "
                "char_start, char_end, metadata, created_at, quality_score, search_vector) "
                "VALUES (:id, :tenant, :document, 0, :content, 0, 44, '{}', CURRENT_TIMESTAMP, "
                "NULL, NULL)"
            ),
            {
                "id": chunk_id.hex,
                "tenant": tenant_id.hex,
                "document": document_id.hex,
                "content": "The architecture routes Query retrieval through canonical chunks.",
            },
        )
        conn.execute(
            text(
                "INSERT INTO document_chunks (id, tenant_id, document_id, chunk_index, content, "
                "char_start, char_end, metadata, created_at, quality_score, search_vector) "
                "VALUES (:id, :tenant, :document, 1, :content, 45, 98, '{}', CURRENT_TIMESTAMP, "
                "NULL, NULL)"
            ),
            {
                "id": stale_chunk_id.hex,
                "tenant": tenant_id.hex,
                "document": document_id.hex,
                "content": "Architecture concept evidence indexed with an older model.",
            },
        )
        conn.execute(
            text(
                "INSERT INTO document_chunks (id, tenant_id, document_id, chunk_index, content, "
                "char_start, char_end, metadata, created_at, quality_score, search_vector) "
                "VALUES (:id, :tenant, :document, 2, :content, 99, 145, '{}', CURRENT_TIMESTAMP, "
                "NULL, NULL)"
            ),
            {
                "id": dimension_mismatch_chunk_id.hex,
                "tenant": tenant_id.hex,
                "document": document_id.hex,
                "content": "Unrelated vector width fixture.",
            },
        )
        conn.execute(
            text(
                "INSERT INTO chunk_embeddings (id, tenant_id, document_id, chunk_id, embedding, "
                "provider, model, created_at) VALUES (:id, :tenant, :document, :chunk, "
                "'[1.0, 0.0, 0.0]', 'local-deterministic', 'hash-v1', CURRENT_TIMESTAMP)"
            ),
            {
                "id": uuid.uuid4().hex,
                "tenant": tenant_id.hex,
                "document": document_id.hex,
                "chunk": chunk_id.hex,
            },
        )
        conn.execute(
            text(
                "INSERT INTO chunk_embeddings (id, tenant_id, document_id, chunk_id, embedding, "
                "provider, model, created_at) VALUES (:id, :tenant, :document, :chunk, "
                "'[0.0, 1.0, 0.0]', 'previous-provider', 'previous-model', CURRENT_TIMESTAMP)"
            ),
            {
                "id": uuid.uuid4().hex,
                "tenant": tenant_id.hex,
                "document": document_id.hex,
                "chunk": stale_chunk_id.hex,
            },
        )
        conn.execute(
            text(
                "INSERT INTO chunk_embeddings (id, tenant_id, document_id, chunk_id, embedding, "
                "provider, model, created_at) VALUES (:id, :tenant, :document, :chunk, "
                "'[1.0, 0.0]', 'local-deterministic', 'hash-v1', CURRENT_TIMESTAMP)"
            ),
            {
                "id": uuid.uuid4().hex,
                "tenant": tenant_id.hex,
                "document": document_id.hex,
                "chunk": dimension_mismatch_chunk_id.hex,
            },
        )

    observed_scope: dict[str, uuid.UUID] = {}

    def accessible_documents(
        _repo: DocumentsRepository, *, tenant_id: uuid.UUID, user_id: uuid.UUID
    ) -> set[uuid.UUID]:
        observed_scope.update(tenant_id=tenant_id, user_id=user_id)
        return {document_id}

    monkeypatch.setattr(DocumentsRepository, "get_accessible_document_ids", accessible_documents)
    settings = get_settings().model_copy(update={"reranking_enabled": False})

    with Session(engine) as db:
        service = SQLiteQueryRetrievalService(db, settings)
        service._expand_and_cluster = lambda rows: [  # type: ignore[method-assign]
            RetrievedChunk(
                document_id=row.document_id,
                chunk_id=row.chunk_id,
                filename=row.filename,
                content=row.content,
                similarity_score=row.similarity_score,
                source_type=row.source_type,
                section_header=row.section_header,
                page_number=row.page_number,
            )
            for row in rows
        ]
        result = service.retrieve(
            tenant_id=tenant_id,
            user_id=user_id,
            query="canonical chunks",
            top_k=5,
            document_ids=[document_id, uuid.uuid4()],
            created_at_from=None,
            created_at_to=None,
            source_types=None,
            min_extraction_coverage=None,
            max_extraction_coverage=None,
            search_mode="keyword",
        )
        assert service._query_fts_available is True
        assert {chunk.chunk_id for chunk in result} == {chunk_id}
        architecture_rows = service._search_bm25_index(
            query="architecture concept",
            top_k=5,
            tenant_id=tenant_id,
            document_ids={document_id},
            created_at_from=None,
            created_at_to=None,
            source_types=None,
            min_extraction_coverage=None,
            max_extraction_coverage=None,
        )
        assert architecture_rows is not None
        assert {row.chunk_id for row in architecture_rows} >= {chunk_id, stale_chunk_id}

        # The canonical FTS index tracks inserts, updates, and deletes without
        # making the mirror tables authoritative.
        indexed_chunk_id = uuid.uuid4()
        db.commit()
        db.execute(
            text(
                "INSERT INTO document_chunks (id, tenant_id, document_id, chunk_index, content, "
                "char_start, char_end, metadata, created_at, quality_score, search_vector) "
                "VALUES (:id, :tenant, :document, 3, 'incremental index sentinel', 146, 174, "
                "'{}', CURRENT_TIMESTAMP, NULL, NULL)"
            ),
            {
                "id": indexed_chunk_id.hex,
                "tenant": tenant_id.hex,
                "document": document_id.hex,
            },
        )
        db.commit()
        db.execute(
            text("UPDATE document_chunks SET content='refreshed index sentinel' WHERE id=:id"),
            {"id": indexed_chunk_id.hex},
        )
        db.commit()
        indexed_rows = service._search_bm25_index(
            query="refreshed sentinel",
            top_k=5,
            tenant_id=tenant_id,
            document_ids={document_id},
            created_at_from=None,
            created_at_to=None,
            source_types=None,
            min_extraction_coverage=None,
            max_extraction_coverage=None,
        )
        assert indexed_rows is not None
        assert indexed_chunk_id in {row.chunk_id for row in indexed_rows}
        db.commit()
        db.execute(
            text("DELETE FROM document_chunks WHERE id=:id"),
            {"id": indexed_chunk_id.hex},
        )
        db.commit()
        deleted_rows = service._search_bm25_index(
            query="refreshed sentinel",
            top_k=5,
            tenant_id=tenant_id,
            document_ids={document_id},
            created_at_from=None,
            created_at_to=None,
            source_types=None,
            min_extraction_coverage=None,
            max_extraction_coverage=None,
        )
        assert deleted_rows == []

        monkeypatch.setattr(
            "app.local_vector.services.LocalEmbeddingService.embed_many_with_metadata",
            lambda _self, _texts, **_kwargs: EmbeddingRunResult(
                vectors=[[1.0, 0.0, 0.0]],
                metadata=EmbeddingRunMetadata(
                    provider="local-deterministic",
                    model="hash-v1",
                ),
            ),
        )
        trace = TraceCollector()
        # Keep this case on the canonical exact path so it verifies exact
        # mismatch counts independently of the indexed-path observability case.
        with monkeypatch.context() as exact_only:
            exact_only.setattr(
                "app.query.services.retrieval.sqlite_retrieval.CanonicalEdgeVectorIndex.search",
                lambda *_args, **_kwargs: None,
            )
            exact_only.setattr(
                "app.query.services.retrieval.sqlite_retrieval.CanonicalSQLiteVectorIndex.search",
                lambda *_args, **_kwargs: None,
            )
            with track_degraded_search():
                semantic_result = service.retrieve(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    query="architecture concept",
                    top_k=5,
                    document_ids=[document_id],
                    created_at_from=None,
                    created_at_to=None,
                    source_types=None,
                    min_extraction_coverage=None,
                    max_extraction_coverage=None,
                    search_mode="semantic",
                    trace=trace,
                )
                stale_index_reasons = get_degraded_search_reasons()

    assert observed_scope == {"tenant_id": tenant_id, "user_id": user_id}
    assert len(result) == 1
    assert result[0].document_id == document_id
    assert result[0].chunk_id == chunk_id
    assert "canonical chunks" in result[0].content
    assert len(semantic_result) == 1
    assert semantic_result[0].chunk_id == chunk_id
    assert trace.metadata["stale_embedding_count"] == 2
    assert "embedding_index_model_mismatch" in stale_index_reasons

    monkeypatch.setattr(
        "app.local_vector.services.LocalEmbeddingService.embed_many_with_metadata",
        lambda _self, _texts, **_kwargs: EmbeddingRunResult(
            vectors=[[1.0, 0.0, 0.0]],
            metadata=EmbeddingRunMetadata(provider="new-api", model="new-model"),
        ),
    )
    fallback_trace = TraceCollector()
    with track_degraded_search():
        stale_only_result = service.retrieve(
            tenant_id=tenant_id,
            user_id=user_id,
            query="architecture concept",
            top_k=5,
            document_ids=[document_id],
            created_at_from=None,
            created_at_to=None,
            source_types=None,
            min_extraction_coverage=None,
            max_extraction_coverage=None,
            search_mode="semantic",
            trace=fallback_trace,
        )
        stale_only_reasons = get_degraded_search_reasons()
    assert {chunk.chunk_id for chunk in stale_only_result} == {chunk_id, stale_chunk_id}
    assert fallback_trace.metadata["semantic_fallback"] == "keyword"
    assert fallback_trace.metadata["fusion_method"] == "none"
    assert fallback_trace.metadata["bm25_candidate_count"] > 0
    assert "semantic_to_keyword_fallback" in stale_only_reasons

    hybrid_result = service.retrieve(
        tenant_id=tenant_id,
        user_id=user_id,
        query="architecture concept",
        top_k=5,
        document_ids=[document_id],
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        search_mode="hybrid",
    )
    # Stale vectors never participate in semantic ranking, while their text
    # remains available to BM25 so old documents do not disappear entirely.
    assert {chunk.chunk_id for chunk in hybrid_result} == {chunk_id, stale_chunk_id}

    def embedding_unavailable(*_args, **_kwargs):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(
        "app.local_vector.services.LocalEmbeddingService.embed_many_with_metadata",
        embedding_unavailable,
    )
    from app.query.services.retrieval.retrieval_quality import (
        get_degraded_search_reasons,
        track_degraded_search,
    )

    failure_trace = TraceCollector()
    with track_degraded_search():
        fallback_result = service.retrieve(
            tenant_id=tenant_id,
            user_id=user_id,
            query="architecture concept",
            top_k=5,
            document_ids=[document_id],
            created_at_from=None,
            created_at_to=None,
            source_types=None,
            min_extraction_coverage=None,
            max_extraction_coverage=None,
            search_mode="hybrid",
            trace=failure_trace,
        )
        degraded_reasons = get_degraded_search_reasons()
    assert {chunk.chunk_id for chunk in fallback_result} == {chunk_id, stale_chunk_id}
    assert "embedding_provider_unavailable" in degraded_reasons
    assert failure_trace.metadata["embedding_failure_reason"] == "RuntimeError"
    assert failure_trace.metadata["fusion_method"] == "none"

    semantic_failure_trace = TraceCollector()
    with track_degraded_search():
        semantic_failure_result = service.retrieve(
            tenant_id=tenant_id,
            user_id=user_id,
            query="architecture concept",
            top_k=5,
            document_ids=[document_id],
            created_at_from=None,
            created_at_to=None,
            source_types=None,
            min_extraction_coverage=None,
            max_extraction_coverage=None,
            search_mode="semantic",
            trace=semantic_failure_trace,
        )
        semantic_failure_reasons = get_degraded_search_reasons()
    assert {chunk.chunk_id for chunk in semantic_failure_result} == {chunk_id, stale_chunk_id}
    assert semantic_failure_trace.metadata["semantic_fallback"] == "keyword"
    assert "embedding_provider_unavailable" in semantic_failure_reasons


def test_sqlite_query_bm25_returns_no_match_for_unrelated_text() -> None:
    scores = SQLiteQueryRetrievalService._bm25_scores(
        "quarterly earnings", ["architecture routes query retrieval through chunks"]
    )
    assert scores == [0.0]


def test_sqlite_query_vector_payload_is_decoded_and_cosine_ranked() -> None:
    query_vector = [1.0, 0.0, 0.0]
    stored_vector = SQLiteQueryRetrievalService._vector("[1.0, 0.0, 0.0]")
    assert stored_vector == query_vector
    assert SQLiteQueryRetrievalService._cosine_similarity(query_vector, stored_vector) == 1.0
    assert SQLiteQueryRetrievalService._cosine_similarity(query_vector, [0.0, 1.0, 0.0]) == 0.0


def test_sqlite_query_rejects_vectors_from_a_different_embedding_identity() -> None:
    matches = SQLiteQueryRetrievalService._embedding_matches_model(
        "sentence-transformers",
        "Qwen/Qwen3-Embedding-0.6B",
        active_provider="sentence-transformers",
        active_model="Qwen/Qwen3-Embedding-0.6B",
    )
    assert matches
    assert not SQLiteQueryRetrievalService._embedding_matches_model(
        "openai",
        "text-embedding-3-small",
        active_provider="sentence-transformers",
        active_model="Qwen/Qwen3-Embedding-0.6B",
    )


def test_canonical_vector_index_change_outbox_tracks_insert_update_and_delete() -> None:
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE chunk_embeddings (id CHAR(32) PRIMARY KEY, tenant_id CHAR(32) "
                "NOT NULL, document_id CHAR(32) NOT NULL, chunk_id CHAR(32) NOT NULL, "
                "embedding TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL)"
            )
        )
        CanonicalSQLiteVectorIndex._ensure_outbox(connection)
        # Dimensions without an initialized derivative are backfilled from the
        # canonical table later; duplicating their vectors in the outbox only
        # causes persistent storage growth.
        connection.execute(
            text(
                "INSERT INTO chunk_embeddings VALUES "
                "('e-unindexed', 't1', 'd1', 'c-unindexed', '[1,0,0]', 'provider-a', 'model-a')"
            )
        )
        assert (
            connection.execute(text("SELECT COUNT(*) FROM query_vector_index_outbox")).scalar_one()
            == 0
        )
        connection.execute(
            text("INSERT INTO query_vector_index_state(dimension, version) VALUES (3, 1)")
        )
        connection.execute(
            text(
                "INSERT INTO chunk_embeddings VALUES "
                "('e1', 't1', 'd1', 'c1', '[1,0,0]', 'provider-a', 'model-a')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO chunk_embeddings VALUES "
                "('e-invalid', 't1', 'd1', 'c-invalid', 'legacy-invalid-json', 'provider-a', 'model-a')"
            )
        )
        connection.execute(
            text(
                "UPDATE chunk_embeddings SET embedding='[0,1,0]', provider='provider-b', "
                "model='model-b' WHERE id='e1'"
            )
        )
        connection.execute(text("DELETE FROM chunk_embeddings WHERE id='e1'"))
        events = connection.execute(
            text(
                "SELECT operation, chunk_id, tenant_id, document_id, provider, model, dimension "
                "FROM query_vector_index_outbox ORDER BY id"
            )
        ).all()

    assert [(row.operation, row.dimension) for row in events] == [
        ("upsert", 3),
        ("delete", 3),
        ("upsert", 3),
        ("delete", 3),
    ]
    assert all(row.tenant_id == "t1" and row.document_id == "d1" for row in events)
    assert events[2].provider == "provider-b"
    engine.dispose()


def test_canonical_sqlite_vec_search_is_partitioned_and_model_scoped() -> None:
    pytest.importorskip("sqlite_vec")
    engine = create_engine("sqlite:///:memory:")
    event.listen(engine, "connect", _set_sqlite_pragma)
    tenant_id = uuid.uuid4()
    authorized_document_id = uuid.uuid4()
    private_document_id = uuid.uuid4()
    authorized_chunk_id = uuid.uuid4()
    other_model_chunk_id = uuid.uuid4()
    private_chunk_id = uuid.uuid4()
    foreign_tenant_chunk_id = uuid.uuid4()
    new_chunk_id = uuid.uuid4()
    dimension2_chunk_id = uuid.uuid4()
    foreign_tenant_id = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE chunk_embeddings (id CHAR(32) PRIMARY KEY, tenant_id CHAR(32) "
                "NOT NULL, document_id CHAR(32) NOT NULL, chunk_id CHAR(32) NOT NULL, "
                "embedding TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL)"
            )
        )
        rows = [
            (
                "e1",
                tenant_id.hex,
                authorized_document_id.hex,
                authorized_chunk_id.hex,
                "[1,0,0]",
                "p",
                "m",
            ),
            (
                "e2",
                tenant_id.hex,
                authorized_document_id.hex,
                other_model_chunk_id.hex,
                "[0.9,0.1,0]",
                "p",
                "old-model",
            ),
            (
                "e3",
                tenant_id.hex,
                private_document_id.hex,
                private_chunk_id.hex,
                "[1,0,0]",
                "p",
                "m",
            ),
            (
                "e4",
                foreign_tenant_id.hex,
                authorized_document_id.hex,
                foreign_tenant_chunk_id.hex,
                "[1,0,0]",
                "p",
                "m",
            ),
            (
                "e-dim2",
                tenant_id.hex,
                authorized_document_id.hex,
                dimension2_chunk_id.hex,
                "[1,0]",
                "p",
                "m",
            ),
        ]
        connection.execute(
            text(
                "INSERT INTO chunk_embeddings(id, tenant_id, document_id, chunk_id, embedding, provider, model) "
                "VALUES (:id, :tenant, :document, :chunk, :embedding, :provider, :model)"
            ),
            [
                {
                    "id": row[0],
                    "tenant": row[1],
                    "document": row[2],
                    "chunk": row[3],
                    "embedding": row[4],
                    "provider": row[5],
                    "model": row[6],
                }
                for row in rows
            ],
        )

    def search(query_vector: list[float]) -> list[tuple[uuid.UUID, float]] | None:
        with Session(engine) as db:
            return CanonicalSQLiteVectorIndex(db).search(
                tenant_id=tenant_id,
                document_ids={authorized_document_id},
                query_vector=query_vector,
                provider="p",
                model="m",
                top_k=5,
            )

    result = search([1.0, 0.0, 0.0])
    assert result == [(authorized_chunk_id, 1.0)]
    assert search([1.0, 0.0]) == [(dimension2_chunk_id, 1.0)]

    # Triggers incrementally apply inserts, updates, and deletes after the
    # authorized document has been backfilled once.
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO chunk_embeddings VALUES "
                "('e5', :tenant, :document, :chunk, '[0.8,0.2,0]', 'p', 'm')"
            ),
            {
                "tenant": tenant_id.hex,
                "document": authorized_document_id.hex,
                "chunk": new_chunk_id.hex,
            },
        )
    assert {chunk_id for chunk_id, _ in search([1.0, 0.0, 0.0]) or []} == {
        authorized_chunk_id,
        new_chunk_id,
    }

    with engine.begin() as connection:
        connection.execute(text("UPDATE chunk_embeddings SET embedding='[0,1,0]' WHERE id='e1'"))
    updated = search([0.0, 1.0, 0.0])
    assert updated and updated[0][0] == authorized_chunk_id

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM chunk_embeddings WHERE id='e1'"))
    after_delete = search([0.0, 1.0, 0.0])
    assert after_delete and authorized_chunk_id not in {chunk_id for chunk_id, _ in after_delete}

    # If the virtual table is lost but its metadata remains, the next query
    # must invalidate the old backfill marker and rebuild from canonical rows.
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE query_canonical_vec_3"))
    recovered = search([1.0, 0.0, 0.0])
    assert recovered and {chunk_id for chunk_id, _ in recovered} == {new_chunk_id}

    engine.dispose()


def test_query_retrieval_uses_rebuildable_qdrant_edge_path_end_to_end(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    pytest.importorskip("qdrant_edge")
    from app.local_vector.services import EmbeddingRunMetadata, EmbeddingRunResult
    from app.query.services.indexing import edge_vector_index

    monkeypatch.setattr(
        edge_vector_index,
        "get_averqel_home",
        lambda: tmp_path / "averqel-home",
    )

    engine = create_engine("sqlite:///:memory:")
    event.listen(engine, "connect", _set_sqlite_pragma)
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    document_id = uuid.uuid4()
    chunk_id = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE documents (id CHAR(32) PRIMARY KEY, tenant_id CHAR(32) NOT NULL, "
                "filename TEXT NOT NULL, created_at TEXT, is_deleted BOOLEAN NOT NULL, "
                "quarantined BOOLEAN NOT NULL, extraction_coverage_score FLOAT)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE document_chunks (id CHAR(32) PRIMARY KEY, tenant_id CHAR(32) "
                "NOT NULL, document_id CHAR(32) NOT NULL, chunk_index INTEGER NOT NULL, "
                "content TEXT NOT NULL, char_start INTEGER NOT NULL, char_end INTEGER NOT NULL, "
                "metadata JSON NOT NULL, created_at TEXT, quality_score FLOAT, search_vector TEXT)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE chunk_embeddings (id CHAR(32) PRIMARY KEY, tenant_id CHAR(32) "
                "NOT NULL, document_id CHAR(32) NOT NULL, chunk_id CHAR(32) NOT NULL, "
                "embedding TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL, created_at TEXT)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO documents VALUES (:id, :tenant, 'source.txt', CURRENT_TIMESTAMP, 0, 0, 1.0)"
            ),
            {"id": document_id.hex, "tenant": tenant_id.hex},
        )
        connection.execute(
            text(
                "INSERT INTO document_chunks VALUES (:id, :tenant, :document, 0, "
                "'canonical evidence passage', 0, 26, '{}', CURRENT_TIMESTAMP, NULL, NULL)"
            ),
            {"id": chunk_id.hex, "tenant": tenant_id.hex, "document": document_id.hex},
        )
        connection.execute(
            text(
                "INSERT INTO chunk_embeddings VALUES (:id, :tenant, :document, :chunk, "
                "'[1,0,0]', 'test-provider', 'test-model', CURRENT_TIMESTAMP)"
            ),
            {
                "id": uuid.uuid4().hex,
                "tenant": tenant_id.hex,
                "document": document_id.hex,
                "chunk": chunk_id.hex,
            },
        )

    monkeypatch.setattr(
        DocumentsRepository,
        "get_accessible_document_ids",
        lambda _repo, **_: {document_id},
    )
    settings = get_settings().model_copy(update={"reranking_enabled": False})
    trace = TraceCollector()
    with Session(engine) as db:
        service = SQLiteQueryRetrievalService(db, settings)
        service.embeddings.embed_many_with_metadata = lambda *_args, **_kwargs: EmbeddingRunResult(
            vectors=[[1.0, 0.0, 0.0]],
            metadata=EmbeddingRunMetadata(provider="test-provider", model="test-model"),
        )
        service._expand_and_cluster = lambda rows: [  # type: ignore[method-assign]
            RetrievedChunk(
                document_id=row.document_id,
                chunk_id=row.chunk_id,
                filename=row.filename,
                content=row.content,
                similarity_score=row.similarity_score,
                source_type=row.source_type,
            )
            for row in rows
        ]
        result = service.retrieve(
            tenant_id=tenant_id,
            user_id=user_id,
            query="canonical evidence",
            top_k=5,
            document_ids=[document_id],
            created_at_from=None,
            created_at_to=None,
            source_types=None,
            min_extraction_coverage=None,
            max_extraction_coverage=None,
            search_mode="semantic",
            trace=trace,
        )

    assert [chunk.chunk_id for chunk in result] == [chunk_id]
    assert trace.metadata["vector_search_backend"] == "qdrant_edge"
    assert trace.metadata["vector_index_algorithm"] == "exact_small_index"
    assert trace.metadata["vector_index_used"] is True
    assert trace.metadata["stale_embedding_count"] is None
    assert trace.metadata["stale_embedding_count_scope"] == "not_counted_by_index"
    edge_vector_index.close_edge_shards()
    engine.dispose()


@pytest.mark.unit_no_db
def test_sqlite_vector_index_rebuilds_when_its_table_or_version_is_missing() -> None:
    assert CanonicalSQLiteVectorIndex._dimension_index_needs_rebuild(
        table_existed=False,
        previous_version=1,
    )
    assert CanonicalSQLiteVectorIndex._dimension_index_needs_rebuild(
        table_existed=True,
        previous_version=None,
    )
    assert CanonicalSQLiteVectorIndex._dimension_index_needs_rebuild(
        table_existed=True,
        previous_version=0,
    )
    assert not CanonicalSQLiteVectorIndex._dimension_index_needs_rebuild(
        table_existed=True,
        previous_version=1,
    )
    assert not SQLiteQueryRetrievalService._embedding_matches_model(
        "sentence-transformers",
        "previous-model",
        active_provider="sentence-transformers",
        active_model="Qwen/Qwen3-Embedding-0.6B",
    )
    assert not SQLiteQueryRetrievalService._embedding_matches_model(
        "",
        "",
        active_provider="sentence-transformers",
        active_model="Qwen/Qwen3-Embedding-0.6B",
    )


def test_sqlite_query_uses_the_configured_api_reranker(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import MagicMock

    from app.documents.repositories.chunks import RetrievedChunkRow
    from app.providers.services.core.registry import ProviderRegistry
    from app.providers.services.core.selection_service import ProviderSelectionService
    from app.providers.services.core.types import (
        ProviderSelectionCandidate,
        ProviderSelectionResult,
        RerankResponse,
        RerankResultItem,
    )
    from app.query.services.retrieval.reranker_service import RerankerService

    tenant_id = uuid.uuid4()
    settings = get_settings().model_copy(
        update={"reranking_enabled": True, "reranking_provider": "cohere"}
    )
    service = SQLiteQueryRetrievalService(MagicMock(), settings)
    assert isinstance(service.reranker, RerankerService)

    selection = ProviderSelectionResult(
        feature_scope="reranking",
        candidates=[
            ProviderSelectionCandidate(
                provider_type="cohere",
                model_name="rerank-v3.5",
                feature_scope="reranking",
                source="tenant",
            )
        ],
    )
    monkeypatch.setattr(
        ProviderSelectionService,
        "resolve_reranking",
        lambda _self, **_: selection,
    )

    class FakeReranker:
        def rerank(self, request):  # type: ignore[no-untyped-def]
            assert request.provider_name == "cohere"
            assert request.model == "rerank-v3.5"
            assert request.documents == ["first", "second"]
            return RerankResponse(
                results=[
                    RerankResultItem(index=1, score=0.98),
                    RerankResultItem(index=0, score=0.25),
                ]
            )

    monkeypatch.setattr(
        ProviderRegistry,
        "get_reranker_provider_from_selection",
        lambda _self, _selection: FakeReranker(),
    )
    result = service.reranker.rerank_chunks(
        tenant_id=tenant_id,
        workspace_id=None,
        actor_user_id=uuid.uuid4(),
        query="which is relevant?",
        chunks=[
            RetrievedChunkRow(uuid.uuid4(), uuid.uuid4(), "a.txt", "first", 0.5),
            RetrievedChunkRow(uuid.uuid4(), uuid.uuid4(), "b.txt", "second", 0.4),
        ],
        top_n=2,
    )

    assert [chunk.content for chunk in result.chunks] == ["second", "first"]
    assert result.metadata.applied is True
    assert result.metadata.provider == "cohere"
