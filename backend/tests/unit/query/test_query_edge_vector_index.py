from __future__ import annotations

import json
import shutil
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.query.services.indexing.edge_vector_index import (
    CanonicalEdgeVectorIndex,
    close_edge_shards,
)

pytestmark = pytest.mark.unit_no_db


def _insert_embedding(
    connection,
    *,
    tenant_id: uuid.UUID,
    document_id: uuid.UUID,
    chunk_id: uuid.UUID,
    vector: list[float],
    provider: str = "test-provider",
    model: str = "test-model",
) -> None:
    connection.execute(
        text(
            "INSERT INTO chunk_embeddings(id,tenant_id,document_id,chunk_id,embedding,provider,model) "
            "VALUES (:id,:tenant_id,:document_id,:chunk_id,:embedding,:provider,:model)"
        ),
        {
            "id": uuid.uuid4().hex,
            "tenant_id": tenant_id.hex,
            "document_id": document_id.hex,
            "chunk_id": chunk_id.hex,
            "embedding": json.dumps(vector),
            "provider": provider,
            "model": model,
        },
    )


def test_qdrant_edge_index_filters_scope_and_applies_incremental_changes(
    tmp_path,
) -> None:
    pytest.importorskip("qdrant_edge")
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE chunk_embeddings (id CHAR(32) PRIMARY KEY, tenant_id CHAR(32) NOT NULL, "
                "document_id CHAR(32) NOT NULL, chunk_id CHAR(32) NOT NULL, embedding TEXT NOT NULL, "
                "provider TEXT NOT NULL, model TEXT NOT NULL)"
            )
        )

    tenant_id = uuid.uuid4()
    foreign_tenant_id = uuid.uuid4()
    allowed_document_id = uuid.uuid4()
    foreign_document_id = uuid.uuid4()
    nearest_chunk_id = uuid.uuid4()
    second_chunk_id = uuid.uuid4()
    foreign_chunk_id = uuid.uuid4()
    with engine.begin() as connection:
        _insert_embedding(
            connection,
            tenant_id=tenant_id,
            document_id=allowed_document_id,
            chunk_id=nearest_chunk_id,
            vector=[0.8, 0.6, 0.0],
        )
        _insert_embedding(
            connection,
            tenant_id=tenant_id,
            document_id=allowed_document_id,
            chunk_id=second_chunk_id,
            vector=[0.4, 0.9, 0.0],
        )
        _insert_embedding(
            connection,
            tenant_id=foreign_tenant_id,
            document_id=foreign_document_id,
            chunk_id=foreign_chunk_id,
            vector=[1.0, 0.0, 0.0],
        )

    try:
        with Session(engine) as db:
            index = CanonicalEdgeVectorIndex(db, index_root=tmp_path / "edge")
            result = index.search(
                tenant_id=tenant_id,
                document_ids={allowed_document_id},
                query_vector=[1.0, 0.0, 0.0],
                provider="test-provider",
                model="test-model",
                top_k=2,
            )
            assert result is not None
            assert [chunk_id for chunk_id, _ in result.hits] == [nearest_chunk_id, second_chunk_id]
            assert foreign_chunk_id not in {chunk_id for chunk_id, _ in result.hits}
            assert result.point_count == 2

            db.execute(
                text("UPDATE chunk_embeddings SET embedding='[0,0,1]' WHERE chunk_id=:chunk_id"),
                {"chunk_id": nearest_chunk_id.hex},
            )
            db.commit()
            events = db.execute(
                text("SELECT operation,embedding FROM query_edge_vector_index_outbox ORDER BY id")
            ).all()
            assert [event[0] for event in events] == ["delete", "upsert"]
            updated = index.search(
                tenant_id=tenant_id,
                document_ids={allowed_document_id},
                query_vector=[1.0, 0.0, 0.0],
                provider="test-provider",
                model="test-model",
                top_k=2,
            )
            assert updated is not None
            assert updated.hits[0][0] == second_chunk_id

            db.execute(
                text("DELETE FROM chunk_embeddings WHERE chunk_id=:chunk_id"),
                {"chunk_id": second_chunk_id.hex},
            )
            db.commit()
            deleted = index.search(
                tenant_id=tenant_id,
                document_ids={allowed_document_id},
                query_vector=[1.0, 0.0, 0.0],
                provider="test-provider",
                model="test-model",
                top_k=2,
            )
            assert deleted is not None
            assert [chunk_id for chunk_id, _ in deleted.hits] == [nearest_chunk_id]

            # A different width gets a distinct shard and cannot be mixed into
            # the 3-dimensional graph.
            other_model_chunk = uuid.uuid4()
            _insert_embedding(
                db.connection(),
                tenant_id=tenant_id,
                document_id=allowed_document_id,
                chunk_id=other_model_chunk,
                vector=[0.0, 1.0],
                model="two-dimensional-model",
            )
            db.commit()
            two_dimensional = index.search(
                tenant_id=tenant_id,
                document_ids={allowed_document_id},
                query_vector=[0.0, 1.0],
                provider="test-provider",
                model="two-dimensional-model",
                top_k=2,
            )
            assert two_dimensional is not None
            assert [chunk_id for chunk_id, _ in two_dimensional.hits] == [other_model_chunk]

            close_edge_shards()
            identity = CanonicalEdgeVectorIndex._identity(
                provider="test-provider",
                model="test-model",
                dimension=3,
            )
            shutil.rmtree(tmp_path / "edge" / identity)
            rebuilt = index.search(
                tenant_id=tenant_id,
                document_ids={allowed_document_id},
                query_vector=[1.0, 0.0, 0.0],
                provider="test-provider",
                model="test-model",
                top_k=2,
            )
            assert rebuilt is not None
            assert rebuilt.point_count == 1
            assert [chunk_id for chunk_id, _ in rebuilt.hits] == [nearest_chunk_id]
    finally:
        close_edge_shards()
        engine.dispose()


