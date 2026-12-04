from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.documents.repositories.documents import DocumentsRepository
from app.query.services.retrieval_service import RetrievedChunk
from app.query.services.sqlite_retrieval import SQLiteQueryRetrievalService

pytestmark = pytest.mark.unit_no_db


def test_query_sqlite_retrieves_canonical_chunks_without_local_vector_mirror(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
        monkeypatch.setattr(
            "app.local_vector.services.LocalEmbeddingService.embed_many",
            lambda _self, _texts, **_kwargs: [[1.0, 0.0, 0.0]],
        )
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
        )

    assert observed_scope == {"tenant_id": tenant_id, "user_id": user_id}
    assert len(result) == 1
    assert result[0].document_id == document_id
    assert result[0].chunk_id == chunk_id
    assert "canonical chunks" in result[0].content
    assert len(semantic_result) == 1
    assert semantic_result[0].chunk_id == chunk_id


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
