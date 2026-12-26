from __future__ import annotations

from .shared import (
    UTC,
    ApiError,
    AuthContext,
    ChunkingService,
    ChunksRepository,
    ClassificationService,
    Document,
    DocumentsRepository,
    DocumentStatusResult,
    EmbeddingService,
    ExtractorRouter,
    IdempotencyKeysRepository,
    IdempotencyService,
    IngestionJob,
    IngestionJobsRepository,
    LocalEmbeddingService,
    MalwareScanService,
    ParserService,
    Path,
    Session,
    Settings,
    StorageQuotaExceededError,
    StorageQuotaService,
    StorageService,
    StorageServiceError,
    UploadResult,
    _ensure_utc,
    cast,
    confidence_band,
    datetime,
    generate_uuid7_with_fallback,
    hashlib,
    logger,
    redis,
    sys,
    uuid,
)  # noqa: F401  # noqa: F401


class _IngestionUploadsMixin:
    """Cohesive slice of IngestionService."""

    def __init__(
        self,
        db: Session,
        settings: Settings,
        *,
        storage_service: StorageService | None = None,
        malware_scan_service: MalwareScanService | None = None,
        parser_service: ParserService | None = None,
        extractor_router: ExtractorRouter | None = None,
        chunking_service: ChunkingService | None = None,
        embedding_service: EmbeddingService | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.documents = DocumentsRepository(db)
        self.jobs = IngestionJobsRepository(db)
        self.chunks = ChunksRepository(db)
        self.idempotency = IdempotencyService(IdempotencyKeysRepository(db))
        self.storage = storage_service or StorageService(settings)
        self.storage_quota = StorageQuotaService(db)
        self.malware = malware_scan_service or MalwareScanService(settings)
        self.parser = parser_service or ParserService()
        self.extractor_router = extractor_router or ExtractorRouter(settings=settings)
        self.chunking = chunking_service or ChunkingService()
        self.embedding = embedding_service or (
            LocalEmbeddingService(settings, db=db)
            if settings.local_vector_enabled and settings.database_url.startswith("sqlite")
            else EmbeddingService(settings, db=db)
        )
        self.redis = cast(redis.Redis, redis.from_url(settings.redis_url))  # type: ignore[no-untyped-call]

    def upload_document(
        self,
        *,
        auth: AuthContext,
        idempotency_key: str,
        filename: str,
        content_type: str,
        payload: bytes,
        connector_id: uuid.UUID | None = None,
    ) -> UploadResult:
        self._validate_upload(filename=filename, content_type=content_type, payload=payload)
        payload_sha256 = hashlib.sha256(payload).hexdigest()
        request_fingerprint = self.idempotency.compute_fingerprint(
            payload_sha256=payload_sha256,
            filename=filename,
            content_type=content_type,
            size_bytes=len(payload),
        )
        replay = self.idempotency.check_replay_or_conflict(
            tenant_id=auth.tenant_id,
            idempotency_key=idempotency_key,
            request_fingerprint=request_fingerprint,
        )
        if replay is not None:
            return UploadResult(
                document_id=uuid.UUID(str(replay.response_body["document_id"])),
                status=str(replay.response_body["status"]),
                ingestion_job_id=(
                    uuid.UUID(str(replay.response_body["ingestion_job_id"]))
                    if replay.response_body.get("ingestion_job_id")
                    else None
                ),
            )

        # Content Deduplication
        existing = self.documents.get_by_hash(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            sha256_hash=payload_sha256,
        )
        if existing:
            # If document already exists and is indexed, we can just return it.
            # We skip creating a new job and new storage entry.
            logger.info(
                "Deduplicated document upload by hash",
                extra={"document_id": str(existing.id), "hash": payload_sha256},
            )

            # Check for related job
            existing_job = self.jobs.get_by_document_id(
                tenant_id=auth.tenant_id, document_id=existing.id
            )

            return UploadResult(
                document_id=existing.id,
                status=existing.status,
                ingestion_job_id=existing_job.id if existing_job else None,
            )

        try:
            storage_quota = getattr(self, "storage_quota", None)
            if storage_quota is not None:
                storage_quota.ensure_capacity(
                    tenant_id=auth.tenant_id,
                    roles=auth.roles,
                    additional_bytes=len(payload),
                )
        except StorageQuotaExceededError as exc:
            raise ApiError(
                code="STORAGE_QUOTA_EXCEEDED",
                message="Your workspace storage limit has been reached. Choose a larger plan or remove old files.",
                status_code=413,
                details={
                    "plan": exc.plan.id,
                    "storage_limit_bytes": exc.plan.storage_limit_bytes,
                    "usage_bytes": exc.usage_bytes,
                    "requested_bytes": exc.requested_bytes,
                },
            ) from exc

        scan = self.malware.scan_bytes(
            filename=filename,
            content_type=content_type,
            payload=payload,
        )
        if not scan.is_clean:
            raise ApiError(
                code="MALWARE_SCAN_FAILED",
                message="Uploaded file was blocked by malware scanner.",
                status_code=422,
                details={"reason": scan.reason or "scan_failed"},
            )

        document_id = generate_uuid7_with_fallback()
        safe_filename = Path(filename).name

        # Versioning Detection
        latest_version = self.documents.get_latest_by_filename(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            filename=safe_filename,
        )
        parent_id = None
        current_version = 1

        if latest_version:
            parent_id = latest_version.id
            current_version = latest_version.version + 1
            logger.info(
                "New document version detected",
                extra={
                    "filename": safe_filename,
                    "previous_id": str(parent_id),
                    "new_version": current_version,
                },
            )

        try:
            stored = self.storage.put_bytes(
                tenant_id=auth.tenant_id,
                document_id=document_id,
                filename=safe_filename,
                content_type=content_type,
                payload=payload,
            )
        except StorageServiceError as exc:
            raise ApiError(
                code=exc.code,
                message=exc.message,
                status_code=503,
            ) from exc

        document = Document(
            id=document_id,
            tenant_id=auth.tenant_id,
            uploaded_by_user_id=auth.user_id,
            filename=safe_filename,
            content_type=content_type,
            size_bytes=len(payload),
            sha256_hash=payload_sha256,
            security_scan_result="passed",
            security_scan_reason=scan.reason or "clean",
            security_scanned_at=datetime.now(tz=UTC),
            storage_bucket=stored.bucket,
            storage_object_key=stored.object_key,
            status="queued",
            parent_document_id=parent_id,
            version=current_version,
            connector_id=connector_id,
        )
        self.documents.create(document)
        self.apply_classification_rules(document)

        job = IngestionJob(
            id=generate_uuid7_with_fallback(),
            tenant_id=auth.tenant_id,
            document_id=document.id,
            status="queued",
            attempt_count=0,
            max_attempts=self.settings.ingestion_max_attempts,
        )
        self.jobs.create(job)

        response_body = {
            "document_id": str(document.id),
            "status": "queued",
            "ingestion_job_id": str(job.id),
        }
        self.idempotency.persist_result(
            tenant_id=auth.tenant_id,
            idempotency_key=idempotency_key,
            request_fingerprint=request_fingerprint,
            resource_type="document_upload",
            resource_id=document.id,
            status_code=200,
            response_body=response_body,
        )

        document_id = document.id
        job_id = job.id

        heavy_extensions = {
            ".pdf",
            ".png",
            ".jpg",
            ".jpeg",
            ".tiff",
            ".tif",
            ".bmp",
            ".webp",
            ".docx",
            ".pptx",
            ".xlsx",
            ".doc",
            ".ppt",
            ".xls",
        }
        queue_name = (
            "ingestion_heavy"
            if Path(filename).suffix.lower() in heavy_extensions
            else "ingestion_light"
        )

        self.db.commit()
        self._enqueue_ingestion(job_id=job_id, tenant_id=auth.tenant_id, queue=queue_name)
        return UploadResult(document_id=document_id, status="queued", ingestion_job_id=job_id)

    def apply_classification_rules(self, document: Document) -> int:
        """Apply enabled tenant rules idempotently; classification never blocks ingestion."""
        try:
            return ClassificationService(self.db).apply_enabled_rules_to_document(document)
        except Exception:
            logger.exception(
                "Classification failed during upload; continuing ingestion",
                extra={"document_id": str(document.id)},
            )
            return 0

    def get_document(
        self,
        *,
        tenant_id: uuid.UUID,
        document_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
    ) -> Document:
        document = (
            self.documents.get_accessible_by_id(
                tenant_id=tenant_id,
                document_id=document_id,
                user_id=user_id,
                include_quarantined=True,
            )
            if user_id is not None
            else self.documents.get_by_id(tenant_id=tenant_id, document_id=document_id)
        )
        if document is None:
            raise ApiError(
                code="DOCUMENT_NOT_FOUND",
                message="Document was not found for tenant.",
                status_code=404,
            )
        return document

    def get_document_status(
        self,
        *,
        tenant_id: uuid.UUID,
        document_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
    ) -> DocumentStatusResult:
        document = self.get_document(
            tenant_id=tenant_id,
            document_id=document_id,
            user_id=user_id,
        )
        job = self.jobs.get_by_document_id(tenant_id=tenant_id, document_id=document_id)
        if job is not None:
            self._recover_stale_queued_job_if_needed(
                tenant_id=tenant_id,
                document=document,
                job=job,
            )
        embedding_summary = self.chunks.get_embedding_summary_by_document_id(
            tenant_id=tenant_id,
            document_id=document_id,
        )
        chunk_stats = self.chunks.get_chunk_stats_by_document_ids(
            tenant_id=tenant_id,
            document_ids=[document_id],
        ).get(document_id)
        total_chunks = chunk_stats.chunk_count if chunk_stats is not None else 0
        embedded_chunks = len(
            self.chunks.get_embedded_chunk_ids(tenant_id=tenant_id, document_id=document_id)
        )
        remaining_chunks = max(total_chunks - embedded_chunks, 0)
        active_statuses = {"queued", "downloading", "parsing", "chunking", "embedding"}
        checkpoint_at = job.checkpoint_updated_at if job is not None else None
        stale = bool(
            job is not None
            and job.status in active_statuses
            and datetime.now(tz=UTC)
            - max(_ensure_utc(job.updated_at), _ensure_utc(document.updated_at))
            >= self.STALE_QUEUE_RECOVERY_AFTER
        )
        recovery_available = bool(
            job is not None
            and remaining_chunks > 0
            and (
                job.checkpoint_stage == "embedding"
                or job.status in {"failed", "dead_lettered"}
                or stale
            )
        )
        recovery_reason = None
        if recovery_available:
            recovery_reason = job.pause_reason if job else None
            if not recovery_reason:
                recovery_reason = "Worker stopped before all embeddings were committed."
        active_stage = self._normalize_pipeline_stage(
            job.status if job is not None else document.status
        )
        return DocumentStatusResult(
            document_id=document.id,
            filename=document.filename,
            content_type=document.content_type,
            size_bytes=document.size_bytes,
            sha256_hash=document.sha256_hash,
            language=document.language,
            version=document.version,
            created_at=document.created_at,
            updated_at=document.updated_at,
            security_scan_result=document.security_scan_result,
            security_scan_reason=document.security_scan_reason,
            security_scanned_at=document.security_scanned_at,
            security_scan_required=self.settings.malware_scan_required,
            status=document.status,
            processing_progress=document.processing_progress,
            quarantined=document.quarantined,
            information_yield=document.information_yield,
            ingestion_job_id=job.id if job else None,
            ingestion_status=job.status if job else None,
            attempt_count=job.attempt_count if job else None,
            max_attempts=job.max_attempts if job else None,
            last_error_code=job.last_error_code if job else None,
            last_error_message=job.last_error_message if job else None,
            dead_lettered_at=job.dead_lettered_at if job else None,
            extraction_method=document.extraction_method,
            extraction_coverage_score=document.extraction_coverage_score,
            extraction_ocr_used=document.extraction_ocr_used,
            extraction_vision_used=document.extraction_vision_used,
            extraction_warnings=list(document.extraction_warnings or []),
            extraction_confidence_band=confidence_band(document.extraction_coverage_score),
            embedding_provider=(
                embedding_summary.provider if embedding_summary is not None else None
            ),
            embedding_model=(embedding_summary.model if embedding_summary is not None else None),
            total_chunk_count=total_chunks,
            embedded_chunk_count=embedded_chunks,
            average_chunk_quality=(
                chunk_stats.avg_quality_score if chunk_stats is not None else None
            ),
            active_stage=active_stage,
            stage_progress=self._compute_stage_progress(
                active_stage=active_stage,
                overall_progress=document.processing_progress,
            ),
            recovery_available=recovery_available,
            recovery_stage=job.checkpoint_stage if job is not None else None,
            recovery_reason=recovery_reason,
            last_checkpoint_at=checkpoint_at,
            remaining_chunk_count=remaining_chunks,
            resume_count=job.resume_count if job is not None else 0,
        )

    def list_documents(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
    ) -> list[Document]:
        items = (
            self.documents.list_accessible_for_user(
                tenant_id=tenant_id,
                user_id=user_id,
                include_quarantined=True,
            )
            if user_id is not None
            else self.documents.list_by_tenant(tenant_id=tenant_id)
        )
        jobs = self.jobs.get_by_document_ids(
            tenant_id=tenant_id,
            document_ids=[item.id for item in items],
        )
        for item in items:
            job = jobs.get(item.id)
            if job is not None:
                self._recover_stale_queued_job_if_needed(
                    tenant_id=tenant_id,
                    document=item,
                    job=job,
                )
        return items

    @staticmethod
    def _sniff_upload_mime(payload: bytes) -> str | None:
        """Detect common upload signatures without loading native libmagic on Windows."""
        if sys.platform != "win32":
            try:
                import magic

                detected = magic.from_buffer(payload, mime=True)
                if detected and detected != "application/octet-stream":
                    return detected
            except Exception as exc:
                logger.debug(
                    "Native MIME detection unavailable; using portable signatures (%s)",
                    type(exc).__name__,
                )

        if b"%PDF-" in payload[:1024]:
            return "application/pdf"
        if payload.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if payload.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if payload.startswith((b"GIF87a", b"GIF89a")):
            return "image/gif"
        if payload.startswith(b"BM"):
            return "image/bmp"
        if payload.startswith((b"II*\x00", b"MM\x00*")):
            return "image/tiff"
        if len(payload) >= 12 and payload[:4] == b"RIFF" and payload[8:12] == b"WEBP":
            return "image/webp"
        if payload.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
            return "application/zip"
        if payload.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
            return "application/x-ole-storage"

        try:
            sample = payload[:8192].decode("utf-8-sig")
        except UnicodeDecodeError:
            return None
        if sample.strip() and all(
            character in "\t\n\r\f" or character.isprintable() for character in sample
        ):
            return "text/plain"
        return None

    def _validate_upload(self, *, filename: str, content_type: str, payload: bytes) -> None:
        if not filename.strip():
            raise ApiError(
                code="INVALID_UPLOAD_FILENAME",
                message="Uploaded filename is required.",
                status_code=400,
            )

        extension = Path(filename).suffix.lower()
        if extension not in {ext.lower() for ext in self.settings.upload_allowed_extensions}:
            raise ApiError(
                code="INVALID_UPLOAD_TYPE",
                message="Uploaded file extension is not allowed.",
                status_code=400,
                details={"allowed_extensions": self.settings.upload_allowed_extensions},
            )

        sniffed_mime = self._sniff_upload_mime(payload)
        declared_mime_allowed = self._is_mime_compatible_with_extension(
            extension=extension, mime_type=content_type
        )
        sniffed_mime_allowed = self._is_mime_compatible_with_extension(
            extension=extension, mime_type=sniffed_mime
        )

        if not declared_mime_allowed and not sniffed_mime_allowed:
            raise ApiError(
                code="INVALID_UPLOAD_TYPE",
                message="Uploaded file MIME type is not allowed.",
                status_code=400,
                details={
                    "allowed_mime_types": self.settings.upload_allowed_mime_types,
                    "content_type": content_type,
                    "sniffed_mime": sniffed_mime,
                },
            )
        if declared_mime_allowed and not sniffed_mime_allowed:
            logger.info(
                "Tolerating upload signature mismatch for supported format",
                extra={
                    "upload_filename": filename,
                    "upload_content_type": content_type,
                    "upload_sniffed_mime": sniffed_mime,
                },
            )
        if len(payload) > self.settings.upload_max_bytes:
            raise ApiError(
                code="DOC_TOO_LARGE",
                message="Uploaded file exceeds maximum allowed size.",
                status_code=413,
                details={"max_bytes": self.settings.upload_max_bytes},
            )

        from app.ingestion.services.security.archive_security import (
            ArchiveSecurityService,
        )

        ArchiveSecurityService().validate_payload(filename=filename, payload=payload)

    def _is_mime_compatible_with_extension(self, *, extension: str, mime_type: str | None) -> bool:
        normalized = (mime_type or "").strip().lower()
        if not normalized:
            return False

        if extension == ".pdf":
            return normalized == "application/pdf"

        if extension in self._IMAGE_EXTENSIONS:
            return normalized.startswith("image/")

        if extension in self._TEXT_LIKE_EXTENSIONS | self._CODE_LIKE_EXTENSIONS:
            return (
                normalized.startswith("text/")
                or normalized
                in {
                    "application/json",
                    "application/xml",
                    "text/xml",
                    "text/csv",
                    "text/tab-separated-values",
                    "application/x-ipynb+json",
                    "application/x-sh",
                    "application/javascript",
                    "application/typescript",
                }
                or normalized in self._GENERIC_BINARY_MIME_TYPES
            )

        if extension in self._OOXML_EXTENSIONS:
            return normalized in self._ZIP_MIME_TYPES | self._OOXML_EXTENSION_MIME_TYPES.get(
                extension, frozenset()
            )

        if extension in self._LEGACY_OFFICE_EXTENSIONS:
            return normalized in self._GENERIC_BINARY_MIME_TYPES

        if extension in self._DOWNLOAD_TEXT_FALLBACK_EXTENSIONS:
            return normalized in self._ZIP_MIME_TYPES | self._GENERIC_BINARY_MIME_TYPES

        if extension in {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".webm", ".aac", ".opus", ".wma"}:
            return (
                normalized.startswith("audio/")
                or normalized in {"video/webm", "application/ogg", "video/mp4"}
                or normalized in self._GENERIC_BINARY_MIME_TYPES
            )

        if extension == ".epub":
            return (
                normalized == "application/epub+zip"
                or normalized in self._ZIP_MIME_TYPES | self._GENERIC_BINARY_MIME_TYPES
            )

        if extension == ".mbox":
            return (
                normalized == "application/mbox"
                or normalized.startswith("text/")
                or normalized in self._GENERIC_BINARY_MIME_TYPES
            )

        return False

    def _enqueue_ingestion(
        self, *, job_id: uuid.UUID, tenant_id: uuid.UUID, queue: str = "ingestion_light"
    ) -> None:
        from app.ingestion.workers.tasks import process_ingestion_job

        try:
            process_ingestion_job.apply_async(args=(str(job_id), str(tenant_id)), queue=queue)
        except Exception as exc:  # noqa: BLE001
            raise ApiError(
                code="INGESTION_QUEUE_UNAVAILABLE",
                message="Unable to enqueue ingestion job.",
                status_code=503,
            ) from exc

    @staticmethod
    def _choose_ingestion_queue(filename: str | None) -> str:
        extension = Path(filename or "").suffix.lower()
        heavy_extensions = {
            ".pdf",
            ".png",
            ".jpg",
            ".jpeg",
            ".tiff",
            ".tif",
            ".bmp",
            ".webp",
            ".docx",
            ".pptx",
            ".xlsx",
            ".doc",
            ".ppt",
            ".xls",
        }
        return "ingestion_heavy" if extension in heavy_extensions else "ingestion_light"
