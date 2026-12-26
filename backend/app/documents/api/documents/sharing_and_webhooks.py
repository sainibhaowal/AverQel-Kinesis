from __future__ import annotations

from fastapi import Depends, Query

from .shared import (
    UTC,
    ApiError,
    AuthContext,
    Comment,
    ConnectorSecretCrypto,
    ConnectorSecretCryptoError,
    ConversionService,
    Document,
    DocumentChunk,
    DocumentCommentCreate,
    DocumentCommentResponse,
    DocumentCommentUpdate,
    DocumentShare,
    DocumentShareCreate,
    DocumentShareLink,
    DocumentShareLinkCreate,
    DocumentShareLinkResolveResponse,
    DocumentShareLinkResponse,
    DocumentShareResponse,
    DocumentWebhookCreate,
    DocumentWebhookDelivery,
    DocumentWebhookDeliveryResponse,
    DocumentWebhookResponse,
    DocumentWebhookSubscription,
    DocumentWebhookUpdate,
    IngestionService,
    PdfRenderService,
    Response,
    Session,
    Settings,
    StorageService,
    User,
    WebhookEndpointError,
    _attachment_content_disposition,
    _enforce_tenant_scope,
    _webhook_response,
    and_,
    base64,
    binascii,
    datetime,
    generate_uuid7_with_fallback,
    get_auth_context,
    get_db,
    get_settings,
    hashlib,
    json,
    logger,
    or_,
    require_permissions,
    require_request_tenant_id,
    router,
    secrets,
    set_db_tenant_context,
    shutil,
    timedelta,
    uuid,
    validate_webhook_endpoint,
)  # noqa: F401


