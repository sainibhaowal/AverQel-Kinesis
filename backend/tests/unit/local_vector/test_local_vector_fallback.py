from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.local_vector.models import (
    LocalDocument,
    LocalDocumentChunk,
    create_local_vector_tables,
    insert_embedding,
    search_bm25_chunks,
    search_similar_chunks,
)

pytestmark = pytest.mark.unit_no_db


def test_local_vector_tables_and_search_work_without_sqlite_vec(tmp_path) -> None:
    db_path = tmp_path / "vec_fallback.db"
    engine = create_engine(f"sqlite:///{db_path}")
    create_local_vector_tables(engine)

    tenant_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    chunk_id = uuid.uuid4()
    second_chunk_id = uuid.uuid4()

    with Session(engine) as session:
        session.add(
            LocalDocument(
                id=doc_id,
                tenant_id=tenant_id,
                filename="evidence.txt",
                content_type="text/plain",
                size_bytes=48,
                sha256_hash="abc123",
                storage_bucket="local",
                storage_object_key="evidence.txt",
            )
        )
        session.add(
            LocalDocumentChunk(
                id=chunk_id,
                document_id=doc_id,
                tenant_id=tenant_id,
                chunk_index=0,
                content="Strongest evidence for quarterly revenue growth.",
                char_start=0,
                char_end=48,
                chunk_metadata="{}",
            )
        )
        session.add(
            LocalDocumentChunk(
                id=second_chunk_id,
                document_id=doc_id,
                tenant_id=tenant_id,
                chunk_index=1,
                content="Second passage with a different vector width.",
                char_start=49,
                char_end=94,
                chunk_metadata="{}",
            )
        )
        session.commit()

    insert_embedding(engine, str(chunk_id), [1.0, 0.0, 0.0])
    insert_embedding(engine, str(second_chunk_id), [1.0, 0.0, 0.0, 0.0])

    similar = search_similar_chunks(engine, [1.0, 0.0, 0.0], top_k=5, tenant_id=tenant_id)
    assert len(similar) == 1
    assert similar[0]["chunk_id"] == str(chunk_id)
    assert similar[0]["distance"] == pytest.approx(0.0, abs=1e-6)
    other_dimension = search_similar_chunks(
        engine, [1.0, 0.0, 0.0, 0.0], top_k=5, tenant_id=tenant_id
    )
    assert len(other_dimension) == 1
    assert other_dimension[0]["chunk_id"] == str(second_chunk_id)

    bm25_hits = search_bm25_chunks(engine, "evidence", top_k=5, tenant_id=tenant_id)
    assert len(bm25_hits) == 1
    assert bm25_hits[0]["filename"] == "evidence.txt"


def test_local_retrieval_accessible_document_ids_queries_tenant_without_sql_error() -> None:
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from app.local_vector.retrieval import LocalRetrievalService

    doc_id = uuid.uuid4()
    db = MagicMock()
    db.execute.return_value.all.return_value = [(doc_id,)]
    retrieval = SimpleNamespace(db=db)

    result = LocalRetrievalService._get_accessible_document_ids(
        retrieval, uuid.uuid4(), uuid.uuid4()
    )
    assert result == [doc_id]
    compiled_sql = str(db.execute.call_args[0][0])
    assert "FROM documents" in compiled_sql
    assert "documents.tenant_id" in compiled_sql


def test_ensure_utc_normalizes_naive_sqlite_datetimes() -> None:
    from datetime import UTC, datetime

    from app.ingestion.services.pipeline.ingestion_service import _ensure_utc

    naive = datetime(2025, 1, 1, 12, 0, 0)
    aware = _ensure_utc(naive)
    assert aware.tzinfo is UTC
    assert (datetime.now(tz=UTC) - aware).total_seconds() > 0


def test_local_embedding_service_falls_back_when_model_unavailable(monkeypatch) -> None:
    from app.core.config import get_settings
    from app.core.errors import ApiError
    from app.local_vector import services as lv_services

    settings = get_settings().model_copy(
        update={"embedding_provider": "sentence-transformers", "embedding_dimension": 1024}
    )

    def _missing_model(*_args, **_kwargs):
        raise ApiError(
            code="EMBEDDING_MODEL_NOT_INSTALLED",
            message="model missing",
            status_code=503,
        )

    monkeypatch.setattr(lv_services, "load_local_embedding_model", _missing_model)
    svc = lv_services.LocalEmbeddingService(settings)
    with pytest.raises(ApiError, match="Local embedding provider request failed"):
        svc.embed_many_with_metadata(["DCN Work 3 Parallel Workspace"])


def test_local_embedding_service_honors_tenant_embedding_provider_assignment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from app.core.config import get_settings
    from app.local_vector.services import (
        EmbeddingRunMetadata,
        EmbeddingRunResult,
        LocalEmbeddingService,
    )

    tenant_id = uuid.uuid4()
    db = MagicMock()
    monkeypatch.setattr(
        "app.providers.services.core.selection_service.ProviderSelectionService.resolve_embeddings",
        lambda _self, **_: SimpleNamespace(candidates=[object()]),
    )
    expected = EmbeddingRunResult(
        vectors=[[0.25, 0.75]],
        metadata=EmbeddingRunMetadata(
            provider="openai",
            model="text-embedding-test",
            source="tenant",
        ),
    )
    central_service = MagicMock()
    central_service.embed_many_with_metadata.return_value = expected
    monkeypatch.setattr(
        "app.ingestion.services.pipeline.embedding_service.EmbeddingService",
        lambda *_args, **_kwargs: central_service,
    )

    settings = get_settings().model_copy(
        update={"embedding_provider": "sentence-transformers", "embedding_dimension": 2}
    )
    service = LocalEmbeddingService(settings, db=db)
    vectors = service.embed_many(["invoice due date"], tenant_id=tenant_id, input_type="passage")

    assert vectors == expected.vectors
    central_service.embed_many_with_metadata.assert_called_once_with(
        ["invoice due date"],
        tenant_id=tenant_id,
        workspace_id=None,
        actor_user_id=None,
        input_type="passage",
    )
    assert service._last_run_metadata is not None
    assert service._last_run_metadata.provider == "openai"