def test_qdrant_edge_builds_hnsw_for_a_corpus_sized_index(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    pytest.importorskip("qdrant_edge")
    from app.query.services.indexing import edge_vector_index

    # Lower only this isolated test shard's threshold so the integration test
    # exercises real HNSW construction without a multi-thousand-dimensional fixture.
    monkeypatch.setattr(edge_vector_index, "_INDEXING_THRESHOLD_KB", 1)
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE chunk_embeddings (id CHAR(32) PRIMARY KEY, tenant_id CHAR(32) NOT NULL, "
                "document_id CHAR(32) NOT NULL, chunk_id CHAR(32) NOT NULL, embedding TEXT NOT NULL, "
                "provider TEXT NOT NULL, model TEXT NOT NULL)"
            )
        )

    tenant_id = uuid.uuid4()
    document_id = uuid.uuid4()
    target_chunk_id = uuid.uuid4()
    vectors = [[1.0, 0.0, 0.0]]
    vectors.extend([[0.0, float(index % 2), 1.0] for index in range(1, 3000)])
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO chunk_embeddings(id,tenant_id,document_id,chunk_id,embedding,provider,model) "
                "VALUES (:id,:tenant_id,:document_id,:chunk_id,:embedding,'test-provider','test-model')"
            ),
            [
                {
                    "id": uuid.uuid4().hex,
                    "tenant_id": tenant_id.hex,
                    "document_id": document_id.hex,
                    "chunk_id": (target_chunk_id if index == 0 else uuid.uuid4()).hex,
                    "embedding": json.dumps(vector),
                }
                for index, vector in enumerate(vectors)
            ],
        )

    try:
        with Session(engine) as db:
            result = CanonicalEdgeVectorIndex(
                db,
                index_root=tmp_path / "edge-hnsw",
            ).search(
                tenant_id=tenant_id,
                document_ids={document_id},
                query_vector=[1.0, 0.0, 0.0],
                provider="test-provider",
                model="test-model",
                top_k=10,
            )
        assert result is not None
        assert result.point_count == len(vectors)
        assert result.indexed_vectors == len(vectors)
        assert result.algorithm == "hnsw_available"
        assert result.hits[0][0] == target_chunk_id
    finally:
        close_edge_shards()
        engine.dispose()
