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
        session.commit()

    insert_embedding(engine, str(chunk_id), [1.0, 0.0, 0.0])

    similar = search_similar_chunks(engine, [1.0, 0.0, 0.0], top_k=5, tenant_id=tenant_id)
    assert len(similar) == 1
    assert similar[0]["chunk_id"] == str(chunk_id)
    assert similar[0]["distance"] == pytest.approx(0.0, abs=1e-6)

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

    from app.ingestion.services.ingestion_service import _ensure_utc

    naive = datetime(2025, 1, 1, 12, 0, 0)
    aware = _ensure_utc(naive)
    assert aware.tzinfo is UTC
    assert (datetime.now(tz=UTC) - aware).total_seconds() > 0


def test_local_embedding_service_falls_back_when_model_unavailable(monkeypatch) -> None:
    from app.core.config import get_settings
    from app.core.errors import ApiError
    from app.local_vector import services as lv_services

    settings = get_settings().model_copy(
        update={"embedding_provider": "local", "embedding_dimension": 384}
    )

    def _missing_model(*_args, **_kwargs):
        raise ApiError(
            code="EMBEDDING_MODEL_NOT_INSTALLED",
            message="model missing",
            status_code=503,
        )

    monkeypatch.setattr(lv_services, "load_local_embedding_model", _missing_model)
    svc = lv_services.LocalEmbeddingService(settings)
    result = svc.embed_many_with_metadata(["DCN Work 3 Parallel Workspace"])
    assert len(result.vectors) == 1
    assert len(result.vectors[0]) == 384
    assert result.metadata.provider == "local-deterministic"
