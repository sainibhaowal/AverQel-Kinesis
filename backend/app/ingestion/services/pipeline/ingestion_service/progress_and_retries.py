from __future__ import annotations

from typing import Any

from .shared import (
    EXTRACTION_FAILURE_TOTAL,
    WORKER_DEAD_LETTER_TOTAL,
    WORKER_RETRIES_TOTAL,
    Document,
    IngestionJob,
    RetryableIngestionError,
    logger,
    secrets,
    uuid,
)  # noqa: F401  # noqa: F401


class _IngestionProgressMixin:
    """Cohesive slice of IngestionService."""

    def compute_retry_delay(self, *, current_attempt: int) -> int:
        base = self.settings.ingestion_retry_backoff_seconds
        exponent = max(current_attempt - 1, 0)
        delay = base * (2**exponent)
        jitter = secrets.randbelow(max(base, 1) + 1)
        return int(delay + jitter)

    def _handle_failure(
        self,
        *,
        tenant_id: uuid.UUID,
        document: Document,
        job: IngestionJob,
        code: str,
        message: str,
        retryable: bool,
    ) -> None:
        # A failure can happen after SQLAlchemy has already marked the
        # transaction as failed (for example during a flush). Reset the
        # session before reading or mutating ORM objects so failure handling
        # can persist the retry/dead-letter state instead of raising a
        # secondary PendingRollbackError and leaving the job queued forever.
        try:
            self.db.rollback()
        except Exception:  # noqa: BLE001
            logger.debug("Ingestion failure rollback failed.", exc_info=True)

        EXTRACTION_FAILURE_TOTAL.labels(code=code).inc()
        if retryable and job.attempt_count < job.max_attempts:
            self.jobs.set_status(
                tenant_id=tenant_id,
                job=job,
                status="failed",
                error_code=code,
                error_message=message,
            )
            self.documents.set_status(tenant_id=tenant_id, document=document, status="failed")
            self.db.commit()
            self._publish_update(
                tenant_id,
                document.id,
                "failed",
                getattr(document, "processing_progress", 0),
            )
            WORKER_RETRIES_TOTAL.labels(stage="ingestion").inc()
            raise RetryableIngestionError(message)

        status = "dead_lettered" if retryable else "failed"
        self.jobs.set_status(
            tenant_id=tenant_id,
            job=job,
            status=status,
            error_code=code,
            error_message=message,
        )
        self.documents.set_status(
            tenant_id=tenant_id,
            document=document,
            status=status,
        )
        _ing_facade().add_user_notification(
            self.db,
            tenant_id=tenant_id,
            recipient_user_id=document.uploaded_by_user_id,
            event_domain="documents",
            event_type="document_ingestion_failed",
            title="Document processing needs attention",
            message=f"{document.filename[:350]} could not be processed. Open the document to review its status.",
            href=f"/dashboard/documents/{document.id}",
            resource_id=job.id,
            idempotency_key=f"ingestion:terminal:{job.id}",
        )
        _ing_facade().notify_platform_admins(
            self.db,
            event_domain="documents",
            event_type="document_ingestion_failed",
            title="Document processing failed",
            message=f"{document.filename[:350]} reached a terminal processing state ({status}).",
            href=f"/dashboard/admin/documents?document={document.id}",
            resource_id=job.id,
        )
        self.db.commit()
        self._publish_update(
            tenant_id,
            document.id,
            status,
            getattr(document, "processing_progress", 0),
        )
        if status == "dead_lettered":
            WORKER_DEAD_LETTER_TOTAL.labels(stage="ingestion").inc()

    async def set_processing_progress(
        self,
        *,
        tenant_id: uuid.UUID,
        document_id: uuid.UUID,
        progress: int,
        status: str | None = None,
    ) -> None:
        self.documents.set_processing_progress(
            tenant_id=tenant_id,
            document_id=document_id,
            progress=progress,
            status=status,
        )
        self.db.commit()
        # Emit signal for SSE
        if status:
            self._publish_update(tenant_id, document_id, status, progress)

    def _set_progress(
        self,
        *,
        tenant_id: uuid.UUID,
        document_id: uuid.UUID,
        progress: int,
        status: str,
    ) -> None:
        clamped = max(0, min(progress, 100))
        self.documents.set_processing_progress(
            tenant_id=tenant_id,
            document_id=document_id,
            progress=clamped,
            status=status,
        )
        self.db.commit()
        self._publish_update(tenant_id, document_id, status, clamped)

    def _scaled_progress(self, *, stage: str, current: int, total: int) -> int:
        start, end = self._STAGE_PROGRESS_RANGES.get(stage, (0, 100))
        if total <= 0:
            return start
        bounded_current = max(0, min(current, total))
        if bounded_current == 0:
            return start
        span = max(end - start, 1)
        return min(end, start + round((bounded_current / total) * span))

    def _normalize_pipeline_stage(self, status: str | None) -> str:
        normalized = (status or "queued").lower()
        if normalized in {"completed", "indexed"}:
            return "indexed"
        if normalized == "downloading":
            return "queued"
        if normalized in {"queued", "parsing", "chunking", "embedding"}:
            return normalized
        return "queued"

    def _compute_stage_progress(self, *, active_stage: str, overall_progress: int) -> int:
        start, end = self._STAGE_PROGRESS_RANGES.get(active_stage, (0, 100))
        if end <= start:
            return 100 if active_stage == "indexed" else 0
        normalized = max(start, min(overall_progress, end))
        return round(((normalized - start) / (end - start)) * 100)


def _ing_facade() -> Any:
    from app.ingestion.services.pipeline import ingestion_service as _m

    return _m