@router.get(
    "/webhooks",
    response_model=list[DocumentWebhookResponse],
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def list_document_webhooks(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[DocumentWebhookResponse]:
    _enforce_tenant_scope(request_tenant_id, auth)
    rows = (
        db.query(DocumentWebhookSubscription)
        .filter(DocumentWebhookSubscription.tenant_id == auth.tenant_id)
        .order_by(DocumentWebhookSubscription.created_at.asc())
        .all()
    )
    return [_webhook_response(row) for row in rows]


@router.post(
    "/webhooks",
    response_model=DocumentWebhookResponse,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def create_document_webhook(
    payload: DocumentWebhookCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentWebhookResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    endpoint = str(payload.endpoint_url)
    try:
        validate_webhook_endpoint(endpoint, environment=settings.env)
    except WebhookEndpointError as exc:
        raise ApiError(code="WEBHOOK_ENDPOINT_INVALID", message=str(exc), status_code=422) from exc
    if (
        db.query(DocumentWebhookSubscription.id)
        .filter(
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
            DocumentWebhookSubscription.endpoint_url == endpoint,
        )
        .first()
    ):
        raise ApiError(
            code="WEBHOOK_EXISTS",
            message="A webhook for this endpoint already exists.",
            status_code=409,
        )
    secret = secrets.token_urlsafe(32)
    try:
        encrypted = ConnectorSecretCrypto(settings).encrypt(
            secret, aad=str(auth.tenant_id).encode()
        )
    except ConnectorSecretCryptoError as exc:
        raise ApiError(
            code="WEBHOOK_SECRET_UNAVAILABLE",
            message="Webhook encryption is not configured.",
            status_code=503,
        ) from exc
    row = DocumentWebhookSubscription(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        created_by_user_id=auth.user_id,
        endpoint_url=endpoint,
        event_types=list(dict.fromkeys(payload.event_types)),
        secret_ciphertext=encrypted.ciphertext,
        secret_nonce=encrypted.nonce,
        secret_kid=encrypted.kid,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _webhook_response(row, secret=secret)


@router.delete(
    "/webhooks/{webhook_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def delete_document_webhook(
    webhook_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = (
        db.query(DocumentWebhookSubscription)
        .filter(
            DocumentWebhookSubscription.id == webhook_id,
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="WEBHOOK_NOT_FOUND", message="Webhook subscription was not found.", status_code=404
        )
    db.delete(row)
    db.commit()
    return Response(status_code=204)


@router.patch(
    "/webhooks/{webhook_id}",
    response_model=DocumentWebhookResponse,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def update_document_webhook(
    webhook_id: uuid.UUID,
    payload: DocumentWebhookUpdate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentWebhookResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = (
        db.query(DocumentWebhookSubscription)
        .filter(
            DocumentWebhookSubscription.id == webhook_id,
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="WEBHOOK_NOT_FOUND", message="Webhook subscription was not found.", status_code=404
        )
    if payload.endpoint_url is not None:
        endpoint = str(payload.endpoint_url)
        try:
            validate_webhook_endpoint(endpoint, environment=settings.env)
        except WebhookEndpointError as exc:
            raise ApiError(
                code="WEBHOOK_ENDPOINT_INVALID", message=str(exc), status_code=422
            ) from exc
        duplicate = (
            db.query(DocumentWebhookSubscription.id)
            .filter(
                DocumentWebhookSubscription.tenant_id == auth.tenant_id,
                DocumentWebhookSubscription.endpoint_url == endpoint,
                DocumentWebhookSubscription.id != webhook_id,
            )
            .first()
        )
        if duplicate:
            raise ApiError(
                code="WEBHOOK_EXISTS",
                message="A webhook for this endpoint already exists.",
                status_code=409,
            )
        row.endpoint_url = endpoint
    if payload.event_types is not None:
        row.event_types = list(dict.fromkeys(payload.event_types))
    if payload.active is not None:
        row.active = payload.active
        if payload.active:
            row.disabled_reason = None
    db.commit()
    db.refresh(row)
    return _webhook_response(row)


@router.post(
    "/webhooks/{webhook_id}/rotate-secret",
    response_model=DocumentWebhookResponse,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def rotate_document_webhook_secret(
    webhook_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentWebhookResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = (
        db.query(DocumentWebhookSubscription)
        .filter(
            DocumentWebhookSubscription.id == webhook_id,
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="WEBHOOK_NOT_FOUND", message="Webhook subscription was not found.", status_code=404
        )
    secret = secrets.token_urlsafe(32)
    try:
        encrypted = ConnectorSecretCrypto(settings).encrypt(
            secret, aad=str(auth.tenant_id).encode()
        )
    except ConnectorSecretCryptoError as exc:
        raise ApiError(
            code="WEBHOOK_SECRET_UNAVAILABLE",
            message="Webhook encryption is not configured.",
            status_code=503,
        ) from exc
    row.secret_ciphertext = encrypted.ciphertext
    row.secret_nonce = encrypted.nonce
    row.secret_kid = encrypted.kid
    row.secret_rotated_at = datetime.now(UTC)
    row.last_error = None
    row.disabled_reason = None
    row.failure_count = 0
    row.active = True
    db.commit()
    db.refresh(row)
    return _webhook_response(row, secret=secret)


@router.post(
    "/webhooks/{webhook_id}/test",
    status_code=202,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def test_document_webhook(
    webhook_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = (
        db.query(DocumentWebhookSubscription)
        .filter(
            DocumentWebhookSubscription.id == webhook_id,
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="WEBHOOK_NOT_FOUND", message="Webhook subscription was not found.", status_code=404
        )
    from app.documents.workers.tasks_webhooks import dispatch_document_webhooks

    event_id = str(uuid.uuid4())
    subscribed_types = [str(item) for item in (row.event_types or []) if item]
    test_event_type = (
        "document.status.updated"
        if "document.status.updated" in subscribed_types or not subscribed_types
        else subscribed_types[0]
    )
    dispatch_document_webhooks.delay(
        tenant_id=str(auth.tenant_id),
        subscription_id=str(webhook_id),
        event={
            "event_id": event_id,
            "type": test_event_type,
            "resource": "webhook_test",
            "data": {"test": True, "webhook_id": str(webhook_id), "status": "test"},
        },
    )
    return {"event_id": event_id, "status": "queued"}


@router.get(
    "/webhooks/{webhook_id}/deliveries",
    response_model=list[DocumentWebhookDeliveryResponse],
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def list_document_webhook_deliveries(
    webhook_id: uuid.UUID,
    response: Response,
    limit: int = Query(default=100, ge=1, le=500),
    cursor: str | None = Query(default=None, max_length=512),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[DocumentWebhookDeliveryResponse]:
    _enforce_tenant_scope(request_tenant_id, auth)
    if (
        db.query(DocumentWebhookSubscription.id)
        .filter(
            DocumentWebhookSubscription.id == webhook_id,
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
        )
        .first()
        is None
    ):
        raise ApiError(
            code="WEBHOOK_NOT_FOUND", message="Webhook subscription was not found.", status_code=404
        )
    query = db.query(DocumentWebhookDelivery).filter(
        DocumentWebhookDelivery.tenant_id == auth.tenant_id,
        DocumentWebhookDelivery.subscription_id == webhook_id,
    )
    if cursor:
        try:
            decoded = json.loads(base64.urlsafe_b64decode(cursor.encode() + b"===").decode())
            cursor_created_at = datetime.fromisoformat(str(decoded["created_at"]))
            cursor_id = uuid.UUID(str(decoded["id"]))
        except (
            ValueError,
            KeyError,
            TypeError,
            json.JSONDecodeError,
            UnicodeDecodeError,
            binascii.Error,
        ) as exc:
            raise ApiError(
                code="WEBHOOK_CURSOR_INVALID",
                message="Delivery history cursor is invalid.",
                status_code=422,
            ) from exc
        query = query.filter(
            or_(
                DocumentWebhookDelivery.created_at < cursor_created_at,
                and_(
                    DocumentWebhookDelivery.created_at == cursor_created_at,
                    DocumentWebhookDelivery.id < cursor_id,
                ),
            )
        )
    rows = (
        query.order_by(DocumentWebhookDelivery.created_at.desc(), DocumentWebhookDelivery.id.desc())
        .limit(limit + 1)
        .all()
    )
    if len(rows) > limit:
        next_row = rows[limit - 1]
        next_cursor = base64.urlsafe_b64encode(
            json.dumps(
                {"created_at": next_row.created_at.isoformat(), "id": str(next_row.id)},
                separators=(",", ":"),
            ).encode()
        ).decode()
        response.headers["X-Next-Cursor"] = next_cursor
        rows = rows[:limit]
    return [DocumentWebhookDeliveryResponse.model_validate(row) for row in rows]


@router.post(
    "/webhooks/{webhook_id}/deliveries/{delivery_id}/retry",
    status_code=202,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def retry_document_webhook_delivery(
    webhook_id: uuid.UUID,
    delivery_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    _enforce_tenant_scope(request_tenant_id, auth)
    delivery = (
        db.query(DocumentWebhookDelivery)
        .filter(
            DocumentWebhookDelivery.id == delivery_id,
            DocumentWebhookDelivery.subscription_id == webhook_id,
            DocumentWebhookDelivery.tenant_id == auth.tenant_id,
        )
        .first()
    )
    if delivery is None:
        raise ApiError(
            code="WEBHOOK_DELIVERY_NOT_FOUND", message="Delivery was not found.", status_code=404
        )
    subscription = (
        db.query(DocumentWebhookSubscription)
        .filter(
            DocumentWebhookSubscription.id == webhook_id,
            DocumentWebhookSubscription.tenant_id == auth.tenant_id,
        )
        .first()
    )
    if subscription is None:
        raise ApiError(
            code="WEBHOOK_NOT_FOUND", message="Webhook subscription was not found.", status_code=404
        )
    if not subscription.active:
        raise ApiError(
            code="WEBHOOK_INACTIVE",
            message="Resume the webhook before retrying a delivery.",
            status_code=409,
        )
    if delivery.status == "delivered":
        raise ApiError(
            code="WEBHOOK_DELIVERY_COMPLETE",
            message="This delivery already succeeded.",
            status_code=409,
        )
    delivery.status = "queued"
    delivery.error_message = None
    delivery.completed_at = None
    db.commit()
    from app.documents.workers.tasks_webhooks import deliver_document_webhook

    try:
        deliver_document_webhook.delay(
            subscription_id=str(webhook_id),
            delivery_id=str(delivery_id),
            tenant_id=str(auth.tenant_id),
            event=dict(delivery.payload or {}),
        )
    except Exception:  # noqa: BLE001
        logger.exception("Webhook manual retry remained in the durable outbox")
    return {"id": str(delivery_id), "status": "queued"}


@router.post(
    "/{document_id}/share-links",
    response_model=DocumentShareLinkResponse,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def create_document_share_link(
    document_id: uuid.UUID,
    payload: DocumentShareLinkCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentShareLinkResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    document = IngestionService(db=db, settings=settings).documents.get_by_id(
        tenant_id=auth.tenant_id, document_id=document_id
    )
    if document is None or document.uploaded_by_user_id != auth.user_id:
        raise ApiError(
            code="SHARE_LINK_FORBIDDEN",
            message="Only the document owner can create share links.",
            status_code=403,
        )
    token = secrets.token_urlsafe(32)
    row = DocumentShareLink(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        document_id=document_id,
        created_by_user_id=auth.user_id,
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        expires_at=datetime.now(UTC) + timedelta(seconds=payload.expires_in_seconds),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return DocumentShareLinkResponse(
        id=row.id,
        document_id=row.document_id,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        created_at=row.created_at,
        share_token=token,
    )


@router.get(
    "/{document_id}/share-links",
    response_model=list[DocumentShareLinkResponse],
    dependencies=[Depends(require_permissions("documents:read"))],
)
def list_document_share_links(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[DocumentShareLinkResponse]:
    _enforce_tenant_scope(request_tenant_id, auth)
    document = IngestionService(db=db, settings=settings).documents.get_accessible_by_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
        include_quarantined=True,
    )
    if document is None:
        raise ApiError(code="DOCUMENT_NOT_FOUND", message="Document not found.", status_code=404)
    rows = (
        db.query(DocumentShareLink)
        .filter(
            DocumentShareLink.tenant_id == auth.tenant_id,
            DocumentShareLink.document_id == document_id,
        )
        .order_by(DocumentShareLink.created_at.desc())
        .all()
    )
    return [
        DocumentShareLinkResponse(
            id=row.id,
            document_id=row.document_id,
            expires_at=row.expires_at,
            revoked_at=row.revoked_at,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.delete(
    "/share-links/{link_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def revoke_document_share_link(
    link_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = (
        db.query(DocumentShareLink)
        .filter(
            DocumentShareLink.id == link_id,
            DocumentShareLink.tenant_id == auth.tenant_id,
            DocumentShareLink.created_by_user_id == auth.user_id,
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="SHARE_LINK_NOT_FOUND", message="Share link was not found.", status_code=404
        )
    row.revoked_at = datetime.now(UTC)
    db.commit()
    return Response(status_code=204)


@router.get(
    "/share-links/{link_id}/resolve",
    response_model=DocumentShareLinkResolveResponse,
)
def resolve_document_share_link(
    link_id: uuid.UUID,
    token: str = Query(..., min_length=20, max_length=256),
    db: Session = Depends(get_db),
) -> DocumentShareLinkResolveResponse:
    # Token hashes are globally unique and the token is the only bearer
    # credential. Bypass is limited to this exact token lookup and document.
    set_db_tenant_context(db, "bypass")
    row = (
        db.query(DocumentShareLink)
        .filter(
            DocumentShareLink.id == link_id,
            DocumentShareLink.token_hash == hashlib.sha256(token.encode()).hexdigest(),
        )
        .first()
    )
    now = datetime.now(UTC)
    if row is None or row.revoked_at is not None or row.expires_at <= now:
        raise ApiError(
            code="SHARE_LINK_INVALID",
            message="This share link is invalid or expired.",
            status_code=404,
        )
    document = (
        db.query(Document)
        .filter(
            Document.id == row.document_id,
            Document.tenant_id == row.tenant_id,
            Document.is_deleted.is_(False),
        )
        .first()
    )
    if document is None:
        raise ApiError(
            code="DOCUMENT_NOT_FOUND",
            message="The shared document is no longer available.",
            status_code=404,
        )
    chunks = (
        db.query(DocumentChunk)
        .filter(
            DocumentChunk.tenant_id == row.tenant_id, DocumentChunk.document_id == row.document_id
        )
        .order_by(DocumentChunk.chunk_index.asc())
        .all()
    )
    return DocumentShareLinkResolveResponse(
        document_id=document.id,
        filename=document.filename,
        content_type=document.content_type,
        expires_at=row.expires_at,
        content="\n\n".join(chunk.content for chunk in chunks),
    )


@router.get("/share-links/{link_id}/download")
def download_shared_document(
    link_id: uuid.UUID,
    token: str = Query(..., min_length=20, max_length=256),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Download the original shared file after validating the bearer token."""
    set_db_tenant_context(db, "bypass")
    row = (
        db.query(DocumentShareLink)
        .filter(
            DocumentShareLink.id == link_id,
            DocumentShareLink.token_hash == hashlib.sha256(token.encode()).hexdigest(),
        )
        .first()
    )
    now = datetime.now(UTC)
    if row is None or row.revoked_at is not None or row.expires_at <= now:
        raise ApiError(
            code="SHARE_LINK_INVALID",
            message="This share link is invalid or expired.",
            status_code=404,
        )
    document = (
        db.query(Document)
        .filter(
            Document.id == row.document_id,
            Document.tenant_id == row.tenant_id,
            Document.is_deleted.is_(False),
        )
        .first()
    )
    if document is None:
        raise ApiError(
            code="DOCUMENT_NOT_FOUND",
            message="The shared document is no longer available.",
            status_code=404,
        )
    payload = StorageService(settings).get_bytes(
        bucket=document.storage_bucket,
        object_key=document.storage_object_key,
    )
    return Response(
        content=payload,
        media_type=document.content_type or "application/octet-stream",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": _attachment_content_disposition(document.filename),
        },
    )


@router.get("/share-links/{link_id}/pages/{page_number}")
def render_shared_document_page(
    link_id: uuid.UUID,
    page_number: int,
    token: str = Query(..., min_length=20, max_length=256),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Render a page through the same visual pipeline as authenticated previews.

    The bearer token is checked before storage access. This endpoint deliberately
    exposes only the rendered page bytes, never the tenant, storage key, or
    authenticated document route.
    """
    if page_number < 1:
        raise ApiError(
            code="INVALID_PAGE_NUMBER", message="Page number must be positive.", status_code=422
        )
    set_db_tenant_context(db, "bypass")
    row = (
        db.query(DocumentShareLink)
        .filter(
            DocumentShareLink.id == link_id,
            DocumentShareLink.token_hash == hashlib.sha256(token.encode()).hexdigest(),
        )
        .first()
    )
    now = datetime.now(UTC)
    if row is None or row.revoked_at is not None or row.expires_at <= now:
        raise ApiError(
            code="SHARE_LINK_INVALID",
            message="This share link is invalid or expired.",
            status_code=404,
        )
    document = (
        db.query(Document)
        .filter(
            Document.id == row.document_id,
            Document.tenant_id == row.tenant_id,
            Document.is_deleted.is_(False),
        )
        .first()
    )
    if document is None:
        raise ApiError(
            code="DOCUMENT_NOT_FOUND",
            message="The shared document is no longer available.",
            status_code=404,
        )
    payload = StorageService(settings).get_bytes(
        bucket=document.storage_bucket,
        object_key=document.storage_object_key,
    )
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
            headers={"Cache-Control": "private, max-age=300", "X-Preview-Mode": "image"},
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
                "Cache-Control": "private, max-age=300",
                "X-Preview-Mode": "image",
                "X-Preview-Source": "office-pdf-render",
            },
        )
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
            headers={"Cache-Control": "private, max-age=300", "X-Preview-Mode": "image"},
        )
    raise ApiError(
        code="PREVIEW_NOT_AVAILABLE",
        message="This shared file has no visual page renderer.",
        status_code=422,
    )


@router.get(
    "/{document_id}/comments",
    response_model=list[DocumentCommentResponse],
    dependencies=[Depends(require_permissions("documents:read"))],
)
def list_document_comments(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[DocumentCommentResponse]:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = IngestionService(db=db, settings=settings)
    service.get_document(tenant_id=auth.tenant_id, document_id=document_id, user_id=auth.user_id)
    rows = (
        db.query(Comment)
        .filter(
            Comment.tenant_id == auth.tenant_id,
            Comment.target_type == "document",
            Comment.target_id == document_id,
        )
        .order_by(Comment.created_at.asc())
        .all()
    )
    return [
        DocumentCommentResponse(
            id=row.id,
            document_id=document_id,
            user_id=row.user_id,
            content=row.content,
            mentions=[uuid.UUID(value) for value in (row.mentions or [])],
            parent_id=row.parent_id,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


@router.get(
    "/{document_id}/shares",
    response_model=list[DocumentShareResponse],
    dependencies=[Depends(require_permissions("documents:read"))],
)
def list_document_shares(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[DocumentShareResponse]:
    _enforce_tenant_scope(request_tenant_id, auth)
    document = IngestionService(db=db, settings=settings).documents.get_accessible_by_id(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
        include_quarantined=True,
    )
    if document is None:
        raise ApiError(code="DOCUMENT_NOT_FOUND", message="Document not found.", status_code=404)
    rows = (
        db.query(DocumentShare)
        .filter(DocumentShare.tenant_id == auth.tenant_id, DocumentShare.document_id == document_id)
        .order_by(DocumentShare.created_at.asc())
        .all()
    )
    return [DocumentShareResponse.model_validate(row) for row in rows]


@router.post(
    "/{document_id}/shares",
    response_model=DocumentShareResponse,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def share_document(
    document_id: uuid.UUID,
    payload: DocumentShareCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentShareResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    document = IngestionService(db=db, settings=settings).documents.get_by_id(
        tenant_id=auth.tenant_id, document_id=document_id
    )
    if document is None or document.uploaded_by_user_id != auth.user_id:
        raise ApiError(
            code="DOCUMENT_SHARE_FORBIDDEN",
            message="Only the document owner can manage direct shares.",
            status_code=403,
        )
    recipient = (
        db.query(User.id)
        .filter(
            User.id == payload.user_id, User.tenant_id == auth.tenant_id, User.is_active.is_(True)
        )
        .first()
    )
    if recipient is None:
        raise ApiError(
            code="SHARE_RECIPIENT_NOT_FOUND",
            message="The recipient is not an active user in this tenant.",
            status_code=404,
        )
    row = (
        db.query(DocumentShare)
        .filter(
            DocumentShare.tenant_id == auth.tenant_id,
            DocumentShare.document_id == document_id,
            DocumentShare.user_id == payload.user_id,
        )
        .first()
    )
    if row is None:
        row = DocumentShare(
            id=generate_uuid7_with_fallback(),
            tenant_id=auth.tenant_id,
            document_id=document_id,
            user_id=payload.user_id,
            role=payload.role,
            created_by_user_id=auth.user_id,
        )
        db.add(row)
    else:
        row.role = payload.role
    db.commit()
    db.refresh(row)
    return DocumentShareResponse.model_validate(row)


@router.delete(
    "/{document_id}/shares/{share_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def revoke_document_share(
    document_id: uuid.UUID,
    share_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    _enforce_tenant_scope(request_tenant_id, auth)
    document = IngestionService(db=db, settings=settings).documents.get_by_id(
        tenant_id=auth.tenant_id, document_id=document_id
    )
    if document is None or document.uploaded_by_user_id != auth.user_id:
        raise ApiError(
            code="DOCUMENT_SHARE_FORBIDDEN",
            message="Only the document owner can manage direct shares.",
            status_code=403,
        )
    row = (
        db.query(DocumentShare)
        .filter(
            DocumentShare.id == share_id,
            DocumentShare.tenant_id == auth.tenant_id,
            DocumentShare.document_id == document_id,
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="DOCUMENT_SHARE_NOT_FOUND", message="Share grant was not found.", status_code=404
        )
    db.delete(row)
    db.commit()
    return Response(status_code=204)


@router.post(
    "/{document_id}/comments",
    response_model=DocumentCommentResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def create_document_comment(
    document_id: uuid.UUID,
    payload: DocumentCommentCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentCommentResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = IngestionService(db=db, settings=settings)
    service.get_document(tenant_id=auth.tenant_id, document_id=document_id, user_id=auth.user_id)
    if (
        payload.parent_id is not None
        and db.query(Comment.id)
        .filter(
            Comment.id == payload.parent_id,
            Comment.tenant_id == auth.tenant_id,
            Comment.target_type == "document",
            Comment.target_id == document_id,
        )
        .first()
        is None
    ):
        raise ApiError(
            code="COMMENT_PARENT_NOT_FOUND",
            message="Parent comment was not found.",
            status_code=404,
        )
    mentioned = list(dict.fromkeys(payload.mentions))
    valid_mentions = {
        user_id
        for (user_id,) in db.query(User.id)
        .filter(User.tenant_id == auth.tenant_id, User.id.in_(mentioned))
        .all()
    }
    if len(valid_mentions) != len(mentioned):
        raise ApiError(
            code="COMMENT_MENTION_FORBIDDEN",
            message="One or more mentioned users are not in this tenant.",
            status_code=422,
        )
    row = Comment(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        target_type="document",
        target_id=document_id,
        parent_id=payload.parent_id,
        content=payload.content.strip(),
        mentions=[str(user_id) for user_id in mentioned],
    )
    db.add(row)
    db.commit()
    return DocumentCommentResponse(
        id=row.id,
        document_id=document_id,
        user_id=row.user_id,
        content=row.content,
        mentions=[uuid.UUID(value) for value in (row.mentions or [])],
        parent_id=row.parent_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.patch(
    "/comments/{comment_id}",
    response_model=DocumentCommentResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def update_document_comment(
    comment_id: uuid.UUID,
    payload: DocumentCommentUpdate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> DocumentCommentResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = (
        db.query(Comment)
        .filter(
            Comment.id == comment_id,
            Comment.tenant_id == auth.tenant_id,
            Comment.user_id == auth.user_id,
            Comment.target_type == "document",
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="COMMENT_NOT_FOUND",
            message="Comment not found or not owned by the current user.",
            status_code=404,
        )
    mentioned = list(dict.fromkeys(payload.mentions))
    valid_mentions = {
        user_id
        for (user_id,) in db.query(User.id)
        .filter(User.tenant_id == auth.tenant_id, User.id.in_(mentioned))
        .all()
    }
    if len(valid_mentions) != len(mentioned):
        raise ApiError(
            code="COMMENT_MENTION_FORBIDDEN",
            message="One or more mentioned users are not in this tenant.",
            status_code=422,
        )
    row.content = payload.content.strip()
    row.mentions = [str(user_id) for user_id in mentioned]
    db.commit()
    db.refresh(row)
    return DocumentCommentResponse(
        id=row.id,
        document_id=row.target_id,
        user_id=row.user_id,
        content=row.content,
        mentions=[uuid.UUID(value) for value in (row.mentions or [])],
        parent_id=row.parent_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.delete(
    "/comments/{comment_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def delete_document_comment(
    comment_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = (
        db.query(Comment)
        .filter(
            Comment.id == comment_id,
            Comment.tenant_id == auth.tenant_id,
            Comment.user_id == auth.user_id,
            Comment.target_type == "document",
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="COMMENT_NOT_FOUND",
            message="Comment not found or not owned by the current user.",
            status_code=404,
        )
    db.delete(row)
    db.commit()
    return Response(status_code=204)
