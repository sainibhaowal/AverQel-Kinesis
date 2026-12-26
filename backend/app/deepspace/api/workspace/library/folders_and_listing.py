from __future__ import annotations

from typing import Literal

from fastapi import Depends, Query

from .shared import (
    _EXTRACTABLE_LIBRARY_TYPES,
    _MAX_EDITABLE_OFFICE_CHARS,
    _MAX_LIBRARY_EXPORT_BYTES,
    Any,
    ApiError,
    AuthContext,
    DeepSpaceExportService,
    DeepSpaceWorkspaceFile,
    DeepSpaceWorkspaceFolder,
    IntegrityError,
    LibraryExportRequest,
    LibraryStorageService,
    Response,
    Session,
    Settings,
    StorageService,
    StorageServiceError,
    StreamingResponse,
    WorkspaceFileSchema,
    WorkspaceFolderCreate,
    WorkspaceFolderSchema,
    WorkspaceFolderUpdate,
    _content_disposition,
    _conversation,
    _file_metadata_with_extraction_status,
    _folder_schema,
    _library_file_payload,
    _library_folder_path,
    _owned_file,
    _owned_folder,
    _parse_optional_uuid,
    _serialize_file,
    _text_as_export_html,
    get_auth_context,
    get_db,
    get_settings,
    io,
    require_permissions,
    router,
    sa_func,
    safe_archive_entries,
    select,
    text_to_docx,
    text_to_pptx,
    text_to_xlsx,
    uuid,
    zipfile,
)  # noqa: F401


