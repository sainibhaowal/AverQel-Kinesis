from __future__ import annotations

from typing import Any

from .shared import (
    EXTRACTION_FALLBACK_TOTAL,
    EXTRACTION_LOW_CONFIDENCE_TOTAL,
    EXTRACTION_METHOD_TOTAL,
    QUERY_PIPELINE_DURATION_SECONDS,
    UTC,
    WORKER_JOB_TRANSITIONS_TOTAL,
    WORKER_STAGE_DURATION_SECONDS,
    ApiError,
    ChunkEmbedding,
    Document,
    DocumentChunk,
    ExtractionResult,
    IngestionJob,
    StorageServiceError,
    UploadResult,
    _ensure_utc,
    confidence_band,
    datetime,
    fallback_reasons,
    generate_uuid7_with_fallback,
    json,
    logger,
    normalize_warnings,
    observe_extraction_stage,
    publish_event_sync,
    sanitize_document_text,
    time,
    uuid,
)  # noqa: F401  # noqa: F401


class _IngestionPipelineExecutionMixin:
    """Cohesive slice of IngestionService."""

    def resume_document_from_checkpoint(
        self, *, tenant_id: uuid.UUID, document_id: uuid.UUID, user_id: uuid.UUID | None = None
    ) -> UploadResult:
        document = self.get_document(tenant_id=tenant_id, document_id=document_id, user_id=user_id)
        job = self.jobs.get_by_document_id(tenant_id=tenant_id, document_id=document_id)
        if job is None:
            raise ApiError(
                code="INGESTION_RECOVERY_UNAVAILABLE",
                message="No ingestion job exists for this document.",
                status_code=409,
            )
        total = self.chunks.count_by_document_id(tenant_id=tenant_id, document_id=document_id)
        embedded = len(
            self.chunks.get_embedded_chunk_ids(tenant_id=tenant_id, document_id=document_id)
        )
        if total == 0 or embedded >= total:
            raise ApiError(
                code="INGESTION_RECOVERY_UNAVAILABLE",
                message="There is no incomplete embedding checkpoint to resume.",
                status_code=409,
            )
        active = {"queued", "downloading", "parsing", "chunking", "embedding"}
        stale = (
            job.status in active
            and datetime.now(tz=UTC)
            - max(_ensure_utc(job.updated_at), _ensure_utc(document.updated_at))
            >= self.STALE_QUEUE_RECOVERY_AFTER
        )
        if job.status in active and not stale:
            raise ApiError(
                code="INGESTION_JOB_ACTIVE",
                message="Ingestion is still active; resume becomes available if the worker stops making progress.",
                status_code=409,
            )
        self.jobs.set_status(tenant_id=tenant_id, job=job, status="queued")
        self.jobs.set_checkpoint(tenant_id=tenant_id, job=job, stage="embedding", cursor=embedded)
        self.jobs.increment_resume_count(tenant_id=tenant_id, job=job)
        document.status = "embedding"
        document.processing_progress = max(
            document.processing_progress,
            self._scaled_progress(stage="embedding", current=embedded, total=total),
        )
        self.db.commit()
        self._enqueue_ingestion(
            job_id=job.id,
            tenant_id=tenant_id,
            queue=self._choose_ingestion_queue(document.filename),
        )
        self._publish_update(tenant_id, document.id, "embedding", document.processing_progress)
        return UploadResult(document_id=document.id, status="queued", ingestion_job_id=job.id)

    def _recover_stale_queued_job_if_needed(
        self,
        *,
        tenant_id: uuid.UUID,
        document: Document,
        job: IngestionJob,
    ) -> None:
        if document.status != "queued" or job.status != "queued":
            return
        if document.processing_progress > 0 or job.attempt_count > 0:
            return
        now = datetime.now(tz=UTC)
        last_update = max(document.updated_at, job.updated_at)
        if now - last_update < self.STALE_QUEUE_RECOVERY_AFTER:
            return

        queue_name = self._choose_ingestion_queue(document.filename)
        job.updated_at = now
        document.updated_at = now
        self.db.commit()
        self._enqueue_ingestion(
            job_id=job.id,
            tenant_id=tenant_id,
            queue=queue_name,
        )
        self._publish_update(
            tenant_id,
            document.id,
            "queued",
            getattr(document, "processing_progress", 0),
        )

    def _publish_update(
        self, tenant_id: uuid.UUID, document_id: uuid.UUID, status: str, progress: int
    ) -> None:
        """Broadcast update via Redis PubSub for real-time SSE."""
        redis_client = getattr(self, "redis", None)
        if redis_client is None:
            return
        active_stage = self._normalize_pipeline_stage(status)
        try:
            document = self.documents.get_by_id(
                tenant_id=tenant_id,
                document_id=document_id,
            )
            if document is None:
                return
        except Exception:
            logger.warning("Failed to load document status for Redis update", exc_info=True)
            return
        published_status = document.status or status
        published_progress = document.processing_progress
        active_stage = self._normalize_pipeline_stage(published_status)
        message = json.dumps(
            {
                "document_id": str(document_id),
                "status": published_status,
                "progress": published_progress,
                "active_stage": active_stage,
                "stage_progress": self._compute_stage_progress(
                    active_stage=active_stage,
                    overall_progress=published_progress,
                ),
                "updated_at": (
                    document.updated_at.isoformat() if document.updated_at is not None else None
                ),
            }
        )
        try:
            redis_client.publish(
                f"document_updates:{tenant_id}:{document.uploaded_by_user_id}",
                message,
            )
            publish_event_sync(
                redis_client,
                tenant_id=tenant_id,
                user_id=document.uploaded_by_user_id,
                event_type="document.status.updated",
                resource="documents",
                data={
                    "document_id": str(document_id),
                    "status": published_status,
                    "progress": published_progress,
                    "active_stage": active_stage,
                    "stage_progress": self._compute_stage_progress(
                        active_stage=active_stage,
                        overall_progress=published_progress,
                    ),
                },
            )
            # Delivery is best-effort and isolated from the ingestion commit;
            # the webhook worker owns retries and circuit disabling.
            from app.documents.workers.tasks_webhooks import dispatch_document_webhooks

            webhook_type = (
                "document.indexed"
                if published_status in {"indexed", "completed"}
                else (
                    "document.failed"
                    if published_status in {"failed", "dead_lettered"}
                    else "document.status.updated"
                )
            )
            dispatch_document_webhooks.delay(
                tenant_id=str(tenant_id),
                event={
                    "event_id": str(uuid.uuid4()),
                    "type": webhook_type,
                    "resource": "documents",
                    "data": {
                        "document_id": str(document_id),
                        "status": published_status,
                        "progress": published_progress,
                    },
                },
            )
        except Exception:
            logger.warning("Failed to publish real-time update to Redis", exc_info=True)

    def process_ingestion_job(self, *, tenant_id: uuid.UUID, job_id: uuid.UUID) -> None:
        overall_start = time.perf_counter()
        job = self.jobs.get_by_id(tenant_id=tenant_id, job_id=job_id)
        if job is None:
            logger.warning("ingestion job not found", extra={"job_id": str(job_id)})
            return
        document = self.documents.get_by_id(tenant_id=tenant_id, document_id=job.document_id)
        if document is None:
            self.jobs.set_status(
                tenant_id=tenant_id,
                job=job,
                status="dead_lettered",
                error_code="DOCUMENT_NOT_FOUND",
                error_message="Related document is missing.",
            )
            self.db.commit()
            return

        latest_job = self.jobs.get_by_document_id(tenant_id=tenant_id, document_id=document.id)
        if latest_job is not None and latest_job.id != job.id:
            self.jobs.set_status(
                tenant_id=tenant_id,
                job=job,
                status="failed",
                error_code="SUPERSEDED_JOB",
                error_message="A newer ingestion job exists for this document.",
            )
            self.db.commit()
            return

        if document.status == "indexed":
            self.jobs.set_status(
                tenant_id=tenant_id,
                job=job,
                status="indexed",
            )
            self.db.commit()
            return

        self.jobs.increment_attempt(tenant_id=tenant_id, job=job)

        if getattr(job, "checkpoint_stage", None) == "embedding":
            # Checkpoint recovery can fail before its first batch commits. Keep
            # the attempt durable so retry/dead-letter limits remain correct.
            self.db.commit()
            self._resume_embedding_checkpoint(tenant_id=tenant_id, document=document, job=job)
            return

        try:
            stage_start = time.perf_counter()
            self.jobs.set_status(tenant_id=tenant_id, job=job, status="downloading")
            self._set_progress(
                tenant_id=tenant_id,
                document_id=document.id,
                status="downloading",
                progress=5,
            )
            payload = self.storage.get_bytes(
                bucket=document.storage_bucket,
                object_key=document.storage_object_key,
            )
            WORKER_STAGE_DURATION_SECONDS.labels(stage="downloading").observe(
                time.perf_counter() - stage_start
            )
            WORKER_JOB_TRANSITIONS_TOTAL.labels(stage="downloading", status="success").inc()

            stage_start = time.perf_counter()
            self.jobs.set_status(tenant_id=tenant_id, job=job, status="parsing")
            self._set_progress(
                tenant_id=tenant_id,
                document_id=document.id,
                status="parsing",
                progress=10,
            )
            extraction = self._extract_document_text(
                tenant_id=tenant_id,
                filename=document.filename,
                content_type=document.content_type,
                payload=payload,
            )
            extraction.warnings = normalize_warnings(extraction.warnings)
            EXTRACTION_METHOD_TOTAL.labels(method=extraction.extraction_method).inc()
            for path, reason in fallback_reasons(extraction):
                EXTRACTION_FALLBACK_TOTAL.labels(path=path, reason=reason).inc()
            if extraction.coverage_score < self.settings.ocr_min_confidence:
                EXTRACTION_LOW_CONFIDENCE_TOTAL.labels(
                    band=confidence_band(extraction.coverage_score)
                ).inc()
            self.documents.set_extraction_metadata(
                tenant_id=tenant_id,
                document=document,
                extraction=extraction,
            )
            if not extraction.text.strip():
                if "download_only_fallback" in extraction.warnings:
                    # Preserve the uploaded original as a usable document even
                    # when the fallback format contains no safely extractable
                    # text. There is intentionally no synthetic chunk: it must
                    # never pollute retrieval or embeddings.
                    document.information_yield = 0.0
                    document.processing_progress = 100
                    self.jobs.set_status(tenant_id=tenant_id, job=job, status="indexed")
                    self.documents.set_processing_progress(
                        tenant_id=tenant_id,
                        document_id=document.id,
                        progress=100,
                        status="indexed",
                    )
                    self._publish_update(tenant_id, document.id, "indexed", 100)
                    self.db.commit()
                    WORKER_JOB_TRANSITIONS_TOTAL.labels(stage="indexed", status="fallback").inc()
                    QUERY_PIPELINE_DURATION_SECONDS.labels(segment="ingestion_total").observe(
                        time.perf_counter() - overall_start
                    )
                    return
                raise ApiError(
                    code="DOCUMENT_EMPTY_AFTER_PARSE",
                    message="Document does not contain parseable text.",
                    status_code=422,
                )

            try:
                import langdetect  # type: ignore[import-untyped]

                # Detect language based on first 5000 characters to save CPU
                document.language = langdetect.detect(extraction.text[:5000])
            except Exception as e:
                logger.warning(f"Language detection failed for document {document.id}: {e}")
                document.language = "unknown"
            self._set_progress(
                tenant_id=tenant_id,
                document_id=document.id,
                status="parsing",
                progress=25,
            )
            WORKER_STAGE_DURATION_SECONDS.labels(stage="parsing").observe(
                time.perf_counter() - stage_start
            )
            WORKER_JOB_TRANSITIONS_TOTAL.labels(stage="parsing", status="success").inc()

            stage_start = time.perf_counter()
            self.jobs.set_status(tenant_id=tenant_id, job=job, status="chunking")
            self._set_progress(
                tenant_id=tenant_id,
                document_id=document.id,
                status="chunking",
                progress=30,
            )
            with observe_extraction_stage("chunk"):
                chunk_mode = self._chunk_mode_for_extraction(
                    extraction_method=extraction.extraction_method,
                    filename=document.filename,
                )
                if extraction.layout_blocks:
                    parts = self.chunking.chunk_structured(
                        blocks=extraction.layout_blocks,
                        chunk_size=self.settings.chunk_size,
                        overlap=self.settings.chunk_overlap,
                        min_length=self.settings.chunk_min_length,
                    )
                    # For structured chunking, layout_vision is the implicit mode
                    for p in parts:
                        p.metadata["mode"] = "vision"
                else:
                    parts = self.chunking.chunk(
                        extraction.text,
                        chunk_size=self.settings.chunk_size,
                        overlap=self.settings.chunk_overlap,
                        min_length=self.settings.chunk_min_length,
                        mode=chunk_mode,
                        source_metadata={
                            "mode": "ocr" if extraction.ocr_used else chunk_mode,
                            "extraction_method": extraction.extraction_method,
                        },
                    )
            if not parts:
                raise ApiError(
                    code="NO_VALID_CHUNKS",
                    message="Document did not produce valid chunks.",
                    status_code=422,
                )

            chunk_rows: list[DocumentChunk] = []
            total_parts = max(len(parts), 1)
            for part in parts:
                safe_content = sanitize_document_text(part.content).strip()
                if not safe_content:
                    continue
                chunk_rows.append(
                    DocumentChunk(
                        id=generate_uuid7_with_fallback(),
                        tenant_id=tenant_id,
                        document_id=document.id,
                        chunk_index=part.chunk_index,
                        content=safe_content,
                        char_start=part.char_start,
                        char_end=part.char_end,
                        chunk_metadata=part.metadata,
                    )
                )
                self._set_progress(
                    tenant_id=tenant_id,
                    document_id=document.id,
                    status="chunking",
                    progress=self._scaled_progress(
                        stage="chunking",
                        current=len(chunk_rows),
                        total=total_parts,
                    ),
                )
            if not chunk_rows:
                raise ApiError(
                    code="NO_VALID_CHUNKS",
                    message="Document did not produce valid chunks.",
                    status_code=422,
                )
            chunk_rows = self.chunks.replace_document_chunks(
                tenant_id=tenant_id,
                document_id=document.id,
                chunks=chunk_rows,
            )
            self._set_progress(
                tenant_id=tenant_id,
                document_id=document.id,
                status="chunking",
                progress=60,
            )
            WORKER_STAGE_DURATION_SECONDS.labels(stage="chunking").observe(
                time.perf_counter() - stage_start
            )
            WORKER_JOB_TRANSITIONS_TOTAL.labels(stage="chunking", status="success").inc()

            stage_start = time.perf_counter()
            self.jobs.set_status(tenant_id=tenant_id, job=job, status="embedding")
            existing_embedded = (
                len(
                    self.chunks.get_embedded_chunk_ids(tenant_id=tenant_id, document_id=document.id)
                )
                if hasattr(self.chunks, "get_embedded_chunk_ids")
                else 0
            )
            if hasattr(self.jobs, "set_checkpoint"):
                self.jobs.set_checkpoint(
                    tenant_id=tenant_id,
                    job=job,
                    stage="embedding",
                    cursor=existing_embedded,
                )
            self.db.commit()
            self._set_progress(
                tenant_id=tenant_id,
                document_id=document.id,
                status="embedding",
                progress=60,
            )
            embedding_metadata = None
            embedded_count = existing_embedded
            try:
                batch_size = max(self.settings.embedding_batch_size, 1)
                total_batches = max(
                    (len(chunk_rows) + batch_size - 1) // batch_size,
                    1,
                )
                for batch_index, start in enumerate(
                    range(0, len(chunk_rows), batch_size),
                    start=1,
                ):
                    batch_rows = chunk_rows[start : start + batch_size]
                    embedding_result = self.embedding.embed_many_with_metadata(
                        [row.content for row in batch_rows],
                        tenant_id=document.tenant_id,
                        actor_user_id=getattr(document, "uploaded_by_user_id", None),
                    )
                    if embedding_metadata is None:
                        embedding_metadata = embedding_result.metadata
                    provider = (
                        embedding_result.metadata.provider
                        if embedding_result.metadata
                        else self.settings.embedding_provider
                    )
                    model = (
                        embedding_result.metadata.model
                        if embedding_result.metadata
                        else self.settings.embedding_model
                    )
                    batch_embeddings = [
                        ChunkEmbedding(
                            id=generate_uuid7_with_fallback(),
                            tenant_id=tenant_id,
                            document_id=document.id,
                            chunk_id=row.id,
                            embedding=vector,
                            provider=provider,
                            model=model,
                        )
                        for row, vector in zip(batch_rows, embedding_result.vectors, strict=True)
                    ]
                    if hasattr(self.chunks, "insert_chunk_embeddings"):
                        inserted = self.chunks.insert_chunk_embeddings(
                            tenant_id=tenant_id,
                            document_id=document.id,
                            embeddings=batch_embeddings,
                        )
                    else:
                        self.chunks.replace_chunk_embeddings(
                            tenant_id=tenant_id,
                            document_id=document.id,
                            embeddings=batch_embeddings,
                        )
                        inserted = len(batch_embeddings)
                    self.db.commit()
                    embedded_count += inserted
                    if hasattr(self.jobs, "set_checkpoint"):
                        self.jobs.set_checkpoint(
                            tenant_id=tenant_id,
                            job=job,
                            stage="embedding",
                            cursor=embedded_count,
                        )
                    self.db.commit()
                    self._set_progress(
                        tenant_id=tenant_id,
                        document_id=document.id,
                        status="embedding",
                        progress=self._scaled_progress(
                            stage="embedding",
                            current=batch_index,
                            total=total_batches,
                        ),
                    )
            except TypeError as exc:
                if not any(token in str(exc) for token in ("tenant_id", "actor_user_id")):
                    raise
                # Preserve compatibility with older test doubles patched against
                # intermediate embed_many_with_metadata(texts, tenant_id=...) and
                # older pre-selection embed_many(texts) signatures.
                try:
                    embedding_result = self.embedding.embed_many_with_metadata(
                        [row.content for row in chunk_rows],
                        tenant_id=document.tenant_id,
                    )
                    embedding_metadata = embedding_result.metadata
                    provider = (
                        embedding_metadata.provider
                        if embedding_metadata
                        else self.settings.embedding_provider
                    )
                    model = (
                        embedding_metadata.model
                        if embedding_metadata
                        else self.settings.embedding_model
                    )
                    legacy_embeddings = [
                        ChunkEmbedding(
                            id=generate_uuid7_with_fallback(),
                            tenant_id=tenant_id,
                            document_id=document.id,
                            chunk_id=row.id,
                            embedding=vector,
                            provider=provider,
                            model=model,
                        )
                        for row, vector in zip(chunk_rows, embedding_result.vectors, strict=True)
                    ]
                    if hasattr(self.chunks, "insert_chunk_embeddings"):
                        self.chunks.insert_chunk_embeddings(
                            tenant_id=tenant_id,
                            document_id=document.id,
                            embeddings=legacy_embeddings,
                        )
                    else:
                        self.chunks.replace_chunk_embeddings(
                            tenant_id=tenant_id,
                            document_id=document.id,
                            embeddings=legacy_embeddings,
                        )
                    self.db.commit()
                    embedded_count = (
                        len(
                            self.chunks.get_embedded_chunk_ids(
                                tenant_id=tenant_id, document_id=document.id
                            )
                        )
                        if hasattr(self.chunks, "get_embedded_chunk_ids")
                        else len(chunk_rows)
                    )
                    if hasattr(self.jobs, "set_checkpoint"):
                        self.jobs.set_checkpoint(
                            tenant_id=tenant_id, job=job, stage="embedding", cursor=embedded_count
                        )
                    self.db.commit()
                except TypeError as fallback_exc:
                    if "tenant_id" not in str(fallback_exc):
                        raise
                    vectors = self.embedding.embed_many([row.content for row in chunk_rows])
                    embedding_metadata = None
                    fallback_provider = self.settings.embedding_provider
                    fallback_model = self.settings.embedding_model
                    fallback_embeddings = [
                        ChunkEmbedding(
                            id=generate_uuid7_with_fallback(),
                            tenant_id=tenant_id,
                            document_id=document.id,
                            chunk_id=row.id,
                            embedding=vector,
                            provider=fallback_provider,
                            model=fallback_model,
                        )
                        for row, vector in zip(chunk_rows, vectors, strict=True)
                    ]
                    if hasattr(self.chunks, "insert_chunk_embeddings"):
                        self.chunks.insert_chunk_embeddings(
                            tenant_id=tenant_id,
                            document_id=document.id,
                            embeddings=fallback_embeddings,
                        )
                    else:
                        self.chunks.replace_chunk_embeddings(
                            tenant_id=tenant_id,
                            document_id=document.id,
                            embeddings=fallback_embeddings,
                        )
                    self.db.commit()
                    embedded_count = (
                        len(
                            self.chunks.get_embedded_chunk_ids(
                                tenant_id=tenant_id, document_id=document.id
                            )
                        )
                        if hasattr(self.chunks, "get_embedded_chunk_ids")
                        else len(chunk_rows)
                    )
                    if hasattr(self.jobs, "set_checkpoint"):
                        self.jobs.set_checkpoint(
                            tenant_id=tenant_id, job=job, stage="embedding", cursor=embedded_count
                        )
                    self.db.commit()
            WORKER_STAGE_DURATION_SECONDS.labels(stage="embedding").observe(
                time.perf_counter() - stage_start
            )
            WORKER_JOB_TRANSITIONS_TOTAL.labels(stage="embedding", status="success").inc()

            # ── Yield & Quarantine Calculation ──────────────────────────
            total_detected = len(parts) if parts else 1
            successfully_embedded = (
                len(
                    self.chunks.get_embedded_chunk_ids(tenant_id=tenant_id, document_id=document.id)
                )
                if hasattr(self.chunks, "get_embedded_chunk_ids")
                else embedded_count
            )
            coverage = extraction.coverage_score if extraction.coverage_score else 1.0
            information_yield = round((successfully_embedded / total_detected) * coverage * 100, 2)
            document.information_yield = information_yield
            document.processing_progress = 100
            if information_yield < 50.0:
                document.quarantined = True
                logger.warning(
                    "document %s quarantined: yield=%.1f%%",
                    document.id,
                    information_yield,
                )

            self.jobs.set_status(tenant_id=tenant_id, job=job, status="indexed")
            self.documents.set_processing_progress(
                tenant_id=tenant_id,
                document_id=document.id,
                progress=100,
                status="indexed",
            )
            self._publish_update(tenant_id, document.id, "indexed", 100)
            self.db.commit()
            WORKER_JOB_TRANSITIONS_TOTAL.labels(stage="indexed", status="success").inc()
            QUERY_PIPELINE_DURATION_SECONDS.labels(segment="ingestion_total").observe(
                time.perf_counter() - overall_start
            )
        except StorageServiceError as exc:
            WORKER_JOB_TRANSITIONS_TOTAL.labels(stage="downloading", status="error").inc()
            self._handle_failure(
                tenant_id=tenant_id,
                document=document,
                job=job,
                code=exc.code,
                message=exc.message,
                retryable=exc.retryable,
            )
        except ApiError as exc:
            # Parsing, OCR, validation, and provider errors must become a
            # durable terminal/retryable job state. Leaving them to Celery
            # alone strands the document in its prior pipeline stage.
            retryable_codes = {
                "EMBEDDING_PROVIDER_UNAVAILABLE",
                "EMBEDDING_CIRCUIT_OPEN",
                "PROVIDER_CIRCUIT_OPEN",
                "STORAGE_UNAVAILABLE",
            }
            WORKER_JOB_TRANSITIONS_TOTAL.labels(stage="ingestion", status="error").inc()
            self._handle_failure(
                tenant_id=tenant_id,
                document=document,
                job=job,
                code=exc.code,
                message=exc.message,
                retryable=exc.code in retryable_codes or exc.status_code >= 500,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("unhandled ingestion failure", exc_info=exc)
            WORKER_JOB_TRANSITIONS_TOTAL.labels(stage="ingestion", status="error").inc()
            self._handle_failure(
                tenant_id=tenant_id,
                document=document,
                job=job,
                code="INGESTION_UNEXPECTED_ERROR",
                message="Unhandled ingestion failure.",
                retryable=True,
            )

    def _resume_embedding_checkpoint(
        self, *, tenant_id: uuid.UUID, document: Document, job: IngestionJob
    ) -> None:
        """Continue from committed chunks/vectors without re-downloading or re-parsing."""
        try:
            chunks = self.chunks.get_all_by_document_id(
                tenant_id=tenant_id, document_id=document.id
            )
            embedded_ids = self.chunks.get_embedded_chunk_ids(
                tenant_id=tenant_id, document_id=document.id
            )
            missing = [chunk for chunk in chunks if chunk.id not in embedded_ids]
            if not missing:
                self.jobs.set_status(tenant_id=tenant_id, job=job, status="indexed")
                self.documents.set_processing_progress(
                    tenant_id=tenant_id, document_id=document.id, progress=100, status="indexed"
                )
                self.db.commit()
                return
            self.jobs.set_status(tenant_id=tenant_id, job=job, status="embedding")
            batch_size = max(self.settings.embedding_batch_size, 1)
            for start in range(0, len(missing), batch_size):
                batch = missing[start : start + batch_size]
                try:
                    result = self.embedding.embed_many_with_metadata(
                        [row.content for row in batch],
                        tenant_id=document.tenant_id,
                        actor_user_id=getattr(document, "uploaded_by_user_id", None),
                    )
                except TypeError as exc:
                    if not any(token in str(exc) for token in ("tenant_id", "actor_user_id")):
                        raise
                    result = self.embedding.embed_many_with_metadata(
                        [row.content for row in batch], tenant_id=document.tenant_id
                    )
                metadata = getattr(result, "metadata", None)
                provider = metadata.provider if metadata else self.settings.embedding_provider
                model = metadata.model if metadata else self.settings.embedding_model
                self.chunks.insert_chunk_embeddings(
                    tenant_id=tenant_id,
                    document_id=document.id,
                    embeddings=[
                        ChunkEmbedding(
                            id=generate_uuid7_with_fallback(),
                            tenant_id=tenant_id,
                            document_id=document.id,
                            chunk_id=row.id,
                            embedding=vector,
                            provider=provider,
                            model=model,
                        )
                        for row, vector in zip(batch, result.vectors, strict=True)
                    ],
                )
                self.db.commit()
                committed = len(
                    self.chunks.get_embedded_chunk_ids(tenant_id=tenant_id, document_id=document.id)
                )
                self.jobs.set_checkpoint(
                    tenant_id=tenant_id, job=job, stage="embedding", cursor=committed
                )
                progress = self._scaled_progress(
                    stage="embedding", current=committed, total=len(chunks)
                )
                self.documents.set_processing_progress(
                    tenant_id=tenant_id,
                    document_id=document.id,
                    progress=progress,
                    status="embedding",
                )
                self.db.commit()
                self._publish_update(tenant_id, document.id, "embedding", progress)
            total = len(chunks)
            committed = len(
                self.chunks.get_embedded_chunk_ids(tenant_id=tenant_id, document_id=document.id)
            )
            extraction_coverage = document.extraction_coverage_score or 1.0
            document.information_yield = round(
                (committed / max(total, 1)) * extraction_coverage * 100, 2
            )
            if document.information_yield < 50.0:
                document.quarantined = True
            self.jobs.set_status(tenant_id=tenant_id, job=job, status="indexed")
            self.jobs.set_checkpoint(
                tenant_id=tenant_id, job=job, stage="indexed", cursor=committed
            )
            self.documents.set_processing_progress(
                tenant_id=tenant_id, document_id=document.id, progress=100, status="indexed"
            )
            self.db.commit()
            self._publish_update(tenant_id, document.id, "indexed", 100)
        except ApiError as exc:
            retryable_codes = {
                "EMBEDDING_PROVIDER_UNAVAILABLE",
                "EMBEDDING_CIRCUIT_OPEN",
                "PROVIDER_CIRCUIT_OPEN",
                "STORAGE_UNAVAILABLE",
            }
            self._handle_failure(
                tenant_id=tenant_id,
                document=document,
                job=job,
                code=exc.code,
                message=exc.message,
                retryable=exc.code in retryable_codes or exc.status_code >= 500,
            )
        except Exception:  # noqa: BLE001
            self._handle_failure(
                tenant_id=tenant_id,
                document=document,
                job=job,
                code="INGESTION_RESUME_FAILED",
                message="Embedding checkpoint recovery failed.",
                retryable=True,
            )

    def _extract_document_text(
        self,
        *,
        tenant_id: uuid.UUID | None,
        filename: str,
        content_type: str,
        payload: bytes,
    ) -> ExtractionResult:
        if hasattr(self, "extractor_router"):
            return self.extractor_router.extract(
                filename=filename,
                content_type=content_type,
                payload=payload,
                tenant_id=tenant_id,
            )
        # Backward compatibility for tests that instantiate service via object.__new__.
        parsed = self.parser.parse_bytes(
            filename=filename,
            content_type=content_type,
            payload=payload,
        )
        parsed_text = getattr(parsed, "text", "")
        parsed_page_count = getattr(parsed, "page_count", None)
        return ExtractionResult(
            text=parsed_text,
            page_count=parsed_page_count,
            extraction_method="parser_service",
            coverage_score=1.0 if str(parsed_text).strip() else 0.0,
            warnings=[],
        )

    @staticmethod
    def _chunk_mode_for_extraction(*, extraction_method: str, filename: str) -> str:
        lowered = filename.lower()
        if extraction_method.startswith("xlsx"):
            return "table"
        if extraction_method.startswith("pptx"):
            return "slide"
        if extraction_method.startswith("code") or lowered.endswith(
            (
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
            )
        ):
            return "code"
        return "prose"


def _ing_facade() -> Any:
    from app.ingestion.services.pipeline import ingestion_service as _m

    return _m
