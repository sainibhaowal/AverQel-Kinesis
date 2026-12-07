"""Persistent embedded ANN index over canonical SQLite chunk embeddings."""

from __future__ import annotations

import atexit
import hashlib
import json
import logging
import math
import os
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app.core.averqel_home import get_averqel_home

logger = logging.getLogger(__name__)
_LOCKS_GUARD = threading.Lock()
_INDEX_LOCKS: dict[str, threading.RLock] = {}
_SHARDS: dict[str, Any] = {}
_INDEX_VERSION = 1
_VECTOR_NAME = "embedding"
_OPTIMIZE_BATCH_SIZE = 256
_INDEXING_THRESHOLD_KB = 20_000


@dataclass(frozen=True, slots=True)
class EdgeVectorSearchResult:
    """ANN hits plus observable index state; chunk text is never stored in Edge."""

    hits: list[tuple[uuid.UUID, float]]
    indexed_vectors: int
    point_count: int

    @property
    def algorithm(self) -> str:
        # Edge can choose a direct scan for small or highly selective subsets.
        # Report index availability, not a claim about its internal per-query plan.
        return "hnsw_available" if self.indexed_vectors else "exact_small_index"


class CanonicalEdgeVectorIndex:
    """Use Qdrant Edge HNSW as a rebuildable derivative of canonical SQLite rows.

    Each provider/model/dimension identity has its own persistent Edge shard.
    SQLite owns the source vectors, lifecycle outbox, and indexed-document
    markers. Search results are only chunk IDs; Query reloads authorized text
    from SQLite before exposing evidence.
    """

    def __init__(self, db: Session, *, index_root: Path | None = None) -> None:
        self.db = db
        self.index_root = index_root or (get_averqel_home() / "cache" / "query-edge-index")

    def search(
        self,
        *,
        tenant_id: uuid.UUID,
        document_ids: set[uuid.UUID],
        query_vector: list[float],
        provider: str,
        model: str,
        top_k: int,
    ) -> EdgeVectorSearchResult | None:
        """Return scoped ANN hits, or None so the caller can use exact retrieval."""

        if not query_vector or not document_ids:
            return EdgeVectorSearchResult([], 0, 0)
        if self.db.get_bind().dialect.name != "sqlite":
            return None
        try:
            import qdrant_edge as edge
        except ImportError:
            return None

        dimension = len(query_vector)
        identity = self._identity(provider=provider, model=model, dimension=dimension)
        shard_path = self.index_root / identity
        lock = self._lock_for(str(shard_path))
        try:
            with lock:
                shard, shard_was_rebuilt = self._get_shard(edge, shard_path, dimension)
                connection = self.db.connection()
                with self.db.begin_nested():
                    self._ensure_outbox(connection)
                    self._ensure_identity_state(
                        connection,
                        identity=identity,
                        provider=provider,
                        model=model,
                        dimension=dimension,
                    )
                    if shard_was_rebuilt:
                        connection.execute(
                            sql_text(
                                "DELETE FROM query_edge_vector_index_documents "
                                "WHERE identity_key=:identity"
                            ),
                            {"identity": identity},
                        )
                pending = self._apply_pending_changes(connection, identity=identity, shard=shard)
                self._backfill_unindexed_documents(
                    connection,
                    identity=identity,
                    tenant_id=tenant_id,
                    document_ids=document_ids,
                    provider=provider,
                    model=model,
                    dimension=dimension,
                    shard=shard,
                    edge=edge,
                )
                # Updates that raced with the backfill are applied after it, so
                # their newest value or deletion wins before this query runs.
                pending += self._apply_pending_changes(connection, identity=identity, shard=shard)
                shard_info = shard.info()
                indexing_threshold_vectors = max(
                    1,
                    math.ceil((_INDEXING_THRESHOLD_KB * 1024) / (dimension * 4)),
                )
                unindexed_vectors = max(
                    0, shard_info.points_count - shard_info.indexed_vectors_count
                )
                should_optimize = unindexed_vectors >= indexing_threshold_vectors or pending >= max(
                    _OPTIMIZE_BATCH_SIZE, indexing_threshold_vectors
                )
                if should_optimize:
                    shard.optimize()
                shard.flush()

                candidate_limit = min(max(top_k, top_k * 4), max(top_k, 1000))
                search_params = edge.SearchParams(hnsw_ef=min(max(candidate_limit * 4, 64), 1024))
                query = edge.QueryRequest(
                    query=edge.Query.Nearest(query_vector, using=_VECTOR_NAME),
                    limit=max(1, candidate_limit),
                    with_payload=False,
                    with_vector=False,
                    filter=edge.Filter(
                        must=[
                            edge.FieldCondition(
                                key="tenant_id", match=edge.MatchValue(value=tenant_id.hex)
                            ),
                            edge.FieldCondition(
                                key="document_id",
                                match=edge.MatchAny(
                                    any=[document_id.hex for document_id in document_ids]
                                ),
                            ),
                            edge.FieldCondition(
                                key="provider", match=edge.MatchValue(value=provider)
                            ),
                            edge.FieldCondition(key="model", match=edge.MatchValue(value=model)),
                        ]
                    ),
                    params=search_params,
                )
                scored = shard.query(query)
                hits: list[tuple[uuid.UUID, float]] = []
                for result in scored:
                    try:
                        chunk_id = uuid.UUID(str(result.id))
                        similarity = float(result.score)
                    except (TypeError, ValueError, AttributeError):
                        continue
                    if math.isfinite(similarity):
                        hits.append((chunk_id, max(0.0, min(1.0, similarity))))
                info = shard.info()
                return EdgeVectorSearchResult(
                    hits=hits,
                    indexed_vectors=int(info.indexed_vectors_count),
                    point_count=int(info.points_count),
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Embedded ANN search failed; using canonical exact retrieval (%s)",
                type(exc).__name__,
            )
            return None

    @staticmethod
    def _identity(*, provider: str, model: str, dimension: int) -> str:
        raw = json.dumps(
            [_INDEX_VERSION, provider, model, dimension],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def _lock_for(path: str) -> threading.RLock:
        with _LOCKS_GUARD:
            return _INDEX_LOCKS.setdefault(path, threading.RLock())

    @staticmethod
    def _get_shard(edge: Any, path: Path, dimension: int) -> tuple[Any, bool]:
        key = str(path)
        shard = _SHARDS.get(key)
        if shard is not None:
            return shard, False
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.parent.chmod(0o700)
        was_rebuilt = False
        if path.exists() and any(path.iterdir()):
            try:
                shard = edge.EdgeShard.load(key)
            except Exception:  # noqa: BLE001
                # The canonical SQLite rows can reconstruct this derivative.
                # Preserve the old directory for diagnosis instead of deleting it.
                quarantine = path.with_name(f"{path.name}.unusable-{uuid.uuid4().hex}")
                path.rename(quarantine)
                was_rebuilt = True
        else:
            was_rebuilt = True
        if was_rebuilt:
            path.mkdir(mode=0o700, exist_ok=True)
            path.chmod(0o700)
            config = edge.EdgeConfig(
                vectors={
                    _VECTOR_NAME: edge.EdgeVectorParams(
                        size=dimension,
                        distance=edge.Distance.Cosine,
                    )
                },
                max_search_threads=max(1, min(os.cpu_count() or 1, 4)),
                optimizers=edge.EdgeOptimizersConfig(indexing_threshold=_INDEXING_THRESHOLD_KB),
            )
            shard = edge.EdgeShard.create(key, config)
            for field in ("tenant_id", "document_id", "provider", "model"):
                shard.update(
                    edge.UpdateOperation.create_field_index(field, edge.PayloadSchemaType.Keyword)
                )
        _SHARDS[key] = shard
        return shard, was_rebuilt

    @staticmethod
    def _ensure_outbox(connection: Any) -> None:
        connection.execute(
            sql_text(
                "CREATE TABLE IF NOT EXISTS query_edge_vector_index_state ("
                "identity_key TEXT PRIMARY KEY, provider TEXT NOT NULL, model TEXT NOT NULL, "
                "dimension INTEGER NOT NULL, version INTEGER NOT NULL)"
            )
        )
        connection.execute(
            sql_text(
                "CREATE TABLE IF NOT EXISTS query_edge_vector_index_outbox ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, identity_key TEXT NOT NULL, "
                "operation TEXT NOT NULL, chunk_id TEXT NOT NULL, tenant_id TEXT NOT NULL, "
                "document_id TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL, "
                "embedding TEXT)"
            )
        )
        connection.execute(
            sql_text(
                "CREATE INDEX IF NOT EXISTS query_edge_vector_index_outbox_identity_id_idx "
                "ON query_edge_vector_index_outbox(identity_key, id)"
            )
        )
        connection.execute(
            sql_text(
                "CREATE TABLE IF NOT EXISTS query_edge_vector_index_documents ("
                "identity_key TEXT NOT NULL, tenant_id TEXT NOT NULL, document_id TEXT NOT NULL, "
                "version INTEGER NOT NULL, PRIMARY KEY(identity_key, tenant_id, document_id))"
            )
        )
        connection.execute(
            sql_text(
                "CREATE TRIGGER IF NOT EXISTS query_edge_vector_index_ai "
                "AFTER INSERT ON chunk_embeddings WHEN json_valid(new.embedding) "
                "AND json_array_length(new.embedding)>0 BEGIN "
                "INSERT INTO query_edge_vector_index_outbox(identity_key,operation,chunk_id,tenant_id,"
                "document_id,provider,model,embedding) SELECT identity_key,'upsert',new.chunk_id,"
                "new.tenant_id,new.document_id,new.provider,new.model,new.embedding "
                "FROM query_edge_vector_index_state WHERE provider=new.provider AND model=new.model "
                "AND dimension=json_array_length(new.embedding); END"
            )
        )
        connection.execute(
            sql_text(
                "CREATE TRIGGER IF NOT EXISTS query_edge_vector_index_ad "
                "AFTER DELETE ON chunk_embeddings WHEN json_valid(old.embedding) "
                "AND json_array_length(old.embedding)>0 BEGIN "
                "INSERT INTO query_edge_vector_index_outbox(identity_key,operation,chunk_id,tenant_id,"
                "document_id,provider,model,embedding) SELECT identity_key,'delete',old.chunk_id,"
                "old.tenant_id,old.document_id,old.provider,old.model,NULL "
                "FROM query_edge_vector_index_state WHERE provider=old.provider AND model=old.model "
                "AND dimension=json_array_length(old.embedding); END"
            )
        )
        connection.execute(
            sql_text(
                "CREATE TRIGGER IF NOT EXISTS query_edge_vector_index_au "
                "AFTER UPDATE OF embedding,provider,model,tenant_id,document_id ON chunk_embeddings BEGIN "
                "INSERT INTO query_edge_vector_index_outbox(identity_key,operation,chunk_id,tenant_id,"
                "document_id,provider,model,embedding) SELECT identity_key,'delete',old.chunk_id,"
                "old.tenant_id,old.document_id,old.provider,old.model,NULL "
                "FROM query_edge_vector_index_state WHERE json_valid(old.embedding) "
                "AND provider=old.provider AND model=old.model "
                "AND dimension=json_array_length(old.embedding); "
                "INSERT INTO query_edge_vector_index_outbox(identity_key,operation,chunk_id,tenant_id,"
                "document_id,provider,model,embedding) SELECT identity_key,'upsert',new.chunk_id,"
                "new.tenant_id,new.document_id,new.provider,new.model,new.embedding "
                "FROM query_edge_vector_index_state WHERE json_valid(new.embedding) "
                "AND json_array_length(new.embedding)>0 AND provider=new.provider AND model=new.model "
                "AND dimension=json_array_length(new.embedding); END"
            )
        )

    @staticmethod
    def _ensure_identity_state(
        connection: Any,
        *,
        identity: str,
        provider: str,
        model: str,
        dimension: int,
    ) -> None:
        old_identities = (
            connection.execute(
                sql_text(
                    "SELECT identity_key FROM query_edge_vector_index_state "
                    "WHERE provider=:provider AND model=:model AND dimension=:dimension "
                    "AND identity_key<>:identity"
                ),
                {
                    "provider": provider,
                    "model": model,
                    "dimension": dimension,
                    "identity": identity,
                },
            )
            .scalars()
            .all()
        )
        for old_identity in old_identities:
            connection.execute(
                sql_text("DELETE FROM query_edge_vector_index_outbox WHERE identity_key=:identity"),
                {"identity": old_identity},
            )
            connection.execute(
                sql_text(
                    "DELETE FROM query_edge_vector_index_documents WHERE identity_key=:identity"
                ),
                {"identity": old_identity},
            )
            connection.execute(
                sql_text("DELETE FROM query_edge_vector_index_state WHERE identity_key=:identity"),
                {"identity": old_identity},
            )
        connection.execute(
            sql_text(
                "INSERT INTO query_edge_vector_index_state(identity_key,provider,model,dimension,version) "
                "VALUES (:identity,:provider,:model,:dimension,:version) "
                "ON CONFLICT(identity_key) DO UPDATE SET version=excluded.version"
            ),
            {
                "identity": identity,
                "provider": provider,
                "model": model,
                "dimension": dimension,
                "version": _INDEX_VERSION,
            },
        )

    @staticmethod
    def _apply_pending_changes(connection: Any, *, identity: str, shard: Any) -> int:
        events = (
            connection.execute(
                sql_text(
                    "SELECT id,operation,chunk_id,tenant_id,document_id,provider,model,embedding "
                    "FROM query_edge_vector_index_outbox WHERE identity_key=:identity ORDER BY id"
                ),
                {"identity": identity},
            )
            .mappings()
            .all()
        )
        if not events:
            return 0
        import qdrant_edge as edge

        for event in events:
            point_id = str(uuid.UUID(str(event["chunk_id"])))
            if event["operation"] == "delete":
                shard.update(edge.UpdateOperation.delete_points([point_id]))
                continue
            try:
                vector = json.loads(str(event["embedding"]))
                dimension = len(vector)
                if (
                    not isinstance(vector, list)
                    or not vector
                    or not all(math.isfinite(float(value)) for value in vector)
                ):
                    raise ValueError("invalid vector payload")
                point = edge.Point(
                    id=point_id,
                    vector={_VECTOR_NAME: [float(value) for value in vector]},
                    payload={
                        "tenant_id": str(event["tenant_id"]).replace("-", ""),
                        "document_id": str(event["document_id"]).replace("-", ""),
                        "provider": str(event["provider"]),
                        "model": str(event["model"]),
                        "dimension": dimension,
                    },
                )
                shard.update(edge.UpdateOperation.upsert_points([point]))
            except (TypeError, ValueError, json.JSONDecodeError):
                shard.update(edge.UpdateOperation.delete_points([point_id]))
        shard.flush()
        connection.execute(
            sql_text("DELETE FROM query_edge_vector_index_outbox WHERE identity_key=:identity"),
            {"identity": identity},
        )
        return len(events)

    @staticmethod
    def _backfill_unindexed_documents(
        connection: Any,
        *,
        identity: str,
        tenant_id: uuid.UUID,
        document_ids: set[uuid.UUID],
        provider: str,
        model: str,
        dimension: int,
        shard: Any,
        edge: Any,
    ) -> int:
        count = 0
        for batch in CanonicalEdgeVectorIndex._document_batches(document_ids):
            requested = json.dumps([document_id.hex for document_id in batch])
            unindexed = (
                connection.execute(
                    sql_text(
                        "SELECT requested.value FROM json_each(:document_ids) AS requested "
                        "WHERE NOT EXISTS (SELECT 1 FROM query_edge_vector_index_documents marker "
                        "WHERE marker.identity_key=:identity AND marker.tenant_id=:tenant_id "
                        "AND marker.document_id=requested.value AND marker.version=:version)"
                    ),
                    {
                        "document_ids": requested,
                        "identity": identity,
                        "tenant_id": tenant_id.hex,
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
                            "SELECT chunk_id,tenant_id,document_id,provider,model,embedding "
                            "FROM chunk_embeddings WHERE tenant_id=:tenant_id AND document_id=:document_id "
                            "AND provider=:provider AND model=:model AND json_valid(embedding) "
                            "AND json_array_length(embedding)=:dimension"
                        ),
                        {
                            "tenant_id": tenant_id.hex,
                            "document_id": str(document_id),
                            "provider": provider,
                            "model": model,
                            "dimension": dimension,
                        },
                    )
                    .mappings()
                    .all()
                )
                points = []
                for row in rows:
                    try:
                        vector = json.loads(str(row["embedding"]))
                        if (
                            not isinstance(vector, list)
                            or len(vector) != dimension
                            or not all(math.isfinite(float(value)) for value in vector)
                        ):
                            continue
                        points.append(
                            edge.Point(
                                id=str(uuid.UUID(str(row["chunk_id"]))),
                                vector={_VECTOR_NAME: [float(value) for value in vector]},
                                payload={
                                    "tenant_id": str(row["tenant_id"]).replace("-", ""),
                                    "document_id": str(row["document_id"]).replace("-", ""),
                                    "provider": str(row["provider"]),
                                    "model": str(row["model"]),
                                    "dimension": dimension,
                                },
                            )
                        )
                    except (TypeError, ValueError, json.JSONDecodeError):
                        logger.debug("Skipping an invalid canonical vector during ANN backfill.")
                for index in range(0, len(points), 256):
                    shard.update(edge.UpdateOperation.upsert_points(points[index : index + 256]))
                connection.execute(
                    sql_text(
                        "INSERT INTO query_edge_vector_index_documents(identity_key,tenant_id,document_id,version) "
                        "VALUES (:identity,:tenant_id,:document_id,:version) "
                        "ON CONFLICT(identity_key,tenant_id,document_id) DO UPDATE SET version=excluded.version"
                    ),
                    {
                        "identity": identity,
                        "tenant_id": tenant_id.hex,
                        "document_id": str(document_id),
                        "version": _INDEX_VERSION,
                    },
                )
                count += len(points)
        if count:
            shard.flush()
        return count

    @staticmethod
    def _document_batches(document_ids: set[uuid.UUID], size: int = 300) -> list[list[uuid.UUID]]:
        ordered = sorted(document_ids, key=str)
        return [ordered[index : index + size] for index in range(0, len(ordered), size)]


def close_edge_shards() -> None:
    """Flush persistent Edge shards during a normal backend shutdown."""

    for shard in list(_SHARDS.values()):
        try:
            shard.close()
        except Exception:  # noqa: BLE001
            logger.debug("Could not close a Qdrant Edge shard cleanly.")
    _SHARDS.clear()


atexit.register(close_edge_shards)
