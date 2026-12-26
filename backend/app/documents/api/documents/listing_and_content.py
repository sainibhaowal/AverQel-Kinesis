from __future__ import annotations

from fastapi import Depends, Header, Query

from .shared import (
    SSE_HEADERS,
    UPLOAD_FILE_INPUT,
    Any,
    ApiError,
    AsyncIterator,
    AuthContext,
    ConversionService,
    DocumentChunk,
    DocumentCsvPageResponse,
    DocumentListResponse,
    DocumentMetadataResponse,
    DocumentSmartCollection,
    DocumentUploadResponse,
    DuplicateDocumentGroup,
    DuplicateDocumentResponse,
    IngestionService,
    Path,
    PdfRenderService,
    RateLimitService,
    Request,
    Response,
    Session,
    Settings,
    StorageService,
    StreamingResponse,
    SupportedFormatEntry,
    SupportedFormatsResponse,
    UploadFile,
    _attach_document_tags,
    _build_stream_auth_context,
    _consume_stream_ticket,
    _document_metadata_response,
    _enforce_tenant_scope,
    _inline_content_disposition,
    _safe_audit_commit,
    _single_chunk_iter,
    asyncio,
    base64,
    cast,
    csv,
    datetime,
    evaluate_smart_collection,
    get_auth_context,
    get_db,
    get_settings,
    get_storage_service,
    io,
    json,
    logger,
    publish_event,
    require_permissions,
    require_request_tenant_id,
    router,
    run_in_threadpool,
    secrets,
    select,
    shutil,
    time,
    uuid,
)  # noqa: F401


