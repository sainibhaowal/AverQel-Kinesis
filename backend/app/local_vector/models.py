"""
SQLite-local vector and full-text search models.

Replaces PostgreSQL pgvector + TSVECTOR with:
- sqlite-vec extension for vector similarity search
- SQLite FTS5 for BM25/keyword search
- Standard SQLite types (no PostgreSQL dialects)
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any, cast

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Mapped, mapped_column

from app.core.ids import generate_uuid7_with_fallback
from app.platform.database.base import Base

logger = logging.getLogger(__name__)


class LocalDocumentChunk(Base):
    """SQLite-local document chunk with FTS5 full-text search support."""

    __tablename__ = "local_document_chunks"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "document_id",
            "chunk_index",
            name="uq_local_chunks_tenant_document_index",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=generate_uuid7_with_fallback,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("local_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, nullable=False)
    char_end: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        name="metadata",
        nullable=False,
        server_default=text("'{}'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)


class LocalChunkEmbedding(Base):
    """SQLite-local chunk embedding using sqlite-vec virtual table.

    The actual vectors are stored in dimension-specific sqlite-vec tables
    (vec_chunks_<dimension>) or in the dimension-agnostic fallback table.
    """

    __tablename__ = "local_chunk_embeddings"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "chunk_id",
            name="uq_local_embeddings_tenant_chunk",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=generate_uuid7_with_fallback,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("local_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("local_document_chunks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(Text, nullable=False)
    dimension: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )


class LocalDocument(Base):
    """SQLite-local document model (simplified for local-first)."""

    __tablename__ = "local_documents"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "id",
            name="uq_local_documents_tenant_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=generate_uuid7_with_fallback,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        nullable=False,
        index=True,
    )
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(Text, nullable=False)
    storage_bucket: Mapped[str] = mapped_column(Text, nullable=False)
    storage_object_key: Mapped[str] = mapped_column(Text, nullable=False)
    is_deleted: Mapped[bool] = mapped_column(
        nullable=False,
        server_default=text("0"),
    )
    quarantined: Mapped[bool] = mapped_column(
        nullable=False,
        server_default=text("0"),
    )
    extraction_coverage_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )


# ---------------------------------------------------------------------------
# SQLite-vec and FTS5 DDL (run once at startup)
# ---------------------------------------------------------------------------

VEC_CHUNKS_DDL = """-- sqlite-vec tables are created lazily for each vector dimension."""

FTS_CHUNKS_DDL = """
-- FTS5 virtual table for full-text search
CREATE VIRTUAL TABLE IF NOT EXISTS fts_chunks USING fts5(
    chunk_id UNINDEXED,
    tenant_id UNINDEXED,
    document_id UNINDEXED,
    content,
    content=local_document_chunks,
    content_rowid=id,
    tokenize="porter unicode61"
);

-- Triggers to keep FTS5 in sync with local_document_chunks
CREATE TRIGGER IF NOT EXISTS fts_chunks_ai AFTER INSERT ON local_document_chunks BEGIN
    INSERT INTO fts_chunks(rowid, chunk_id, tenant_id, document_id, content)
    VALUES (new.id, new.id, new.tenant_id, new.document_id, new.content);
END;

CREATE TRIGGER IF NOT EXISTS fts_chunks_ad AFTER DELETE ON local_document_chunks BEGIN
    INSERT INTO fts_chunks(fts_chunks, rowid, chunk_id, tenant_id, document_id, content)
    VALUES ('delete', old.id, old.id, old.tenant_id, old.document_id, old.content);
END;

CREATE TRIGGER IF NOT EXISTS fts_chunks_au AFTER UPDATE ON local_document_chunks BEGIN
    INSERT INTO fts_chunks(fts_chunks, rowid, chunk_id, tenant_id, document_id, content)
    VALUES ('delete', old.id, old.id, old.tenant_id, old.document_id, old.content);
    INSERT INTO fts_chunks(rowid, chunk_id, tenant_id, document_id, content)
    VALUES (new.id, new.id, new.tenant_id, new.document_id, new.content);