@router.get(
    "/{conversation_id}/files",
    response_model=list[WorkspaceFileSchema],
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def list_workspace_files(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[WorkspaceFileSchema]:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    files = (
        db.execute(
            select(DeepSpaceWorkspaceFile)
            .where(
                DeepSpaceWorkspaceFile.tenant_id == auth.tenant_id,
                DeepSpaceWorkspaceFile.user_id == auth.user_id,
                DeepSpaceWorkspaceFile.conversation_id == conversation_id,
                DeepSpaceWorkspaceFile.source != "temporary_asset",
            )
            .order_by(
                DeepSpaceWorkspaceFile.updated_at.desc(),
                DeepSpaceWorkspaceFile.created_at.desc(),
            )
        )
        .scalars()
        .all()
    )
    return [_serialize_file(file) for file in files]


@router.get(
    "/{conversation_id}/entries",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def list_workspace_entries(
    conversation_id: uuid.UUID,
    parent_folder_id: str | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Return one explorer page: folders first, then files in that folder."""
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    parent_id = _parse_optional_uuid(parent_folder_id, "parent_folder_id")
    if parent_id:
        _owned_folder(db=db, auth=auth, conversation_id=conversation_id, folder_id=parent_id)
    folders = (
        db.execute(
            select(DeepSpaceWorkspaceFolder)
            .where(
                DeepSpaceWorkspaceFolder.tenant_id == auth.tenant_id,
                DeepSpaceWorkspaceFolder.user_id == auth.user_id,
                DeepSpaceWorkspaceFolder.conversation_id == conversation_id,
                DeepSpaceWorkspaceFolder.parent_folder_id == parent_id,
            )
            .order_by(DeepSpaceWorkspaceFolder.name.asc())
        )
        .scalars()
        .all()
    )
    files = (
        db.execute(
            select(DeepSpaceWorkspaceFile)
            .where(
                DeepSpaceWorkspaceFile.tenant_id == auth.tenant_id,
                DeepSpaceWorkspaceFile.user_id == auth.user_id,
                DeepSpaceWorkspaceFile.conversation_id == conversation_id,
                DeepSpaceWorkspaceFile.parent_folder_id == parent_id,
                DeepSpaceWorkspaceFile.source != "temporary_asset",
            )
            .order_by(DeepSpaceWorkspaceFile.name.asc())
        )
        .scalars()
        .all()
    )
    return {
        "parent_folder_id": str(parent_id) if parent_id else None,
        "folders": [_folder_schema(folder).model_dump(mode="json") for folder in folders],
        "files": [_serialize_file(file).model_dump(mode="json") for file in files],
    }


@router.post(
    "/{conversation_id}/folders",
    response_model=WorkspaceFolderSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def create_workspace_folder(
    conversation_id: uuid.UUID,
    payload: WorkspaceFolderCreate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> WorkspaceFolderSchema:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    parent_id = _parse_optional_uuid(payload.parent_folder_id, "parent_folder_id")
    if parent_id:
        _owned_folder(db=db, auth=auth, conversation_id=conversation_id, folder_id=parent_id)
    folder = DeepSpaceWorkspaceFolder(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        parent_folder_id=parent_id,
        name=payload.name,
    )
    db.add(folder)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            code="IDEMPOTENCY_CONFLICT",
            message="A folder with that name already exists here.",
            status_code=409,
        ) from exc
    db.refresh(folder)
    return _folder_schema(folder)


@router.patch(
    "/{conversation_id}/folders/{folder_id}",
    response_model=WorkspaceFolderSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def update_workspace_folder(
    conversation_id: uuid.UUID,
    folder_id: uuid.UUID,
    payload: WorkspaceFolderUpdate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> WorkspaceFolderSchema:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    folder = _owned_folder(db=db, auth=auth, conversation_id=conversation_id, folder_id=folder_id)
    parent_id = _parse_optional_uuid(payload.parent_folder_id, "parent_folder_id")
    if parent_id:
        parent = _owned_folder(
            db=db, auth=auth, conversation_id=conversation_id, folder_id=parent_id
        )
        if parent.id == folder.id:
            raise ApiError(
                code="INVALID_REQUEST",
                message="A folder cannot contain itself.",
                status_code=422,
            )
        # Prevent moving a folder into one of its descendants.
        cursor = parent
        while cursor.parent_folder_id:
            if cursor.parent_folder_id == folder.id:
                raise ApiError(
                    code="INVALID_REQUEST",
                    message="A folder cannot move into its descendant.",
                    status_code=422,
                )
            cursor = _owned_folder(
                db=db,
                auth=auth,
                conversation_id=conversation_id,
                folder_id=cursor.parent_folder_id,
            )
    if payload.name is not None:
        folder.name = payload.name
    folder.parent_folder_id = parent_id
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            code="IDEMPOTENCY_CONFLICT",
            message="A folder with that name already exists here.",
            status_code=409,
        ) from exc
    db.refresh(folder)
    return _folder_schema(folder)


@router.delete(
    "/{conversation_id}/folders/{folder_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def delete_workspace_folder(
    conversation_id: uuid.UUID,
    folder_id: uuid.UUID,
    recursive: bool = Query(default=False),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    folder = _owned_folder(db=db, auth=auth, conversation_id=conversation_id, folder_id=folder_id)
    child_count = (
        db.scalar(
            select(sa_func.count())
            .select_from(DeepSpaceWorkspaceFolder)
            .where(DeepSpaceWorkspaceFolder.parent_folder_id == folder.id)
        )
        or 0
    )
    file_count = (
        db.scalar(
            select(sa_func.count())
            .select_from(DeepSpaceWorkspaceFile)
            .where(DeepSpaceWorkspaceFile.parent_folder_id == folder.id)
        )
        or 0
    )
    if (child_count or file_count) and not recursive:
        raise ApiError(
            code="VALIDATION_ERROR",
            message="Folder is not empty. Confirm recursive deletion.",
            status_code=409,
        )
    if recursive:
        # Collect the complete subtree before the database cascade so private
        # MinIO objects are removed together with their metadata rows.
        folder_rows = db.execute(
            select(DeepSpaceWorkspaceFolder.id, DeepSpaceWorkspaceFolder.parent_folder_id).where(
                DeepSpaceWorkspaceFolder.tenant_id == auth.tenant_id,
                DeepSpaceWorkspaceFolder.user_id == auth.user_id,
                DeepSpaceWorkspaceFolder.conversation_id == conversation_id,
            )
        ).all()
        children: dict[uuid.UUID, list[uuid.UUID]] = {}
        for child_id, parent_id in folder_rows:
            if parent_id is not None:
                children.setdefault(parent_id, []).append(child_id)
        subtree: set[uuid.UUID] = {folder.id}
        pending = [folder.id]
        while pending:
            current = pending.pop()
            for child_id in children.get(current, []):
                if child_id not in subtree:
                    subtree.add(child_id)
                    pending.append(child_id)
        files = (
            db.execute(
                select(DeepSpaceWorkspaceFile).where(
                    DeepSpaceWorkspaceFile.tenant_id == auth.tenant_id,
                    DeepSpaceWorkspaceFile.user_id == auth.user_id,
                    DeepSpaceWorkspaceFile.conversation_id == conversation_id,
                    DeepSpaceWorkspaceFile.parent_folder_id.in_(subtree),
                )
            )
            .scalars()
            .all()
        )
        storage = StorageService(settings)
        for item in files:
            if item.storage_bucket and item.storage_key:
                storage.delete_object(bucket=item.storage_bucket, object_key=item.storage_key)
    db.delete(folder)
    db.commit()
    StorageService(settings).prune_unreferenced_blobs(tenant_id=auth.tenant_id)


@router.post(
    "/{conversation_id}/files/export",
    response_model=None,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def export_workspace_files(
    conversation_id: uuid.UUID,
    payload: LibraryExportRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    """Package selected Library files into a private, authenticated ZIP download."""
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    requested_ids = list(dict.fromkeys(payload.file_ids))
    if len(requested_ids) != len(payload.file_ids):
        raise ApiError(
            code="INVALID_REQUEST",
            message="A file may only be selected once.",
            status_code=422,
        )
    files = (
        db.execute(
            select(DeepSpaceWorkspaceFile).where(
                DeepSpaceWorkspaceFile.id.in_(requested_ids),
                DeepSpaceWorkspaceFile.tenant_id == auth.tenant_id,
                DeepSpaceWorkspaceFile.user_id == auth.user_id,
                DeepSpaceWorkspaceFile.conversation_id == conversation_id,
                DeepSpaceWorkspaceFile.source != "temporary_asset",
            )
        )
        .scalars()
        .all()
    )
    if len(files) != len(requested_ids):
        raise ApiError(
            code="NOT_FOUND",
            message="One or more selected Library files were not found.",
            status_code=404,
        )
    total_size = sum(max(0, file.size_bytes) for file in files)
    if total_size > _MAX_LIBRARY_EXPORT_BYTES:
        raise ApiError(
            code="EXPORT_TOO_LARGE",
            message="The selected files exceed the safe export size limit.",
            status_code=413,
        )
    folder_rows = (
        db.execute(
            select(DeepSpaceWorkspaceFolder).where(
                DeepSpaceWorkspaceFolder.tenant_id == auth.tenant_id,
                DeepSpaceWorkspaceFolder.user_id == auth.user_id,
                DeepSpaceWorkspaceFolder.conversation_id == conversation_id,
            )
        )
        .scalars()
        .all()
    )
    folders = {folder.id: folder for folder in folder_rows}
    archive = io.BytesIO()
    used_names: set[str] = set()
    exported_bytes = 0
    with zipfile.ZipFile(archive, mode="w", compression=zipfile.ZIP_DEFLATED) as output:
        # Keep the user's selection order, rather than database ordering.
        files_by_id = {file.id: file for file in files}
        for file_id in requested_ids:
            file = files_by_id[file_id]
            entry_name = _library_folder_path(file, folders)
            if entry_name in used_names:
                stem, dot, suffix = entry_name.rpartition(".")
                base = stem if dot else entry_name
                extension = f".{suffix}" if dot else ""
                index = 2
                candidate = f"{base} ({index}){extension}"
                while candidate in used_names:
                    index += 1
                    candidate = f"{base} ({index}){extension}"
                entry_name = candidate
            used_names.add(entry_name)
            file_payload = _library_file_payload(file=file, settings=settings)
            exported_bytes += len(file_payload)
            if exported_bytes > _MAX_LIBRARY_EXPORT_BYTES:
                raise ApiError(
                    code="EXPORT_TOO_LARGE",
                    message="The selected files exceed the safe export size limit.",
                    status_code=413,
                )
            output.writestr(entry_name, file_payload)
    payload_bytes = archive.getvalue()
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
        "Content-Length": str(len(payload_bytes)),
        "Content-Disposition": "attachment; filename=deepspace-library-export.zip",
    }
    return StreamingResponse(iter([payload_bytes]), media_type="application/zip", headers=headers)


@router.get(
    "/{conversation_id}/files/{file_id}",
    response_model=WorkspaceFileSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def get_workspace_file(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> WorkspaceFileSchema:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    file = _owned_file(db=db, auth=auth, conversation_id=conversation_id, file_id=file_id)
    archive_entries: list[dict[str, Any]] | None = None
    if file.is_binary and file.storage_bucket and file.storage_key:
        try:
            storage = StorageService(settings)
            payload: bytes | None = None
            if file.extracted_text is None and file.content_type in _EXTRACTABLE_LIBRARY_TYPES:
                # Older uploads could be stored successfully when optional
                # extraction failed. Reprocess once on first open so the
                # preview and document tools recover without requiring a
                # re-upload.
                payload = storage.get_bytes(bucket=file.storage_bucket, object_key=file.storage_key)
                extraction = LibraryStorageService(settings).extract(
                    filename=file.name,
                    content_type=file.content_type,
                    payload=payload,
                    tenant_id=auth.tenant_id,
                )
                if extraction.get("text"):
                    file.extracted_text = str(extraction["text"])
                file.metadata_json = _file_metadata_with_extraction_status(
                    file.metadata_json,
                    extraction,
                    attempted=True,
                )
                db.commit()
            if file.content_type == "application/zip":
                if payload is None:
                    payload = storage.get_bytes(
                        bucket=file.storage_bucket, object_key=file.storage_key
                    )
                archive_entries = safe_archive_entries(payload)
        except StorageServiceError as exc:
            raise ApiError(code=exc.code, message=exc.message, status_code=503) from exc
    result = _serialize_file(file, include_content=True)
    if archive_entries is not None:
        result.archive_entries = archive_entries
    return result


@router.get(
    "/{conversation_id}/files/{file_id}/export",
    response_model=None,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def export_workspace_file(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    format: Literal["original", "txt", "md", "pdf", "docx", "pptx", "xlsx"] = Query("original"),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Export one authorized Library file to a compatible user-selected format."""
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    file = _owned_file(db=db, auth=auth, conversation_id=conversation_id, file_id=file_id)
    source = file.content if not file.is_binary else file.extracted_text
    original_payload: bytes | None = None
    if file.is_binary and file.storage_bucket and file.storage_key:
        original_payload = _library_file_payload(file=file, settings=settings)
    if format == "original":
        if original_payload is None:
            original_payload = (source or "").encode("utf-8")
        payload = original_payload
        media_type = file.content_type
        extension = file.name.rsplit(".", 1)[-1].lower() if "." in file.name else "txt"
    else:
        text = source or ""
        if len(text) > _MAX_EDITABLE_OFFICE_CHARS:
            raise ApiError(
                code="DOCUMENT_TEXT_LIMIT_EXCEEDED",
                message="The file is too large to convert safely.",
                status_code=413,
            )
        if format in {"txt", "md"}:
            payload = text.encode("utf-8")
            media_type = "text/plain" if format == "txt" else "text/markdown"
            extension = format
        else:
            service = DeepSpaceExportService()
            title = file.name.rsplit(".", 1)[0]
            html_content = _text_as_export_html(text, title)
            if format == "pdf":
                payload = service.generate_pdf(html_content, title).getvalue()
                media_type, extension = "application/pdf", "pdf"
            elif format == "docx":
                payload = text_to_docx(text)
                media_type, extension = (
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    "docx",
                )
            elif format == "xlsx":
                payload = text_to_xlsx(text)
                media_type, extension = (
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    "xlsx",
                )
            else:
                payload = text_to_pptx(text)
                media_type, extension = (
                    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                    "pptx",
                )
    stem = file.name.rsplit(".", 1)[0] if "." in file.name else file.name
    return Response(
        content=payload,
        media_type=media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": _content_disposition(
                disposition="attachment", filename=f"{stem}.{extension}"
            ),
        },
    )
