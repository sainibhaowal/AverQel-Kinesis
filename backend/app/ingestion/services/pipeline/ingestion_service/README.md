# `ingestion_service` Package

Façade package composing `IngestionService` (split from `ingestion_service.py`). All callers continue importing `IngestionService`, `UploadResult`, `DocumentStatusResult`, `RetryableIngestionError`, and `make_storage_key` from `app.ingestion.services.pipeline.ingestion_service`.

## Structure

| Module | LOC | Responsibility |
| --- | --- | --- |
| `__init__.py` | 105 | Composes `IngestionService` from the three cohesive mixins and re-exports shared types/helpers. |
| `shared.py` | 135 | `_ensure_utc`, `RetryableIngestionError`, `UploadResult`, `DocumentStatusResult`, and `make_storage_key`. |
| `uploads_and_validation.py` | 634 | `_IngestionUploadsMixin`: upload ingestion, MIME sniffing/validation, queue selection, classification rules, and document status/list queries. |
| `pipeline_execution.py` | 889 | `_IngestionPipelineExecutionMixin`: `process_ingestion_job`, checkpoint resumption, stale queued recovery, text extraction, chunk mode selection, and status updates. |
| `progress_and_retries.py` | 170 | `_IngestionProgressMixin`: retry backoff computation, failure handling, stage normalization, and progress scaling. |