END;
"""

LOCAL_TABLES_DDL = f"""
-- Ensure uuid extension (SQLite has built-in support via text)
-- sqlite-vec tables are created lazily to match each embedding model's width.
{VEC_CHUNKS_DDL}

-- FTS5 for keyword search
{FTS_CHUNKS_DDL}
"""


_SQLITE_VEC_PROBED = False
_SQLITE_VEC_PATH: str | None = None
_SQLITE_VEC_CONNECTION_INFO_KEY = "app.local_vector.sqlite_vec_loaded"
_VECTOR_TABLES_LOCK: Any = None
_INITIALIZED_VECTOR_ENGINES: set[int] = set()


def _get_vector_tables_lock() -> Any:
    global _VECTOR_TABLES_LOCK
    if _VECTOR_TABLES_LOCK is None:
        import threading

        _VECTOR_TABLES_LOCK = threading.Lock()
    return _VECTOR_TABLES_LOCK


def _resolve_sqlite_vec_path() -> str | None:
    global _SQLITE_VEC_PROBED, _SQLITE_VEC_PATH
    if _SQLITE_VEC_PROBED:
        return _SQLITE_VEC_PATH
    _SQLITE_VEC_PROBED = True
    try:
        import sqlite_vec

        _SQLITE_VEC_PATH = sqlite_vec.loadable_path()
    except Exception as exc:
        logger.info("sqlite_vec not available (%s); using local vec_chunks_fallback + FTS5", exc)
        _SQLITE_VEC_PATH = None
    return _SQLITE_VEC_PATH


def _ensure_sqlite_vec_loaded(conn: Any) -> bool:
    connection_info = getattr(conn, "info", None)
    if isinstance(connection_info, dict) and connection_info.get(_SQLITE_VEC_CONNECTION_INFO_KEY):
        return True
    vec_extension_path = _resolve_sqlite_vec_path()
    if not vec_extension_path:
        return False
    try:
        from sqlalchemy import text as sa_text

        conn.execute(sa_text("SELECT load_extension(:path)"), {"path": vec_extension_path})
        if isinstance(connection_info, dict):
            connection_info[_SQLITE_VEC_CONNECTION_INFO_KEY] = True
        return True
    except Exception as exc:
        logger.warning("Could not load sqlite_vec extension from %s: %s", vec_extension_path, exc)
        return False


def create_local_vector_tables(engine: Engine) -> None:
    """Create sqlite-vec and FTS5 virtual tables once per engine.

    Must be called after engine creation, before any queries.
    """
    engine_key = id(engine)
    if engine_key in _INITIALIZED_VECTOR_ENGINES:
        return
    with _get_vector_tables_lock():
        if engine_key in _INITIALIZED_VECTOR_ENGINES:
            return
        _create_local_vector_tables_impl(engine)
        _INITIALIZED_VECTOR_ENGINES.add(engine_key)


def _create_local_vector_tables_impl(engine: Engine) -> None:
    from sqlalchemy import text as sa_text

    from app.local_vector.models import LocalChunkEmbedding, LocalDocument, LocalDocumentChunk
    from app.platform.database.base import Base

    # First, create the regular SQLAlchemy tables
    Base.metadata.create_all(
        engine,
        tables=[
            cast(Table, LocalDocument.__table__),
            cast(Table, LocalDocumentChunk.__table__),
            cast(Table, LocalChunkEmbedding.__table__),
        ],
    )

    with engine.connect() as conn:
        # A vec0 virtual table has a fixed width. Keep vectors of arbitrary
        # model dimensions in separate tables, and always create the portable
        # fallback so indexes remain readable when the extension is absent.
        conn.execute(sa_text("""
            CREATE TABLE IF NOT EXISTS vec_chunks_fallback (
                chunk_id TEXT PRIMARY KEY,
                embedding BLOB NOT NULL
            );
        """))
        conn.commit()
        legacy_vec = conn.execute(
            sa_text("SELECT sql FROM sqlite_master WHERE type='table' AND name='vec_chunks'")
        ).scalar_one_or_none()
        if legacy_vec and "CREATE VIRTUAL TABLE" in str(legacy_vec).upper():
            if _ensure_sqlite_vec_loaded(conn):
                try:
                    conn.execute(
                        sa_text(
                            "INSERT OR REPLACE INTO vec_chunks_fallback(chunk_id, embedding) "
                            "SELECT chunk_id, embedding FROM vec_chunks"
                        )
                    )
                    conn.execute(
                        sa_text(
                            "CREATE VIRTUAL TABLE IF NOT EXISTS vec_chunks_384 USING vec0("
                            "chunk_id TEXT PRIMARY KEY, embedding float[384])"
                        )
                    )
                    conn.execute(
                        sa_text(
                            "INSERT OR REPLACE INTO vec_chunks_384(chunk_id, embedding) "
                            "SELECT chunk_id, embedding FROM vec_chunks"
                        )
                    )
                    conn.commit()
                except Exception as exc:  # noqa: BLE001
                    conn.rollback()
                    logger.warning(
                        "Could not copy legacy 384d SQLite vectors into the dynamic table: %s",
                        exc,
                    )

        # Create FTS5 virtual table (use SQLite's implicit integer rowid since id is UUID)
        conn.execute(sa_text("""
            CREATE VIRTUAL TABLE IF NOT EXISTS fts_chunks USING fts5(
                chunk_id UNINDEXED,
                tenant_id UNINDEXED,
                document_id UNINDEXED,
                content,
                content=local_document_chunks,
                tokenize="porter unicode61"
            );
        """))
        conn.commit()

        # Sync triggers
        conn.execute(sa_text("""
            CREATE TRIGGER IF NOT EXISTS fts_chunks_ai AFTER INSERT ON local_document_chunks BEGIN
                INSERT INTO fts_chunks(rowid, chunk_id, tenant_id, document_id, content)
                VALUES (new.rowid, new.id, new.tenant_id, new.document_id, new.content);
            END;
        """))
        conn.execute(sa_text("""
            CREATE TRIGGER IF NOT EXISTS fts_chunks_ad AFTER DELETE ON local_document_chunks BEGIN
                INSERT INTO fts_chunks(fts_chunks, rowid, chunk_id, tenant_id, document_id, content)
                VALUES ('delete', old.rowid, old.id, old.tenant_id, old.document_id, old.content);
            END;
        """))
        conn.execute(sa_text("""
            CREATE TRIGGER IF NOT EXISTS fts_chunks_au AFTER UPDATE ON local_document_chunks BEGIN
                INSERT INTO fts_chunks(fts_chunks, rowid, chunk_id, tenant_id, document_id, content)
                VALUES ('delete', old.rowid, old.id, old.tenant_id, old.document_id, old.content);
                INSERT INTO fts_chunks(rowid, chunk_id, tenant_id, document_id, content)
                VALUES (new.rowid, new.id, new.tenant_id, new.document_id, new.content);
            END;
        """))
        conn.commit()


def sync_fts_chunks(engine: Engine) -> None:
    """Rebuild FTS5 index from existing chunks (for migrations)."""
    from sqlalchemy import text as sa_text

    with engine.connect() as conn:
        conn.execute(sa_text("INSERT INTO fts_chunks(fts_chunks) VALUES('rebuild');"))
        conn.commit()


def insert_embedding(engine: Engine, chunk_id: str, embedding: list[float]) -> None:
    """Insert a vector into a dimension-specific sqlite-vec table and fallback."""
    import struct

    from sqlalchemy import text as sa_text

    dimension = len(embedding)
    if dimension <= 0:
        raise ValueError("An embedding vector must have at least one dimension")
    vec_bytes = struct.pack(f"{dimension}f", *embedding)
    vec_table = f"vec_chunks_{dimension}"

    with engine.connect() as conn:
        conn.execute(
            sa_text(
                "INSERT OR REPLACE INTO vec_chunks_fallback(chunk_id, embedding) "
                "VALUES (:chunk_id, :embedding)"
            ),
            {"chunk_id": chunk_id, "embedding": vec_bytes},
        )
        if _ensure_sqlite_vec_loaded(conn):
            exists = conn.execute(
                sa_text("SELECT 1 FROM sqlite_master WHERE name=:name"), {"name": vec_table}
            ).first()
            if not exists:
                conn.execute(
                    sa_text(
                        f"CREATE VIRTUAL TABLE {vec_table} USING vec0("
                        f"chunk_id TEXT PRIMARY KEY, embedding float[{dimension}])"
                    )
                )
            # Migrate matching vectors from the fallback store as this
            # dimension is first used; this keeps existing local indexes
            # searchable without requiring a destructive rebuild.
            conn.execute(
                sa_text(
                    f"INSERT OR REPLACE INTO {vec_table}(chunk_id, embedding) "
                    "SELECT chunk_id, embedding FROM vec_chunks_fallback "
                    f"WHERE length(embedding) = {dimension * 4}"
                )
            )
            conn.execute(
                sa_text(
                    f"INSERT OR REPLACE INTO {vec_table}(chunk_id, embedding) "
                    "VALUES (:chunk_id, :embedding)"
                ),
                {"chunk_id": chunk_id, "embedding": vec_bytes},
            )
        conn.commit()


def _cosine_distance(left: list[float], right: tuple[float, ...]) -> float:
    import math

    if len(left) != len(right) or not left:
        return 1.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm_l = math.sqrt(sum(a * a for a in left))
    norm_r = math.sqrt(sum(b * b for b in right))
    if norm_l <= 0.0 or norm_r <= 0.0:
        return 1.0
    return float(max(0.0, 1.0 - (dot / (norm_l * norm_r))))


def search_similar_chunks(
    engine: Engine,
    query_embedding: list[float],
    top_k: int,
    tenant_id: uuid.UUID | None = None,
    document_ids: list[uuid.UUID] | None = None,
) -> list[dict[str, Any]]:
    """Search for similar chunks using sqlite-vec KNN or pure-Python cosine fallback.

    Returns list of dicts with: chunk_id, distance, content, metadata
    """
    import struct

    from sqlalchemy import text as sa_text

    if not query_embedding:
        return []
    dimension = len(query_embedding)
    vec_bytes = struct.pack(f"{dimension}f", *query_embedding)
    vec_table = f"vec_chunks_{dimension}"

    with engine.connect() as conn:
        use_vec0 = (
            _ensure_sqlite_vec_loaded(conn)
            and conn.execute(
                sa_text("SELECT 1 FROM sqlite_master WHERE name=:name"), {"name": vec_table}
            ).first()
            is not None
        )
        params: dict[str, Any] = {}
        where_clauses = ["1=1"]
        if tenant_id:
            where_clauses.append("replace(ldc.tenant_id, '-', '') = :tenant_id_hex")
            params["tenant_id_hex"] = tenant_id.hex
        if document_ids:
            placeholders = ",".join([f":doc_id_{i}" for i in range(len(document_ids))])
            where_clauses.append(f"replace(ldc.document_id, '-', '') IN ({placeholders})")
            for i, doc_id in enumerate(document_ids):
                params[f"doc_id_{i}"] = doc_id.hex
        where_sql = " AND ".join(where_clauses)

        if use_vec0:
            params["query_vec"] = vec_bytes
            params["top_k"] = top_k
            sql = f"""
                SELECT
                    vc.chunk_id,
                    vc.embedding,
                    vec_distance_cosine(vc.embedding, :query_vec) as distance,
                    ldc.content,
                    ldc.metadata AS chunk_metadata,
                    ldc.chunk_index,
                    ldc.document_id,
                    ldc.tenant_id,
                    ldoc.filename
                FROM {vec_table} vc
                JOIN local_document_chunks ldc ON ldc.id = vc.chunk_id
                JOIN local_documents ldoc ON ldoc.id = ldc.document_id
                WHERE {where_sql}
                ORDER BY distance ASC LIMIT :top_k
            """
            result = conn.execute(sa_text(sql), params).mappings().all()
            return [dict(row) for row in result]

        # Legacy fixed-width table from pre-dynamic SQLite installs. Preserve
        # its 384d vectors until the user reindexes or queries them as 384d.
        fallback_exists = conn.execute(
            sa_text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vec_chunks_fallback'")
        ).first()
        legacy_exists = (
            dimension == 384
            and conn.execute(
                sa_text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vec_chunks'")
            ).first()
            is not None
        )
        selects: list[str] = []
        if fallback_exists:
            selects.append(f"""
            SELECT
                vc.chunk_id,
                vc.embedding,
                ldc.content,
                ldc.metadata AS chunk_metadata,
                ldc.chunk_index,
                ldc.document_id,
                ldc.tenant_id,
                ldoc.filename
            FROM vec_chunks_fallback vc
            JOIN local_document_chunks ldc ON replace(ldc.id, '-', '') = replace(vc.chunk_id, '-', '')
            JOIN local_documents ldoc ON replace(ldoc.id, '-', '') = replace(ldc.document_id, '-', '')
            WHERE {where_sql}
            """)
        if legacy_exists:
            selects.append("""
            SELECT vc.chunk_id, vc.embedding, ldc.content,
                   ldc.metadata AS chunk_metadata, ldc.chunk_index,
                   ldc.document_id, ldc.tenant_id, ldoc.filename
            FROM vec_chunks vc
            JOIN local_document_chunks ldc ON replace(ldc.id, '-', '') = replace(vc.chunk_id, '-', '')
            JOIN local_documents ldoc ON replace(ldoc.id, '-', '') = replace(ldc.document_id, '-', '')
            WHERE """ + where_sql)
        if not selects:
            return []
        rows = conn.execute(sa_text(" UNION ALL ".join(selects)), params).mappings().all()

    scored: list[dict[str, Any]] = []
    for row in rows:
        raw_blob = row["embedding"]
        if not isinstance(raw_blob, bytes | bytearray) or len(raw_blob) % 4 != 0:
            continue
        vec = struct.unpack(f"{len(raw_blob) // 4}f", raw_blob)
        if len(vec) != dimension:
            continue
        item = dict(row)
        item["distance"] = _cosine_distance(query_embedding, vec)
        scored.append(item)
    scored.sort(key=lambda item: float(item["distance"]))
    return scored[:top_k]


def search_bm25_chunks(
    engine: Engine,
    query: str,
    top_k: int,
    tenant_id: uuid.UUID | None = None,
    document_ids: list[uuid.UUID] | None = None,
) -> list[dict[str, Any]]:
    """Search chunks using FTS5 BM25 ranking."""
    from sqlalchemy import text as sa_text

    # Use FTS5's built-in BM25 ranking (external-content FTS5 joins via rowid)
    sql = """
        SELECT
            ldc.id AS chunk_id,
            bm25(fts_chunks) as rank_score,
            ldc.content,
            ldc.metadata AS chunk_metadata,
            ldc.chunk_index,
            ldc.document_id,
            ldc.tenant_id,
            ldoc.filename
        FROM fts_chunks
        JOIN local_document_chunks ldc ON ldc.rowid = fts_chunks.rowid
        JOIN local_documents ldoc ON replace(ldoc.id, '-', '') = replace(ldc.document_id, '-', '')
        WHERE fts_chunks MATCH :query
    """
    params: dict[str, Any] = {"query": query}

    if tenant_id:
        sql += " AND replace(ldc.tenant_id, '-', '') = :tenant_id_hex"
        params["tenant_id_hex"] = tenant_id.hex

    if document_ids:
        placeholders = ",".join([f":doc_id_{i}" for i in range(len(document_ids))])
        sql += f" AND replace(ldc.document_id, '-', '') IN ({placeholders})"
        for i, doc_id in enumerate(document_ids):
            params[f"doc_id_{i}"] = doc_id.hex

    sql += " ORDER BY rank_score ASC LIMIT :top_k"
    params["top_k"] = top_k

    with engine.connect() as conn:
        result = conn.execute(sa_text(sql), params).mappings().all()

    return [dict(row) for row in result]
