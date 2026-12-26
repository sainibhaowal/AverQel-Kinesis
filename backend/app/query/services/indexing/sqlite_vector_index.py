"""Rebuildable sqlite-vec index over canonical SQLite chunk embeddings."""

from __future__ import annotations

import json
import logging
import threading
import uuid
from typing import Any

from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)
_INDEX_LOCK = threading.RLock()
_INDEX_VERSION = 1


class CanonicalSQLiteVectorIndex:
    """Use sqlite-vec for scoped KNN while canonical rows remain authoritative.

    The vector index is a rebuildable derivative. SQLite triggers write embedding
    changes to an ordinary outbox table (they do not require sqlite-vec to be
    loaded on ingestion connections). Query applies those changes when the
    extension is available, then searches only tenant/document partitions.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def search(
        self,
        *,
        tenant_id: uuid.UUID,
        document_ids: set[uuid.UUID],
        query_vector: list[float],
        provider: str,
        model: str,
        top_k: int,
    ) -> list[tuple[uuid.UUID, float]] | None:
        """Return exact scoped KNN hits, or None when sqlite-vec is unavailable."""

        if not query_vector or not document_ids:
            return []
        if self.db.get_bind().dialect.name != "sqlite":
            return None

        from app.local_vector.models import _ensure_sqlite_vec_loaded

        connection = self.db.connection()
        if not _ensure_sqlite_vec_loaded(connection):
            return None

        dimension = len(query_vector)
        table = f"query_canonical_vec_{dimension}"
        query_json = json.dumps(query_vector, separators=(",", ":"))
        try:
            with _INDEX_LOCK:
                nested = self.db.begin_nested()
                try:
                    self._ensure_outbox(connection)
                    self._ensure_dimension_table(connection, table, dimension)
                    self._apply_pending_changes(
                        connection,
                        tenant_id=tenant_id,
                        document_ids=document_ids,
                    )
                    self._backfill_unindexed_documents(
                        connection,
                        table=table,
                        dimension=dimension,
                        tenant_id=tenant_id,
                        document_ids=document_ids,
                    )
                    nested.commit()
                except Exception:
                    nested.rollback()
                    raise

            hits: dict[uuid.UUID, float] = {}
            statement = sql_text(
                f"SELECT chunk_id, distance FROM {table} "
                "WHERE embedding MATCH :query_vector AND k = :top_k "
                "AND tenant_id = :tenant_id AND document_id = :document_id "
                "AND provider = :provider AND model = :model"
            )
            for document_id in sorted(document_ids, key=str):
                rows = connection.execute(
                    statement,
                    {
                        "query_vector": query_json,
                        "top_k": max(1, top_k),
                        "tenant_id": tenant_id.hex,
                        "document_id": document_id.hex,
                        "provider": provider,
                        "model": model,
                    },
                ).mappings()
                for row in rows:
                    chunk_id = uuid.UUID(str(row["chunk_id"]))
                    similarity = max(0.0, min(1.0, 1.0 - float(row["distance"])))
                    hits[chunk_id] = similarity
            return sorted(hits.items(), key=lambda item: item[1], reverse=True)[:top_k]
        except Exception as exc:  # noqa: BLE001
            # The index is an optimization. A schema/version or extension issue
            # falls back to the canonical exact scorer in the retrieval service.
            logger.warning(
                "Canonical sqlite-vec search is unavailable; using exact fallback: %s", exc
            )
            return None

    @staticmethod
    def _ensure_outbox(connection: Any) -> None:
        connection.execute(
            sql_text(
                "CREATE TABLE IF NOT EXISTS query_vector_index_state ("
                "dimension INTEGER PRIMARY KEY, version INTEGER NOT NULL)"
            )
        )
        connection.execute(
            sql_text(
                "CREATE TABLE IF NOT EXISTS query_vector_index_outbox ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, operation TEXT NOT NULL, "
                "chunk_id TEXT NOT NULL, tenant_id TEXT NOT NULL, document_id TEXT NOT NULL, "
                "provider TEXT, model TEXT, dimension INTEGER NOT NULL, embedding TEXT)"
            )
        )
        connection.execute(
            sql_text(
                "CREATE TABLE IF NOT EXISTS query_vector_index_documents ("
                "dimension INTEGER NOT NULL, tenant_id TEXT NOT NULL, document_id TEXT NOT NULL, "
                "version INTEGER NOT NULL, PRIMARY KEY(dimension, tenant_id, document_id))"
            )
        )
        connection.execute(
            sql_text(
                "CREATE INDEX IF NOT EXISTS query_vector_index_outbox_tenant_document_idx "
                "ON query_vector_index_outbox(tenant_id, document_id, id)"
            )
        )
        connection.execute(
            sql_text(
                "CREATE INDEX IF NOT EXISTS query_vector_index_outbox_tenant_operation_idx "
                "ON query_vector_index_outbox(tenant_id, operation, id)"
            )
        )
        connection.execute(
            sql_text(
                "CREATE TRIGGER IF NOT EXISTS query_vector_index_ai "
                "AFTER INSERT ON chunk_embeddings WHEN json_valid(new.embedding) "
                "AND json_array_length(new.embedding) > 0 AND EXISTS ("
                "SELECT 1 FROM query_vector_index_state WHERE dimension=json_array_length(new.embedding)) BEGIN "
                "INSERT INTO query_vector_index_outbox(operation, chunk_id, tenant_id, document_id, "
                "provider, model, dimension, embedding) VALUES ('upsert', new.chunk_id, "
                "new.tenant_id, new.document_id, new.provider, new.model, "
                "json_array_length(new.embedding), new.embedding); END"
            )
        )
        connection.execute(
            sql_text(
                "CREATE TRIGGER IF NOT EXISTS query_vector_index_ad "
                "AFTER DELETE ON chunk_embeddings WHEN json_valid(old.embedding) "
                "AND json_array_length(old.embedding) > 0 AND EXISTS ("
                "SELECT 1 FROM query_vector_index_state WHERE dimension=json_array_length(old.embedding)) BEGIN "
                "INSERT INTO query_vector_index_outbox(operation, chunk_id, tenant_id, document_id, "
                "provider, model, dimension, embedding) VALUES ('delete', old.chunk_id, "
                "old.tenant_id, old.document_id, old.provider, old.model, "
                "json_array_length(old.embedding), NULL); END"
            )
        )
        connection.execute(
            sql_text(
                "CREATE TRIGGER IF NOT EXISTS query_vector_index_au "
                "AFTER UPDATE OF embedding, provider, model, tenant_id, document_id "
                "ON chunk_embeddings BEGIN "
                "INSERT INTO query_vector_index_outbox(operation, chunk_id, tenant_id, document_id, "
                "provider, model, dimension, embedding) SELECT 'delete', old.chunk_id, "
                "old.tenant_id, old.document_id, old.provider, old.model, "
                "json_array_length(old.embedding), NULL WHERE json_valid(old.embedding) "
                "AND json_array_length(old.embedding) > 0 AND EXISTS (SELECT 1 FROM "
                "query_vector_index_state WHERE dimension=json_array_length(old.embedding)); "
                "INSERT INTO query_vector_index_outbox(operation, chunk_id, tenant_id, document_id, "
                "provider, model, dimension, embedding) SELECT 'upsert', new.chunk_id, "
                "new.tenant_id, new.document_id, new.provider, new.model, "
                "json_array_length(new.embedding), new.embedding "
                "WHERE json_valid(new.embedding) AND json_array_length(new.embedding) > 0 "
                "AND EXISTS (SELECT 1 FROM query_vector_index_state "
                "WHERE dimension=json_array_length(new.embedding)); END"
            )
        )

    @staticmethod
    def _ensure_dimension_table(connection: Any, table: str, dimension: int) -> None:
        table_existed = (
            connection.execute(
                sql_text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:table_name"),
                {"table_name": table},
            ).scalar_one_or_none()
            is not None
        )
        previous_version = connection.execute(
            sql_text("SELECT version FROM query_vector_index_state WHERE dimension=:dimension"),
            {"dimension": dimension},
        ).scalar_one_or_none()
        connection.execute(
            sql_text(
                f"CREATE VIRTUAL TABLE IF NOT EXISTS {table} USING vec0("
                "chunk_id TEXT PRIMARY KEY, "
                "tenant_id TEXT PARTITION KEY, "
                "document_id TEXT PARTITION KEY, "
                "provider TEXT, model TEXT, "
                f"embedding float[{dimension}] distance_metric=cosine)"
            )
        )
        if CanonicalSQLiteVectorIndex._dimension_index_needs_rebuild(
            table_existed=table_existed,
            previous_version=previous_version,
        ):
            connection.execute(sql_text(f"DELETE FROM {table}"))
            connection.execute(
                sql_text("DELETE FROM query_vector_index_documents WHERE dimension=:dimension"),
                {"dimension": dimension},
            )
        connection.execute(
            sql_text(
                "INSERT INTO query_vector_index_state(dimension, version) VALUES (:dimension, :version) "
                "ON CONFLICT(dimension) DO UPDATE SET version=excluded.version"
            ),
            {"dimension": dimension, "version": _INDEX_VERSION},
        )

    @staticmethod
    def _dimension_index_needs_rebuild(
        *, table_existed: bool, previous_version: int | None
    ) -> bool:
        """Rebuild indexed-document markers when the table/schema is missing or stale."""

        return not table_existed or previous_version != _INDEX_VERSION

    @staticmethod
    def _apply_pending_changes(
        connection: Any,
        *,
        tenant_id: uuid.UUID,
        document_ids: set[uuid.UUID],
    ) -> None:
        dimensions = [
            int(row[0])
            for row in connection.execute(
                sql_text("SELECT dimension FROM query_vector_index_state WHERE version=:version"),
                {"version": _INDEX_VERSION},
            ).all()
        ]
        for batch in CanonicalSQLiteVectorIndex._document_batches(document_ids):
            params: dict[str, Any] = {"tenant_id": tenant_id.hex}
            document_binds: list[str] = []
            for index, document_id in enumerate(batch):
                key = f"document_id_{index}"
                document_binds.append(f":{key}")
                params[key] = document_id.hex
            events = (
                connection.execute(
                    sql_text(
                        "SELECT id, operation, chunk_id, tenant_id, document_id, provider, model, "
                        "dimension, embedding FROM query_vector_index_outbox "
                        "WHERE tenant_id=:tenant_id AND "
                        "(operation='delete' OR document_id IN ("
                        + ", ".join(document_binds)
                        + ")) ORDER BY id"
                    ),
                    params,
                )
                .mappings()
                .all()
            )
            for event in events:
                dimension = int(event["dimension"])
                if dimension not in dimensions:
                    continue
                table = f"query_canonical_vec_{dimension}"
                connection.execute(
                    sql_text(f"DELETE FROM {table} WHERE chunk_id=:chunk_id"),
                    {"chunk_id": str(event["chunk_id"])},
                )
                if event["operation"] == "upsert" and event["embedding"]:
                    connection.execute(
                        sql_text(
                            f"INSERT INTO {table}(chunk_id, tenant_id, document_id, provider, model, embedding) "
                            "VALUES (:chunk_id, :tenant_id, :document_id, :provider, :model, "
                            "vec_f32(:embedding))"
                        ),
                        {
                            "chunk_id": str(event["chunk_id"]),
                            "tenant_id": str(event["tenant_id"]).replace("-", ""),
                            "document_id": str(event["document_id"]).replace("-", ""),
                            "provider": str(event["provider"] or ""),
                            "model": str(event["model"] or ""),
                            "embedding": str(event["embedding"]),
                        },
                    )
                connection.execute(
                    sql_text("DELETE FROM query_vector_index_outbox WHERE id=:event_id"),
                    {"event_id": int(event["id"])},
                )

    @staticmethod
    def _backfill_unindexed_documents(
        connection: Any,
        *,
        table: str,
        dimension: int,
        tenant_id: uuid.UUID,
        document_ids: set[uuid.UUID],
    ) -> None:
        for batch in CanonicalSQLiteVectorIndex._document_batches(document_ids):
            unindexed = (
                connection.execute(
                    sql_text(
                        "SELECT requested.value FROM json_each(:document_ids) AS requested "
                        "WHERE NOT EXISTS (SELECT 1 FROM query_vector_index_documents s "
                        "WHERE s.dimension=:dimension AND s.tenant_id=:tenant_id "
                        "AND s.document_id=requested.value AND s.version=:version)"
                    ),
                    {
                        "document_ids": json.dumps([doc_id.hex for doc_id in batch]),
                        "tenant_id": tenant_id.hex,
                        "dimension": dimension,
                        "version": _INDEX_VERSION,
                    },
                )
                .scalars()
                .all()
            )
            for document_id in unindexed:
                rows = (
                    connection.execute(
                        sql_text(
                            "SELECT ce.chunk_id, ce.tenant_id, ce.document_id, ce.provider, ce.model, ce.embedding "
                            "FROM chunk_embeddings ce "
                            "WHERE ce.tenant_id=:tenant_id AND ce.document_id=:document_id "
                            "AND json_valid(ce.embedding) AND json_array_length(ce.embedding)=:dimension"
                        ),
                        {
                            "tenant_id": tenant_id.hex,
                            "document_id": str(document_id),
                            "dimension": dimension,
                        },
                    )
                    .mappings()
                    .all()
                )
                for row in rows:
                    try:
                        connection.execute(
                            sql_text(f"DELETE FROM {table} WHERE chunk_id=:chunk_id"),
                            {"chunk_id": str(row["chunk_id"])},
                        )
                        connection.execute(
                            sql_text(
                                f"INSERT INTO {table}(chunk_id, tenant_id, document_id, provider, model, embedding) "
                                "VALUES (:chunk_id, :tenant_id, :document_id, :provider, :model, vec_f32(:embedding))"
                            ),
                            {
                                "chunk_id": str(row["chunk_id"]),
                                "tenant_id": str(row["tenant_id"]).replace("-", ""),
                                "document_id": str(row["document_id"]).replace("-", ""),
                                "provider": str(row["provider"] or ""),
                                "model": str(row["model"] or ""),
                                "embedding": str(row["embedding"]),
                            },
                        )
                    except Exception:  # noqa: BLE001
                        # Invalid legacy vector payloads are omitted from the
                        # derivative; the canonical exact path remains available.
                        logger.debug("Skipping an invalid canonical vector during index backfill.")
                connection.execute(
                    sql_text(
                        "INSERT INTO query_vector_index_documents(dimension, tenant_id, document_id, version) "
                        "VALUES (:dimension, :tenant_id, :document_id, :version) "
                        "ON CONFLICT(dimension, tenant_id, document_id) DO UPDATE SET version=excluded.version"
                    ),
                    {
                        "dimension": dimension,
                        "tenant_id": tenant_id.hex,
                        "document_id": str(document_id),
                        "version": _INDEX_VERSION,
                    },
                )

    @staticmethod
    def _document_batches(document_ids: set[uuid.UUID], size: int = 300) -> list[list[uuid.UUID]]:
        ordered = sorted(document_ids, key=str)
        return [ordered[index : index + size] for index in range(0, len(ordered), size)]
