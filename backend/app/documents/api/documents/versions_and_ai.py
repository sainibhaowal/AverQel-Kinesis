from __future__ import annotations

from fastapi import Depends, Query

from .shared import (
    UTC,
    ApiError,
    AuthContext,
    DocumentAIAction,
    DocumentAIActionRequest,
    DocumentAIActionResponse,
    DocumentChunk,
    DocumentQualityResponse,
    DocumentUploadResponse,
    DocumentVersionDiffResponse,
    DocumentVersionsResponse,
    IngestionService,
    Session,
    Settings,
    _enforce_tenant_scope,
    datetime,
    difflib,
    generate_uuid7_with_fallback,
    get_auth_context,
    get_db,
    get_settings,
    json,
    require_permissions,
    require_request_tenant_id,
    router,
    uuid,
)  # noqa: F401


@router.get(
    "/{document_id}/versions",
    response_model=DocumentVersionsResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_document_versions(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentVersionsResponse:
    _enforce_tenant_scope(request_tenant_id, auth)

    service = IngestionService(db=db, settings=settings)
    document = service.get_document(
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
    )
    versions = service.documents.get_version_history(
        tenant_id=auth.tenant_id,
        document_id=document.id,
    )
    accessible_ids = service.documents.get_accessible_document_ids(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        include_quarantined=True,
    )
    versions = [version for version in versions if version.id in accessible_ids]

    from app.documents.schemas.documents import DocumentVersionHistory

    root_id = versions[-1].id if versions else document_id
    return DocumentVersionsResponse(
        root_document_id=root_id,
        versions=[
            DocumentVersionHistory(
                document_id=v.id,
                version=v.version,
                created_at=v.created_at,
                sha256_hash=v.sha256_hash,
                status=v.status,
            )
            for v in versions
        ],
    )


@router.get(
    "/{document_id}/versions/diff",
    response_model=DocumentVersionDiffResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def compare_document_versions(
    document_id: uuid.UUID,
    compare_to: uuid.UUID = Query(...),  # noqa: B008
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentVersionDiffResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = IngestionService(db=db, settings=settings)
    left = service.get_document(
        tenant_id=auth.tenant_id, document_id=document_id, user_id=auth.user_id
    )
    right = service.get_document(
        tenant_id=auth.tenant_id, document_id=compare_to, user_id=auth.user_id
    )
    if left.filename != right.filename:
        raise ApiError(
            code="VERSION_LINEAGE_MISMATCH",
            message="Versions must belong to the same filename lineage.",
            status_code=409,
        )

    def content(document_id: uuid.UUID) -> list[str]:
        return [
            chunk.content
            for chunk in db.query(DocumentChunk)
            .filter(
                DocumentChunk.tenant_id == auth.tenant_id, DocumentChunk.document_id == document_id
            )
            .order_by(DocumentChunk.chunk_index.asc())
            .all()
        ]

    left_lines, right_lines = content(left.id), content(right.id)
    diff = "".join(
        difflib.unified_diff(
            left_lines,
            right_lines,
            fromfile=f"v{left.version}",
            tofile=f"v{right.version}",
            lineterm="",
        )
    )
    return DocumentVersionDiffResponse(
        from_document_id=left.id,
        to_document_id=right.id,
        from_version=left.version,
        to_version=right.version,
        changed=left.sha256_hash != right.sha256_hash,
        unified_diff=diff[:200_000],
    )


@router.post(
    "/{document_id}/versions/{version_id}/restore",
    response_model=DocumentUploadResponse,
    dependencies=[Depends(require_permissions("documents:upload"))],
)
def restore_document_version(
    document_id: uuid.UUID,
    version_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentUploadResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = IngestionService(db=db, settings=settings)
    current = service.get_document(
        tenant_id=auth.tenant_id, document_id=document_id, user_id=auth.user_id
    )
    source = service.get_document(
        tenant_id=auth.tenant_id, document_id=version_id, user_id=auth.user_id
    )
    if current.filename != source.filename:
        raise ApiError(
            code="VERSION_LINEAGE_MISMATCH",
            message="Version does not belong to this document lineage.",
            status_code=409,
        )
    payload = service.storage.get_bytes(
        bucket=source.storage_bucket, object_key=source.storage_object_key
    )
    result = service.upload_document(
        auth=auth,
        idempotency_key=f"restore:{current.id}:{source.id}:{source.sha256_hash}",
        filename=current.filename,
        content_type=source.content_type,
        payload=payload,
    )
    return DocumentUploadResponse(
        document_id=result.document_id,
        status=result.status,
        ingestion_job_id=result.ingestion_job_id,
    )


@router.post(
    "/{document_id}/actions",
    response_model=DocumentAIActionResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def run_document_ai_action(
    document_id: uuid.UUID,
    payload: DocumentAIActionRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentAIActionResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = IngestionService(db=db, settings=settings)
    service.get_document(tenant_id=auth.tenant_id, document_id=document_id, user_id=auth.user_id)
    target_ids = [document_id]
    if payload.compare_document_id is not None:
        service.get_document(
            tenant_id=auth.tenant_id, document_id=payload.compare_document_id, user_id=auth.user_id
        )
        target_ids.append(payload.compare_document_id)
    action_record = DocumentAIAction(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        document_id=document_id,
        user_id=auth.user_id,
        action=payload.action,
        instruction=payload.instruction or "",
        compare_document_id=payload.compare_document_id,
        status="running",
    )
    db.add(action_record)
    db.commit()
    prompts = {
        "summarize": "Provide a concise, grounded summary with key findings, limitations, and important entities.",
        "extract": "Extract the important structured facts, dates, people, organizations, metrics, and actions from the selected document.",
        "faqs": "Generate a useful FAQ with grounded answers from the selected document.",
        "compare": "Compare the selected documents and explain the material similarities, differences, and changes.",
    }
    instruction = payload.instruction.strip() if payload.instruction else ""
    from app.query.services.agent.query_service import QueryService

    try:
        result = QueryService(db=db, settings=settings).execute(
            auth=auth,
            query_text=f"{prompts[payload.action]} {instruction}".strip(),
            top_k=20,
            filters={"document_ids": target_ids},
            document_ids=target_ids,
            created_at_from=None,
            created_at_to=None,
            source_types=None,
            min_extraction_coverage=None,
            max_extraction_coverage=None,
            conversation_id=None,
            search_mode="hybrid",
        )
    except Exception as exc:  # noqa: BLE001
        action_record.status = "failed"
        action_record.error_message = str(exc)[:4000]
        action_record.completed_at = datetime.now(UTC)
        db.commit()
        raise
    action_record.status = "completed"
    action_record.answer = (
        result.answer if isinstance(result.answer, str) else json.dumps(result.answer)
    )
    action_record.confidence = result.confidence
    action_record.citations = list(result.citations or [])
    action_record.trace_id = result.trace_id
    action_record.completed_at = datetime.now(UTC)
    db.commit()
    return DocumentAIActionResponse(
        action_id=action_record.id,
        action=payload.action,
        answer=result.answer,
        confidence=result.confidence,
        citations=result.citations,
        trace_id=result.trace_id,
    )


@router.get(
    "/actions/{action_id}",
    response_model=DocumentAIActionResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_document_ai_action(
    action_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> DocumentAIActionResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = (
        db.query(DocumentAIAction)
        .filter(
            DocumentAIAction.id == action_id,
            DocumentAIAction.tenant_id == auth.tenant_id,
            DocumentAIAction.user_id == auth.user_id,
        )
        .first()
    )
    if row is None:
        raise ApiError(
            code="AI_ACTION_NOT_FOUND", message="Document action was not found.", status_code=404
        )
    return DocumentAIActionResponse(
        action_id=row.id,
        action=row.action,
        answer=row.answer or "",
        confidence=row.confidence or 0.0,
        citations=list(row.citations or []),
        trace_id=row.trace_id or "",
    )


@router.get(
    "/{document_id}/quality",
    response_model=DocumentQualityResponse,
    dependencies=[Depends(require_permissions("documents:read"))],
)
def get_document_quality(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentQualityResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = IngestionService(db=db, settings=settings)
    document = service.get_document(
        tenant_id=auth.tenant_id, document_id=document_id, user_id=auth.user_id
    )
    chunks = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.tenant_id == auth.tenant_id, DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index.asc())
        .all()
    )
    pages = sorted(
        {
            int(chunk.chunk_metadata["page_number"])
            for chunk in chunks
            if isinstance(chunk.chunk_metadata, dict)
            and str(chunk.chunk_metadata.get("page_number", "")).isdigit()
        }
    )
    missing = list(range(pages[0], pages[-1] + 1)) if pages else []
    missing = [page for page in missing if page not in pages]
    return DocumentQualityResponse(
        document_id=document.id,
        extraction_method=document.extraction_method,
        extraction_coverage_score=document.extraction_coverage_score,
        ocr_used=document.extraction_ocr_used,
        vision_used=document.extraction_vision_used,
        warnings=list(document.extraction_warnings or []),
        total_chunks=len(chunks),
        low_quality_chunks=sum(
            1 for chunk in chunks if chunk.quality_score is not None and chunk.quality_score < 0.5
        ),
        page_numbers=pages,
        missing_page_numbers=missing,
    )