@router.get(
    "/supported-formats",
    response_model=SupportedFormatsResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_supported_formats(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SupportedFormatsResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    items = [
        SupportedFormatEntry(
            extension=item.extension,
            category=item.category,
            extraction_method=item.extraction_method,
            needs_conversion=item.needs_conversion,
        )
        for item in service.extractor_router.describe_supported_formats()
    ]
    return SupportedFormatsResponse(
        total_formats=len(items),
        legacy_conversion_enabled=settings.legacy_conversion_enabled,
        items=items,
    )


@router.get(
    "/{document_id}/full-text",
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_document_full_text(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Retrieve the full reconstructed text of a document."""
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    doc = service.documents.get_accessible_by_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
        include_quarantined=True,
    )
    if not doc:
        raise ApiError(code="DOCUMENT_NOT_FOUND", message="Document not found", status_code=404)

    # Get all chunks sorted by index
    chunks = (
        db.query(DocumentChunk)
        .filter(
            DocumentChunk.document_id == document_id,
            DocumentChunk.tenant_id == auth.tenant_id,
        )
        .order_by(DocumentChunk.chunk_index.asc())
        .all()
    )

    # Chunks may overlap for retrieval quality. A visible boundary keeps OCR
    # lines and neighboring fragments from being merged into made-up words in
    # Reader Mode while retaining the exact persisted chunk text.
    full_text = "\n\n".join(c.content for c in chunks)

    _safe_audit_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="documents.full_text",
        resource_type="document",
        resource_id=str(document_id),
        actor_user_id=auth.user_id,
    )
    return {"content": full_text, "filename": doc.filename}


@router.get(
    "/{document_id}/csv-page",
    response_model=DocumentCsvPageResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_document_csv_page(
    document_id: uuid.UUID,
    response: Response,
    offset: int = Query(default=0, ge=0, le=10_000_000),
    limit: int = Query(default=200, ge=1, le=500),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentCsvPageResponse:
    """Return one bounded row page for an accessible stored CSV or TSV document."""
    response.headers["Cache-Control"] = "private, no-store"
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    document = service.documents.get_accessible_by_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    if document is None:
        raise ApiError(code="DOCUMENT_NOT_FOUND", message="Document not found", status_code=404)
    extension = Path(document.filename).suffix.lower()
    content_type = (document.content_type or "").lower().split(";", 1)[0]
    is_tsv = extension == ".tsv" or content_type == "text/tab-separated-values"
    is_csv = extension == ".csv" or content_type in {"text/csv", "text/x-csv"}
    if not (is_csv or is_tsv):
        raise ApiError(
            code="INVALID_DOCUMENT_FORMAT",
            message="A row preview is available only for CSV or TSV documents.",
            status_code=422,
        )
    if not document.storage_bucket or not document.storage_object_key:
        raise ApiError(
            code="STORAGE_MISSING",
            message="This document does not have a stored source file.",
            status_code=404,
        )

    payload = service.storage.get_bytes(
        bucket=document.storage_bucket,
        object_key=document.storage_object_key,
    )
    try:
        with io.TextIOWrapper(
            io.BytesIO(payload),
            encoding="utf-8-sig",
            errors="replace",
            newline="",
        ) as text_file:
            reader = csv.reader(text_file, delimiter="\t" if is_tsv else ",")
            columns = next(reader, [])
            for _ in range(offset):
                if next(reader, None) is None:
                    return DocumentCsvPageResponse(
                        columns=columns[:50], rows=[], offset=offset, limit=limit, has_more=False
                    )

            rows: list[list[str]] = []
            for _ in range(limit):
                row = next(reader, None)
                if row is None:
                    return DocumentCsvPageResponse(
                        columns=columns[:50],
                        rows=rows,
                        offset=offset,
                        limit=limit,
                        has_more=False,
                    )
                rows.append(row[:50])
            has_more = next(reader, None) is not None
    except csv.Error as exc:
        raise ApiError(
            code="CSV_PREVIEW_FAILED",
            message="The CSV or TSV file could not be read for preview.",
            status_code=422,
        ) from exc

    return DocumentCsvPageResponse(
        columns=columns[:50], rows=rows, offset=offset, limit=limit, has_more=has_more
    )


@router.get(
    "/{document_id}/download",
    dependencies=[Depends(require_permissions("documents:read"))],
)
def download_document(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: StorageService = Depends(get_storage_service),
) -> StreamingResponse:
    """Download the original document file."""
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    doc = service.documents.get_accessible_by_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    if not doc:
        raise ApiError(
            code="DOCUMENT_NOT_FOUND",
            message="Document not found.",
            status_code=404,
        )

    if not doc.storage_bucket or not doc.storage_object_key:
        raise ApiError(
            code="STORAGE_MISSING",
            message="This document does not have a raw storage asset.",
            status_code=404,
        )

    # Stream the file from storage
    file_stream = storage.get_stream(bucket=doc.storage_bucket, object_key=doc.storage_object_key)

    return StreamingResponse(
        file_stream,
        media_type=doc.content_type or "application/octet-stream",
        headers={"Content-Disposition": _inline_content_disposition(doc.filename)},
    )


@router.get(
    "",
    response_model=DocumentListResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def list_documents(
    q: str | None = Query(default=None, max_length=256),
    status: list[str] | None = Query(default=None),  # noqa: B008
    content_type: str | None = Query(default=None, max_length=128),
    ocr_used: bool | None = Query(default=None),
    quarantined: bool | None = Query(default=None),
    owner_id: uuid.UUID | None = Query(default=None),  # noqa: B008
    created_from: datetime | None = Query(default=None),  # noqa: B008
    created_to: datetime | None = Query(default=None),  # noqa: B008
    tag_id: list[uuid.UUID] | None = Query(default=None),  # noqa: B008
    smart_collection_id: uuid.UUID | None = Query(default=None),  # noqa: B008
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentListResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    if smart_collection_id is not None:
        collection = db.scalar(
            select(DocumentSmartCollection).where(
                DocumentSmartCollection.id == smart_collection_id,
                DocumentSmartCollection.tenant_id == auth.tenant_id,
            )
        )
        if collection is None:
            raise ApiError(
                code="SMART_COLLECTION_NOT_FOUND",
                message="Smart collection was not found.",
                status_code=404,
            )
        result = evaluate_smart_collection(
            db,
            collection=collection,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            page=1,
            page_size=limit,
        )
        return DocumentListResponse(
            items=_attach_document_tags(
                db, auth.tenant_id, [_document_metadata_response(doc) for doc in result.items]
            ),
            total=result.total,
            skip=0,
            limit=limit,
        )
    if any(
        (
            q,
            status,
            content_type,
            ocr_used is not None,
            quarantined is not None,
            owner_id,
            created_from,
            created_to,
            tag_id,
            skip,
            limit != 100,
        )
    ):
        items, total = service.documents.search_accessible_for_user(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            query_text=q,
            statuses=status,
            content_type=content_type,
            ocr_used=ocr_used,
            quarantined=quarantined,
            owner_id=owner_id,
            created_from=created_from,
            created_to=created_to,
            tag_ids=tag_id,
            skip=skip,
            limit=limit,
        )
        return DocumentListResponse(
            items=_attach_document_tags(
                db, auth.tenant_id, [_document_metadata_response(doc) for doc in items]
            ),
            total=total,
            skip=skip,
            limit=limit,
        )
    items = service.list_documents(tenant_id=auth.tenant_id, user_id=auth.user_id)
    return DocumentListResponse(
        items=_attach_document_tags(
            db, auth.tenant_id, [_document_metadata_response(doc) for doc in items]
        ),
        total=len(items),
        skip=0,
        limit=100,
    )


@router.get(
    "/duplicates",
    response_model=DuplicateDocumentResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def list_duplicate_documents(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DuplicateDocumentResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = IngestionService(db=db, settings=settings)
    groups = service.documents.list_accessible_duplicate_groups(
        tenant_id=auth.tenant_id, user_id=auth.user_id
    )
    payload = [
        DuplicateDocumentGroup(
            sha256_hash=group[0].sha256_hash,
            size_bytes=group[0].size_bytes,
            documents=[_document_metadata_response(document) for document in group],
        )
        for group in groups
    ]
    return DuplicateDocumentResponse(
        groups=payload,
        total_duplicate_documents=sum(len(group) for group in groups),
    )


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
async def upload_document(
    request: Request,
    file: UploadFile = UPLOAD_FILE_INPUT,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentUploadResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    cleaned_key = (idempotency_key or "").strip()
    if not cleaned_key:
        raise ApiError(
            code="IDEMPOTENCY_KEY_REQUIRED",
            message="Idempotency-Key header is required.",
            status_code=400,
        )
    if len(cleaned_key) > 128:
        raise ApiError(
            code="IDEMPOTENCY_KEY_INVALID",
            message="Idempotency-Key exceeds maximum length.",
            status_code=400,
        )

    await run_in_threadpool(
        RateLimitService(settings).enforce_upload_user_limit,
        request=request,
        user_id=str(auth.user_id),
    )

    payload = await file.read()
    from app.deepspace.integrations.client_proxy import client_proxy_registry

    if client_proxy_registry.is_client_connected(str(auth.tenant_id), str(auth.user_id)):
        payload_b64 = await run_in_threadpool(lambda: base64.b64encode(payload).decode("utf-8"))
        result_data = await client_proxy_registry.db_proxy_call(
            str(auth.tenant_id),
            str(auth.user_id),
            "db.documents.upload",
            {
                "idempotency_key": cleaned_key,
                "filename": file.filename or "",
                "content_type": file.content_type or "application/octet-stream",
                "payload_b64": payload_b64,
            },
        )
        response = DocumentUploadResponse(
            document_id=uuid.UUID(result_data["document_id"]),
            status=result_data.get("status", "completed"),
            ingestion_job_id=(
                uuid.UUID(result_data["ingestion_job_id"])
                if result_data.get("ingestion_job_id")
                else None
            ),
        )
    else:

        def persist_upload() -> DocumentUploadResponse:
            service = IngestionService(db=db, settings=settings)
            result = service.upload_document(
                auth=auth,
                idempotency_key=cleaned_key,
                filename=file.filename or "",
                content_type=file.content_type or "application/octet-stream",
                payload=payload,
            )
            _safe_audit_commit(
                db=db,
                tenant_id=auth.tenant_id,
                action="documents.upload",
                resource_type="document",
                resource_id=str(result.document_id),
                actor_user_id=auth.user_id,
                details={"filename": file.filename or ""},
            )
            return DocumentUploadResponse(
                document_id=result.document_id,
                status=result.status,
                ingestion_job_id=result.ingestion_job_id,
            )

        response = await run_in_threadpool(persist_upload)

    try:
        await publish_event(
            settings,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            event_type="document.uploaded",
            resource="documents",
            data={"document_id": str(response.document_id), "status": response.status},
        )
    except Exception:  # noqa: BLE001
        logger.warning(
            "Could not publish the document upload notification.",
            extra={
                "tenant_id": str(auth.tenant_id),
                "user_id": str(auth.user_id),
                "document_id": str(response.document_id),
            },
            exc_info=True,
        )

    return response


@router.get(
    "/events/ticket",
    dependencies=[Depends(require_permissions("documents:read"))],
)
def create_document_event_stream_ticket(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, int | str]:
    service = IngestionService(db=db, settings=settings)
    ticket = secrets.token_urlsafe(32)
    service.redis.setex(
        f"document_event_stream_ticket:{ticket}",
        settings.document_event_stream_ticket_ttl_seconds,
        json.dumps(
            {
                "user_id": str(auth.user_id),
                "tenant_id": str(auth.tenant_id),
                "roles": sorted(auth.roles),
                "permissions": sorted(getattr(auth, "permissions", frozenset())),
                "token_id": auth.token_id,
            }
        ),
    )
    return {
        "ticket": ticket,
        "expires_in_seconds": settings.document_event_stream_ticket_ttl_seconds,
    }


@router.get("/events/stream")
async def stream_document_events(
    request: Request,
    token: str | None = Query(default=None, min_length=1),
    ticket: str | None = Query(default=None, min_length=1),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    if ticket:
        auth = _consume_stream_ticket(ticket=ticket, db=db, settings=settings)
    elif token:
        # Backward-compatible API-key path for existing clients. The web UI
        # uses one-time tickets so bearer tokens never appear in URLs.
        auth = _build_stream_auth_context(token=token, db=db, settings=settings)
    else:
        raise ApiError(
            code="AUTH_REQUIRED",
            message="A document event stream ticket is required.",
            status_code=401,
        )
    service = IngestionService(db=db, settings=settings)
    pubsub = cast(Any, service.redis).pubsub()
    channel = f"document_updates:{auth.tenant_id}:{auth.user_id}"
    pubsub.subscribe(channel)

    async def event_stream() -> AsyncIterator[str]:
        last_heartbeat = time.monotonic()
        try:
            yield ": connected\n\n"
            while True:
                if await request.is_disconnected():
                    break

                message = pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if message and message.get("data"):
                    payload = message["data"]
                    if isinstance(payload, bytes):
                        payload = payload.decode("utf-8")
                    yield f"data: {payload}\n\n"
                    last_heartbeat = time.monotonic()
                elif time.monotonic() - last_heartbeat >= 15:
                    yield ": keep-alive\n\n"
                    last_heartbeat = time.monotonic()

                await asyncio.sleep(0.25)
        finally:
            try:
                pubsub.unsubscribe(channel)
            finally:
                pubsub.close()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@router.get(
    "/{document_id}",
    response_model=DocumentMetadataResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_document(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentMetadataResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    document = service.get_document(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    response = _document_metadata_response(document)

    _safe_audit_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="documents.read",
        resource_type="document",
        resource_id=str(document_id),
        actor_user_id=auth.user_id,
    )
    return response


@router.get(
    "/{document_id}/view",
    dependencies=[Depends(require_permissions("documents:read"))],
)
def view_document_file(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    document = service.get_document(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    payload = service.storage.get_bytes(
        bucket=document.storage_bucket,
        object_key=document.storage_object_key,
    )

    _safe_audit_commit(
        db=db,
        tenant_id=auth.tenant_id,
        action="documents.view_file",
        resource_type="document",
        resource_id=str(document_id),
        actor_user_id=auth.user_id,
    )

    return StreamingResponse(
        _single_chunk_iter(payload),
        media_type=document.content_type,
        headers={
            "Content-Disposition": _inline_content_disposition(document.filename),
            "Cache-Control": "private, max-age=3600",
        },
    )


@router.get(
    "/{document_id}/pages/{page_number}",
    dependencies=[Depends(require_permissions("documents:read"))],
)
def render_document_page(
    document_id: uuid.UUID,
    page_number: int,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    _enforce_tenant_scope(request_tenant_id, auth)
    if page_number < 1:
        raise ApiError(
            code="INVALID_PAGE_NUMBER", message="Page number must be positive.", status_code=422
        )
    service = IngestionService(db=db, settings=settings)
    document = service.documents.get_accessible_by_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    if document is None:
        raise ApiError(code="DOCUMENT_NOT_FOUND", message="Document not found", status_code=404)
    payload = service.storage.get_bytes(
        bucket=document.storage_bucket, object_key=document.storage_object_key
    )

    # PDF pages are rendered as images so the existing zoom/thumbnail UI keeps
    # its exact visual behaviour.
    is_pdf = document.content_type == "application/pdf" or document.filename.lower().endswith(
        ".pdf"
    )
    if is_pdf:
        rendered = PdfRenderService(settings).render_pdf_pages(
            payload=payload, page_numbers=[page_number]
        )
        return Response(
            content=rendered[0].image_bytes,
            media_type="image/png",
            headers={
                "Cache-Control": "private, max-age=3600",
                "X-Preview-Mode": "image",
            },
        )

    conversion = ConversionService(settings)
    if conversion.can_render_pdf(document.filename) and (
        shutil.which("soffice") or shutil.which("libreoffice")
    ):
        office_pdf = conversion.convert_to_pdf(filename=document.filename, payload=payload)
        rendered = PdfRenderService(settings).render_pdf_pages(
            payload=office_pdf, page_numbers=[page_number]
        )
        return Response(
            content=rendered[0].image_bytes,
            media_type="image/png",
            headers={
                "Cache-Control": "private, max-age=600",
                "X-Preview-Mode": "image",
                "X-Preview-Source": "office-pdf-render",
            },
        )
    # Browser-displayable images are already page-sized visual documents. Do
    # not send them through text extraction or report them as unsupported.
    if document.content_type.startswith("image/"):
        if page_number != 1:
            raise ApiError(
                code="PAGE_NOT_FOUND",
                message="This image document has one preview page.",
                status_code=404,
            )
        return Response(
            content=payload,
            media_type=document.content_type,
            headers={
                "Cache-Control": "private, max-age=3600",
                "X-Preview-Mode": "image",
            },
        )

    # Office, CSV, Markdown, JSON, email, and source-code files are extracted
    # into persisted chunks. Returning the requested page's chunks makes the
    # same preview surface useful for every format, even when the source has
    # no reliable visual page renderer (for example XLSX sheets or DOCX flow).
    page_chunks = (
        db.query(DocumentChunk)
        .filter(
            DocumentChunk.document_id == document_id,
            DocumentChunk.tenant_id == auth.tenant_id,
        )
        .order_by(DocumentChunk.chunk_index.asc())
        .all()
    )
    exact_page = [
        chunk
        for chunk in page_chunks
        if isinstance(chunk.chunk_metadata, dict)
        and str(chunk.chunk_metadata.get("page_number", "")) == str(page_number)
    ]
    selected_chunks = exact_page or page_chunks
    if not selected_chunks:
        raise ApiError(
            code="PREVIEW_NOT_READY",
            message="Text preview is not available until document extraction completes.",
            status_code=409,
        )
    content = "\n\n".join(chunk.content for chunk in selected_chunks)
    return Response(
        content=content,
        media_type="text/plain",
        headers={
            "Cache-Control": "private, max-age=60",
            "X-Preview-Mode": "text",
            "X-Preview-Page": str(page_number),
            "X-Preview-Page-Exact": "true" if exact_page else "false",
        },
    )


@router.get(
    "/{document_id}/pages/{page_number}/thumbnail",
    dependencies=[Depends(require_permissions("documents:read"))],
)
def render_document_page_thumbnail(
    document_id: uuid.UUID,
    page_number: int,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Render the same authenticated page surface with a cacheable thumbnail contract."""
    response = render_document_page(document_id, page_number, request_tenant_id, auth, db, settings)
    response.headers["X-Preview-Variant"] = "thumbnail"
    response.headers["Cache-Control"] = "private, max-age=3600"
    return response
