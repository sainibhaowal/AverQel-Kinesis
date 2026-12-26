"""Document ingestion service package (façade preserving exact public API)."""

from __future__ import annotations

from .pipeline_execution import _IngestionPipelineExecutionMixin
from .progress_and_retries import _IngestionProgressMixin
from .shared import (
    EXTRACTION_FAILURE_TOTAL,
    EXTRACTION_FALLBACK_TOTAL,
    EXTRACTION_LOW_CONFIDENCE_TOTAL,
    EXTRACTION_METHOD_TOTAL,
    QUERY_PIPELINE_DURATION_SECONDS,
    UTC,
    WORKER_DEAD_LETTER_TOTAL,
    WORKER_JOB_TRANSITIONS_TOTAL,
    WORKER_RETRIES_TOTAL,
    WORKER_STAGE_DURATION_SECONDS,
    ApiError,
    AuthContext,
    ChunkEmbedding,
    ChunkingService,
    ChunksRepository,
    ClassificationService,
    Document,
    DocumentChunk,
    DocumentsRepository,
    DocumentStatusResult,
    EmbeddingService,
    ExtractionResult,
    ExtractorRouter,
    IdempotencyKeysRepository,
    IdempotencyService,
    IngestionJob,
    IngestionJobsRepository,
    LocalEmbeddingService,
    MalwareScanService,
    ParserService,
    Path,
    RetryableIngestionError,
    Session,
    Settings,
    StorageQuotaExceededError,
    StorageQuotaService,
    StorageService,
    StorageServiceError,
    UploadResult,
    _ensure_utc,
    add_user_notification,
    cast,
    confidence_band,
    dataclass,
    datetime,
    fallback_reasons,
    generate_uuid7_with_fallback,
    hashlib,
    json,
    logger,
    logging,
    make_storage_key,
    normalize_warnings,
    notify_platform_admins,
    observe_extraction_stage,
    os,
    publish_event_sync,
    redis,
    sanitize_document_text,
    secrets,
    sys,
    time,
    timedelta,
    timezone,
    uuid,
)  # noqa: F401  # noqa: F401
from .uploads_and_validation import _IngestionUploadsMixin


class IngestionService(
    _IngestionUploadsMixin, _IngestionPipelineExecutionMixin, _IngestionProgressMixin
):
    """IngestionService composed from cohesive domain mixins."""

    STALE_QUEUE_RECOVERY_AFTER = timedelta(minutes=2)

    _TEXT_LIKE_EXTENSIONS = frozenset({".txt", ".md"})

    _CODE_LIKE_EXTENSIONS = frozenset(
        {
            ".py",
            ".js",
            ".ts",
            ".java",
            ".go",
            ".rs",
            ".c",
            ".cpp",
            ".cs",
            ".php",
            ".rb",
            ".swift",
            ".kt",
            ".scala",
            ".sql",
            ".yaml",
            ".yml",
            ".json",
            ".xml",
            ".html",
            ".css",
            ".sh",
            ".toml",
            ".ini",
            ".cfg",
            ".log",
            ".csv",
            ".tsv",
            ".ipynb",
        }
    )

    _IMAGE_EXTENSIONS = frozenset(
        {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".webp", ".bmp", ".gif"}
    )

    _OOXML_EXTENSIONS = frozenset({".docx", ".pptx", ".xlsx"})

    _OOXML_EXTENSION_MIME_TYPES = {
        ".docx": frozenset(
            {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
        ),
        ".pptx": frozenset(
            {"application/vnd.openxmlformats-officedocument.presentationml.presentation"}
        ),
        ".xlsx": frozenset({"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}),
    }

    _LEGACY_OFFICE_EXTENSIONS = frozenset({".doc", ".ppt", ".xls"})

    _DOWNLOAD_TEXT_FALLBACK_EXTENSIONS = frozenset(
        {".pages", ".numbers", ".key", ".wps", ".dps", ".et"}
    )

    _ZIP_MIME_TYPES = frozenset(
        {"application/zip", "application/x-zip-compressed", "application/octet-stream"}
    )

    _GENERIC_BINARY_MIME_TYPES = frozenset(
        {
            "application/octet-stream",
            "application/x-empty",
            "application/x-ole-storage",
            "application/vnd.ms-office",
            "application/CDFV2",
            "application/x-cdf",
            "application/x-composite-document-file",
        }
    )

    _STAGE_PROGRESS_RANGES: dict[str, tuple[int, int]] = {
        "queued": (0, 5),
        "downloading": (5, 10),
        "parsing": (10, 30),
        "chunking": (30, 60),
        "embedding": (60, 95),
        "indexed": (95, 100),
        "completed": (95, 100),
        "failed": (0, 0),
        "dead_lettered": (0, 0),
    }


__all__ = [
    "ApiError",
    "AuthContext",
    "ChunkEmbedding",
    "ChunkingService",
    "ChunksRepository",
    "ClassificationService",
    "Document",
    "DocumentChunk",
    "DocumentStatusResult",
    "DocumentsRepository",
    "EXTRACTION_FAILURE_TOTAL",
    "EXTRACTION_FALLBACK_TOTAL",
    "EXTRACTION_LOW_CONFIDENCE_TOTAL",
    "EXTRACTION_METHOD_TOTAL",
    "EmbeddingService",
    "ExtractionResult",
    "ExtractorRouter",
    "IdempotencyKeysRepository",
    "IdempotencyService",
    "IngestionJob",
    "IngestionJobsRepository",
    "IngestionService",
    "LocalEmbeddingService",
    "MalwareScanService",
    "ParserService",
    "Path",
    "QUERY_PIPELINE_DURATION_SECONDS",
    "RetryableIngestionError",
    "Session",
    "Settings",
    "StorageQuotaExceededError",
    "StorageQuotaService",
    "StorageService",
    "StorageServiceError",
    "UTC",
    "UploadResult",
    "WORKER_DEAD_LETTER_TOTAL",
    "WORKER_JOB_TRANSITIONS_TOTAL",
    "WORKER_RETRIES_TOTAL",
    "WORKER_STAGE_DURATION_SECONDS",
    "_IngestionPipelineExecutionMixin",
    "_IngestionProgressMixin",
    "_IngestionUploadsMixin",
    "_ensure_utc",
    "add_user_notification",
    "cast",
    "confidence_band",
    "dataclass",
    "datetime",
    "fallback_reasons",
    "generate_uuid7_with_fallback",
    "hashlib",
    "json",
    "logger",
    "logging",
    "make_storage_key",
    "normalize_warnings",
    "notify_platform_admins",
    "observe_extraction_stage",
    "os",
    "publish_event_sync",
    "redis",
    "sanitize_document_text",
    "secrets",
    "sys",
    "time",
    "timedelta",
    "timezone",
    "uuid",
]
