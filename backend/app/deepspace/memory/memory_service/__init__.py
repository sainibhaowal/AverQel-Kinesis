"""MemoryService package (façade preserving exact class & import parity)."""

from __future__ import annotations

from .lifecycle import MemoryServiceLifecycleMixin
from .retrieval import MemoryServiceRetrievalMixin
from .shared import (
    MAX_AUTO_MEMORY_CANDIDATES,
    MAX_MEMORY_RETRIEVAL_ITEMS,
    MEMORY_DECAY_HALF_LIFE_DAYS,
    MEMORY_EMBEDDING_VERSION,
    MEMORY_SCHEMA_VERSION,
    MEMORY_STATUS_ACTIVE,
    MEMORY_STATUS_ARCHIVED,
    MEMORY_STATUS_PENDING,
    SESSION_MEMORY_RETENTION_DAYS,
    UTC,
    AgentMemory,
    AgentMemoryPreferences,
    AgentTodo,
    Any,
    Awaitable,
    Callable,
    EmbeddingService,
    Literal,
    Session,
    StorageLifecycleService,
    StorageQuotaService,
    TodoService,
    and_,
    case,
    datetime,
    delete,
    generate_uuid7_with_fallback,
    get_settings,
    hashlib,
    json,
    logger,
    logging,
    math,
    or_,
    re,
    select,
    timedelta,
)  # noqa: F401
from .storage import MemoryServiceStorageMixin


class MemoryService(
    MemoryServiceStorageMixin,
    MemoryServiceRetrievalMixin,
    MemoryServiceLifecycleMixin,
):

    def __init__(self, db: Session, settings: Any | None = None):
        self.db = db
        self.settings = settings


__all__ = [
    "AgentMemory",
    "AgentMemoryPreferences",
    "AgentTodo",
    "Any",
    "Awaitable",
    "Callable",
    "EmbeddingService",
    "Literal",
    "MAX_AUTO_MEMORY_CANDIDATES",
    "MAX_MEMORY_RETRIEVAL_ITEMS",
    "MEMORY_DECAY_HALF_LIFE_DAYS",
    "MEMORY_EMBEDDING_VERSION",
    "MEMORY_SCHEMA_VERSION",
    "MEMORY_STATUS_ACTIVE",
    "MEMORY_STATUS_ARCHIVED",
    "MEMORY_STATUS_PENDING",
    "MemoryService",
    "MemoryServiceLifecycleMixin",
    "MemoryServiceRetrievalMixin",
    "MemoryServiceStorageMixin",
    "SESSION_MEMORY_RETENTION_DAYS",
    "Session",
    "StorageLifecycleService",
    "StorageQuotaService",
    "TodoService",
    "UTC",
    "and_",
    "case",
    "datetime",
    "delete",
    "generate_uuid7_with_fallback",
    "get_settings",
    "hashlib",
    "json",
    "logger",
    "logging",
    "math",
    "or_",
    "re",
    "select",
    "timedelta",
]
