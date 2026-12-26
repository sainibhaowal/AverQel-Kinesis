from __future__ import annotations

from fastapi import Depends, Query

from .shared import (
    UTC,
    ApiError,
    AuthContext,
    AutomationScheduleCreate,
    AutomationScheduleUpdate,
    ClassificationRuleCreate,
    ClassificationRuleUpdate,
    ClassificationService,
    DocumentAutomationSchedule,
    DocumentAutomationScheduleRule,
    DocumentAutomationScheduleRun,
    DocumentClassificationApplication,
    DocumentClassificationRule,
    DocumentClassificationRun,
    DocumentSmartCollection,
    DocumentSmartCollectionEvaluation,
    DocumentsRepository,
    Session,
    SmartCollectionCreate,
    SmartCollectionUpdate,
    SmartCollectionValidationError,
    _classification_rule_response,
    _classification_run_response,
    _scope,
    _validate_classification_targets,
    datetime,
    evaluate_smart_collection_page,
    generate_uuid7_with_fallback,
    get_auth_context,
    get_db,
    new_evaluation,
    next_schedule_run,
    normalize_conditions,
    require_permissions,
    require_request_tenant_id,
    router,
    select,
    uuid,
    validate_schedule_settings,
)  # noqa: F401


def _smart_collection_evaluation_response(
    evaluation: DocumentSmartCollectionEvaluation | None,
) -> dict | None:
    if evaluation is None:
        return None
    return {
        "id": evaluation.id,
        "collection_id": evaluation.collection_id,
        "collection_name": evaluation.collection_name,
        "actor_user_id": evaluation.actor_user_id,
        "status": evaluation.status,
        "scanned_count": evaluation.scanned_count,
        "matched_count": evaluation.matched_count,
        "duration_ms": evaluation.duration_ms,
        "error_message": evaluation.error_message,
        "created_at": evaluation.created_at,
        "started_at": evaluation.started_at,
        "completed_at": evaluation.completed_at,
    }


def _smart_collection_response(collection: DocumentSmartCollection, db: Session) -> dict:
    latest = db.scalar(
        select(DocumentSmartCollectionEvaluation)
        .where(
            DocumentSmartCollectionEvaluation.tenant_id == collection.tenant_id,
            DocumentSmartCollectionEvaluation.collection_id == collection.id,
        )
        .order_by(
            DocumentSmartCollectionEvaluation.created_at.desc(),
            DocumentSmartCollectionEvaluation.id.desc(),
        )
        .limit(1)
    )
    return {
        "id": collection.id,
        "name": collection.name,
        "match_mode": collection.match_mode,
        "conditions": collection.conditions,
        "enabled": collection.enabled,
        "match_count": latest.matched_count if latest and latest.status == "completed" else None,
        "match_count_stale": latest is None,
        "created_at": collection.created_at,
        "updated_at": collection.updated_at,
        "last_evaluation": _smart_collection_evaluation_response(latest),
    }


def _get_smart_collection(
    collection_id: uuid.UUID, auth: AuthContext, db: Session
) -> DocumentSmartCollection:
    row = db.scalar(
        select(DocumentSmartCollection).where(
            DocumentSmartCollection.id == collection_id,
            DocumentSmartCollection.tenant_id == auth.tenant_id,
        )
    )
    if row is None:
        raise ApiError(
            code="SMART_COLLECTION_NOT_FOUND",
            message="Smart collection was not found.",
            status_code=404,
        )
    return row


def _smart_collection_documents_response(
    *,
    collection: DocumentSmartCollection,
    page_result,
    evaluation: DocumentSmartCollectionEvaluation | None,
) -> dict:
    return {
        "collection_id": collection.id,
        "name": collection.name,
        "enabled": collection.enabled,
        "page": page_result.page,
        "page_size": page_result.page_size,
        "total": page_result.total,
        "scanned_count": page_result.scanned_count,
        "duration_ms": page_result.duration_ms,
        "evaluated_at": page_result.evaluated_at,
        "evaluation": _smart_collection_evaluation_response(evaluation),
        "items": [
            {
                "document_id": document.id,
                "filename": document.filename,
                "status": document.status,
                "content_type": document.content_type,
                "quarantined": document.quarantined,
                "extraction_coverage_score": document.extraction_coverage_score,
            }
            for document in page_result.items
        ],
    }


@router.get(
    "/smart-collections",
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def list_smart_collections(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    rows = db.scalars(
        select(DocumentSmartCollection)
        .where(DocumentSmartCollection.tenant_id == auth.tenant_id)
        .order_by(DocumentSmartCollection.name)
    ).all()
    return {"items": [_smart_collection_response(row, db) for row in rows]}


@router.post(
    "/smart-collections",
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def create_smart_collection(
    payload: SmartCollectionCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    try:
        conditions = normalize_conditions(
            db,
            tenant_id=auth.tenant_id,
            conditions=[condition.model_dump() for condition in payload.conditions],
        )
    except SmartCollectionValidationError as exc:
        raise ApiError(code="SMART_COLLECTION_INVALID", message=str(exc), status_code=422) from exc
    if not payload.name.strip():
        raise ApiError(
            code="SMART_COLLECTION_NAME_REQUIRED",
            message="Collection name cannot be blank.",
            status_code=422,
        )
    row = DocumentSmartCollection(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        created_by_user_id=auth.user_id,
        name=payload.name.strip(),
        match_mode=payload.match_mode,
        conditions=conditions,
    )
    db.add(row)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="SMART_COLLECTION_EXISTS",
            message="A smart collection with this name already exists.",
            status_code=409,
        ) from exc
    db.refresh(row)
    return _smart_collection_response(row, db)


@router.patch(
    "/smart-collections/{collection_id}",
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def update_smart_collection(
    collection_id: uuid.UUID,
    payload: SmartCollectionUpdate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_smart_collection(collection_id, auth, db)
    if payload.name is not None:
        if not payload.name.strip():
            raise ApiError(
                code="SMART_COLLECTION_NAME_REQUIRED",
                message="Collection name cannot be blank.",
                status_code=422,
            )
        row.name = payload.name.strip()
    if payload.match_mode is not None:
        row.match_mode = payload.match_mode
    if payload.conditions is not None:
        try:
            row.conditions = normalize_conditions(
                db,
                tenant_id=auth.tenant_id,
                conditions=[condition.model_dump() for condition in payload.conditions],
            )
        except SmartCollectionValidationError as exc:
            raise ApiError(
                code="SMART_COLLECTION_INVALID", message=str(exc), status_code=422
            ) from exc
    if payload.enabled is not None:
        row.enabled = payload.enabled
    row.updated_at = datetime.now(UTC)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="SMART_COLLECTION_EXISTS",
            message="A smart collection with this name already exists.",
            status_code=409,
        ) from exc
    db.refresh(row)
    return _smart_collection_response(row, db)


@router.delete(
    "/smart-collections/{collection_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def delete_smart_collection(
    collection_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_smart_collection(collection_id, auth, db)
    db.delete(row)
    db.commit()


@router.get(
    "/smart-collections/{collection_id}/documents",
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def get_smart_collection_documents(
    collection_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_smart_collection(collection_id, auth, db)
    try:
        result = evaluate_smart_collection_page(
            db,
            collection=row,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            page=page,
            page_size=page_size,
        )
    except SmartCollectionValidationError as exc:
        raise ApiError(code="SMART_COLLECTION_INVALID", message=str(exc), status_code=422) from exc
    return _smart_collection_documents_response(collection=row, page_result=result, evaluation=None)


@router.post(
    "/smart-collections/{collection_id}/evaluate",
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def run_smart_collection_evaluation(
    collection_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_smart_collection(collection_id, auth, db)
    evaluation = new_evaluation(
        collection=row, tenant_id=auth.tenant_id, actor_user_id=auth.user_id
    )
    db.add(evaluation)
    db.commit()
    try:
        result = evaluate_smart_collection_page(
            db,
            collection=row,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            page=page,
            page_size=page_size,
            evaluation=evaluation,
        )
    except SmartCollectionValidationError as exc:
        raise ApiError(code="SMART_COLLECTION_INVALID", message=str(exc), status_code=422) from exc
    return _smart_collection_documents_response(
        collection=row, page_result=result, evaluation=evaluation
    )


@router.get(
    "/smart-collections/{collection_id}/evaluations",
    dependencies=[Depends(require_permissions("documents:organization:admin"))],
)
def list_smart_collection_evaluations(
    collection_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_smart_collection(collection_id, auth, db)
    evaluations = db.scalars(
        select(DocumentSmartCollectionEvaluation)
        .where(
            DocumentSmartCollectionEvaluation.tenant_id == auth.tenant_id,
            DocumentSmartCollectionEvaluation.collection_id == row.id,
        )
        .order_by(
            DocumentSmartCollectionEvaluation.created_at.desc(),
            DocumentSmartCollectionEvaluation.id.desc(),
        )
        .limit(limit)
    ).all()
    return {"items": [_smart_collection_evaluation_response(item) for item in evaluations]}


@router.get(
    "/classification-rules",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def list_classification_rules(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    rows = db.scalars(
        select(DocumentClassificationRule)
        .where(DocumentClassificationRule.tenant_id == auth.tenant_id)
        .order_by(DocumentClassificationRule.priority, DocumentClassificationRule.name)
    ).all()
    return {"items": [_classification_rule_response(row, db) for row in rows]}


@router.post(
    "/classification-rules",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def create_classification_rule(
    payload: ClassificationRuleCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    if not payload.name.strip() or not payload.filename_pattern.strip():
        raise ApiError(
            code="CLASSIFICATION_RULE_FIELDS_REQUIRED",
            message="Rule name and filename pattern cannot be blank.",
            status_code=422,
        )
    if payload.tag_id is None and payload.folder_id is None:
        raise ApiError(
            code="CLASSIFICATION_RULE_ACTION_REQUIRED",
            message="Choose a tag or folder action before creating a classification rule.",
            status_code=422,
        )
    _validate_classification_targets(
        tenant_id=auth.tenant_id, tag_id=payload.tag_id, folder_id=payload.folder_id, db=db
    )
    row = DocumentClassificationRule(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        created_by_user_id=auth.user_id,
        name=payload.name.strip(),
        filename_pattern=payload.filename_pattern,
        content_type=payload.content_type,
        tag_id=payload.tag_id,
        folder_id=payload.folder_id,
        priority=payload.priority,
        enabled=payload.enabled,
    )
    db.add(row)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="CLASSIFICATION_RULE_EXISTS",
            message="A rule with this name already exists.",
            status_code=409,
        ) from exc
    return _classification_rule_response(row, db)


def _get_classification_rule(
    rule_id: uuid.UUID, auth: AuthContext, db: Session
) -> DocumentClassificationRule:
    rule = db.scalar(
        select(DocumentClassificationRule).where(
            DocumentClassificationRule.id == rule_id,
            DocumentClassificationRule.tenant_id == auth.tenant_id,
        )
    )
    if rule is None:
        raise ApiError(
            code="CLASSIFICATION_RULE_NOT_FOUND",
            message="Classification rule was not found.",
            status_code=404,
        )
    return rule


@router.post(
    "/classification-rules/{rule_id}/preview",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def preview_classification_rule(
    rule_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=100),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    rule = _get_classification_rule(rule_id, auth, db)
    matched_count, rows = ClassificationService(db).preview_rule(rule=rule, limit=limit)
    return {
        "rule": _classification_rule_response(rule, db),
        "matched_count": matched_count,
        "items": [
            {
                "document_id": row.id,
                "filename": row.filename,
                "content_type": row.content_type,
                "status": row.status,
                "created_at": row.created_at,
            }
            for row in rows
        ],
    }


@router.post(
    "/classification-rules/{rule_id}/run",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def run_classification_rule(
    rule_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    rule = _get_classification_rule(rule_id, auth, db)
    if not rule.enabled:
        raise ApiError(
            code="CLASSIFICATION_RULE_DISABLED",
            message="Enable the rule before running it.",
            status_code=409,
        )
    run = DocumentClassificationRun(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        rule_id=rule.id,
        actor_user_id=auth.user_id,
        source="manual",
        status="queued",
    )
    db.add(run)
    db.commit()
    try:
        from app.documents.workers.tasks_classification import run_classification_rule_task

        run_classification_rule_task.delay(str(run.id), str(auth.tenant_id))
    except Exception as exc:
        run.status = "failed"
        run.error_message = f"Unable to queue classification run: {exc}"[:2000]
        run.completed_at = datetime.now(UTC)
        db.commit()
        raise ApiError(
            code="CLASSIFICATION_RUN_QUEUE_FAILED",
            message="The classification run could not be queued.",
            status_code=503,
        ) from exc
    return _classification_run_response(run)


@router.get(
    "/classification-rules/runs/{run_id}",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def get_classification_run(
    run_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    run = db.scalar(
        select(DocumentClassificationRun).where(
            DocumentClassificationRun.id == run_id,
            DocumentClassificationRun.tenant_id == auth.tenant_id,
        )
    )
    if run is None:
        raise ApiError(
            code="CLASSIFICATION_RUN_NOT_FOUND",
            message="Classification run was not found.",
            status_code=404,
        )
    return _classification_run_response(run)


@router.get(
    "/classification-rules/{rule_id}/runs",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def list_classification_runs(
    rule_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    _get_classification_rule(rule_id, auth, db)
    rows = db.scalars(
        select(DocumentClassificationRun)
        .where(
            DocumentClassificationRun.rule_id == rule_id,
            DocumentClassificationRun.tenant_id == auth.tenant_id,
        )
        .order_by(DocumentClassificationRun.created_at.desc(), DocumentClassificationRun.id.desc())
        .limit(limit)
    ).all()
    return {"items": [_classification_run_response(row) for row in rows]}


@router.get(
    "/classification-rules/documents/{document_id}/history",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def classification_history_for_document(
    document_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    document = DocumentsRepository(db).get_accessible_by_id(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        document_id=document_id,
        include_quarantined=True,
    )
    if document is None:
        raise ApiError(
            code="DOCUMENT_NOT_FOUND", message="Document was not found.", status_code=404
        )
    rows = db.execute(
        select(DocumentClassificationApplication, DocumentClassificationRule.name)
        .outerjoin(
            DocumentClassificationRule,
            DocumentClassificationRule.id == DocumentClassificationApplication.rule_id,
        )
        .where(
            DocumentClassificationApplication.tenant_id == auth.tenant_id,
            DocumentClassificationApplication.document_id == document_id,
        )
        .order_by(DocumentClassificationApplication.created_at.desc())
        .limit(100)
    ).all()
    return {
        "document_id": document_id,
        "items": [
            {
                "id": application.id,
                "rule_id": application.rule_id,
                "rule_name": rule_name or application.rule_name,
                "run_id": application.run_id,
                "source": application.source,
                "status": application.status,
                "actions": application.actions,
                "error_message": application.error_message,
                "created_at": application.created_at,
            }
            for application, rule_name in rows
        ],
    }


@router.patch(
    "/classification-rules/{rule_id}",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def update_classification_rule(
    rule_id: uuid.UUID,
    payload: ClassificationRuleUpdate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = db.scalar(
        select(DocumentClassificationRule).where(
            DocumentClassificationRule.id == rule_id,
            DocumentClassificationRule.tenant_id == auth.tenant_id,
        )
    )
    if row is None:
        raise ApiError(
            code="CLASSIFICATION_RULE_NOT_FOUND",
            message="Classification rule was not found.",
            status_code=404,
        )
    if payload.name is not None:
        if not payload.name.strip():
            raise ApiError(
                code="CLASSIFICATION_RULE_FIELDS_REQUIRED",
                message="Rule name cannot be blank.",
                status_code=422,
            )
        row.name = payload.name.strip()
    if payload.filename_pattern is not None:
        if not payload.filename_pattern.strip():
            raise ApiError(
                code="CLASSIFICATION_RULE_FIELDS_REQUIRED",
                message="Filename pattern cannot be blank.",
                status_code=422,
            )
        row.filename_pattern = payload.filename_pattern.strip()
    if payload.content_type is not None:
        row.content_type = payload.content_type.strip() or None
    next_tag_id = payload.tag_id if "tag_id" in payload.model_fields_set else row.tag_id
    next_folder_id = payload.folder_id if "folder_id" in payload.model_fields_set else row.folder_id
    _validate_classification_targets(
        tenant_id=auth.tenant_id, tag_id=next_tag_id, folder_id=next_folder_id, db=db
    )
    if next_tag_id is None and next_folder_id is None:
        raise ApiError(
            code="CLASSIFICATION_RULE_ACTION_REQUIRED",
            message="Choose a tag or folder action before saving a classification rule.",
            status_code=422,
        )
    if "tag_id" in payload.model_fields_set:
        row.tag_id = payload.tag_id
    if "folder_id" in payload.model_fields_set:
        row.folder_id = payload.folder_id
    if payload.priority is not None:
        row.priority = payload.priority
    if payload.enabled is not None:
        row.enabled = payload.enabled
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="CLASSIFICATION_RULE_EXISTS",
            message="A rule with this name already exists.",
            status_code=409,
        ) from exc
    return _classification_rule_response(row, db)


@router.delete(
    "/classification-rules/{rule_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def delete_classification_rule(
    rule_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = db.scalar(
        select(DocumentClassificationRule).where(
            DocumentClassificationRule.id == rule_id,
            DocumentClassificationRule.tenant_id == auth.tenant_id,
        )
    )
    if row is None:
        raise ApiError(
            code="CLASSIFICATION_RULE_NOT_FOUND",
            message="Classification rule was not found.",
            status_code=404,
        )
    db.delete(row)
    db.commit()


def _automation_schedule_run_response(run: DocumentAutomationScheduleRun | None) -> dict | None:
    if run is None:
        return None
    return {
        "id": run.id,
        "schedule_id": run.schedule_id,
        "schedule_name": run.schedule_name,
        "actor_user_id": run.actor_user_id,
        "source": run.source,
        "status": run.status,
        "scanned_count": run.scanned_count,
        "matched_count": run.matched_count,
        "applied_count": run.applied_count,
        "failed_count": run.failed_count,
        "error_message": run.error_message,
        "created_at": run.created_at,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
    }


def _get_automation_schedule(
    schedule_id: uuid.UUID, auth: AuthContext, db: Session
) -> DocumentAutomationSchedule:
    row = db.scalar(
        select(DocumentAutomationSchedule).where(
            DocumentAutomationSchedule.id == schedule_id,
            DocumentAutomationSchedule.tenant_id == auth.tenant_id,
        )
    )
    if row is None:
        raise ApiError(
            code="AUTOMATION_SCHEDULE_NOT_FOUND",
            message="Automation schedule was not found.",
            status_code=404,
        )
    return row


def _validate_schedule_rules(
    *, tenant_id: uuid.UUID, rule_ids: list[uuid.UUID] | None, db: Session
) -> list[uuid.UUID]:
    unique_ids = list(dict.fromkeys(rule_ids or []))
    if not unique_ids:
        return []
    found = db.scalars(
        select(DocumentClassificationRule.id).where(
            DocumentClassificationRule.tenant_id == tenant_id,
            DocumentClassificationRule.id.in_(unique_ids),
        )
    ).all()
    if len(found) != len(unique_ids):
        raise ApiError(
            code="AUTOMATION_SCHEDULE_RULE_NOT_FOUND",
            message="Every selected rule must belong to this organization.",
            status_code=404,
        )
    return unique_ids


def _replace_schedule_rules(
    *, schedule: DocumentAutomationSchedule, rule_ids: list[uuid.UUID], db: Session
) -> None:
    db.query(DocumentAutomationScheduleRule).filter(
        DocumentAutomationScheduleRule.schedule_id == schedule.id,
        DocumentAutomationScheduleRule.tenant_id == schedule.tenant_id,
    ).delete(synchronize_session=False)
    for rule_id in rule_ids:
        db.add(
            DocumentAutomationScheduleRule(
                id=generate_uuid7_with_fallback(),
                tenant_id=schedule.tenant_id,
                schedule_id=schedule.id,
                rule_id=rule_id,
            )
        )


def _automation_schedule_response(schedule: DocumentAutomationSchedule, db: Session) -> dict:
    rule_rows = db.execute(
        select(DocumentAutomationScheduleRule.rule_id, DocumentClassificationRule.name)
        .outerjoin(
            DocumentClassificationRule,
            (DocumentClassificationRule.id == DocumentAutomationScheduleRule.rule_id)
            & (DocumentClassificationRule.tenant_id == schedule.tenant_id),
        )
        .where(
            DocumentAutomationScheduleRule.schedule_id == schedule.id,
            DocumentAutomationScheduleRule.tenant_id == schedule.tenant_id,
        )
        .order_by(DocumentClassificationRule.priority, DocumentClassificationRule.name)
    ).all()
    latest_run = db.scalar(
        select(DocumentAutomationScheduleRun)
        .where(
            DocumentAutomationScheduleRun.tenant_id == schedule.tenant_id,
            DocumentAutomationScheduleRun.schedule_id == schedule.id,
        )
        .order_by(
            DocumentAutomationScheduleRun.created_at.desc(), DocumentAutomationScheduleRun.id.desc()
        )
        .limit(1)
    )
    return {
        "id": schedule.id,
        "name": schedule.name,
        "interval_seconds": schedule.interval_seconds,
        "cadence": schedule.cadence,
        "timezone": schedule.timezone,
        "run_time": schedule.run_time,
        "weekday": schedule.weekday,
        "enabled": schedule.enabled,
        "rule_ids": [rule_id for rule_id, _ in rule_rows],
        "rule_names": [name for _, name in rule_rows if name],
        "runs_all_enabled_rules": not rule_rows,
        "last_run_at": schedule.last_run_at,
        "next_run_at": schedule.next_run_at,
        "last_run": _automation_schedule_run_response(latest_run),
    }


@router.get(
    "/automation-schedules",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def list_automation_schedules(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    rows = db.scalars(
        select(DocumentAutomationSchedule)
        .where(DocumentAutomationSchedule.tenant_id == auth.tenant_id)
        .order_by(DocumentAutomationSchedule.name)
    ).all()
    return {"items": [_automation_schedule_response(row, db) for row in rows]}


@router.post(
    "/automation-schedules",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def create_automation_schedule(
    payload: AutomationScheduleCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    if not payload.name.strip():
        raise ApiError(
            code="AUTOMATION_SCHEDULE_NAME_REQUIRED",
            message="Schedule name cannot be blank.",
            status_code=422,
        )
    try:
        validate_schedule_settings(
            cadence=payload.cadence,
            timezone_name=payload.timezone,
            run_time=payload.run_time,
            weekday=payload.weekday,
        )
    except ValueError as exc:
        raise ApiError(
            code="AUTOMATION_SCHEDULE_INVALID", message=str(exc), status_code=422
        ) from exc
    rule_ids = _validate_schedule_rules(tenant_id=auth.tenant_id, rule_ids=payload.rule_ids, db=db)
    row = DocumentAutomationSchedule(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        created_by_user_id=auth.user_id,
        name=payload.name.strip(),
        interval_seconds=payload.interval_seconds,
        cadence=payload.cadence,
        timezone=payload.timezone,
        run_time=payload.run_time,
        weekday=payload.weekday,
        enabled=payload.enabled,
    )
    row.next_run_at = next_schedule_run(row) if row.enabled else None
    db.add(row)
    _replace_schedule_rules(schedule=row, rule_ids=rule_ids, db=db)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="AUTOMATION_SCHEDULE_EXISTS",
            message="A schedule with this name already exists.",
            status_code=409,
        ) from exc
    return _automation_schedule_response(row, db)


@router.post(
    "/automation-schedules/{schedule_id}/run",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def run_automation_schedule(
    schedule_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    schedule = _get_automation_schedule(schedule_id, auth, db)
    run = DocumentAutomationScheduleRun(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        schedule_id=schedule.id,
        schedule_name=schedule.name,
        actor_user_id=auth.user_id,
        source="manual",
        status="queued",
    )
    db.add(run)
    db.commit()
    try:
        from app.documents.workers.tasks_classification import run_automation_schedule_task

        run_automation_schedule_task.delay(str(run.id), str(auth.tenant_id))
    except Exception as exc:
        run.status = "failed"
        run.error_message = f"Unable to queue schedule run: {exc}"[:2000]
        run.completed_at = datetime.now(UTC)
        db.commit()
        raise ApiError(
            code="AUTOMATION_SCHEDULE_QUEUE_FAILED",
            message="The schedule run could not be queued.",
            status_code=503,
        ) from exc
    return _automation_schedule_run_response(run)


@router.get(
    "/automation-schedules/runs/{run_id}",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def get_automation_schedule_run(
    run_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    run = db.scalar(
        select(DocumentAutomationScheduleRun).where(
            DocumentAutomationScheduleRun.id == run_id,
            DocumentAutomationScheduleRun.tenant_id == auth.tenant_id,
        )
    )
    if run is None:
        raise ApiError(
            code="AUTOMATION_SCHEDULE_RUN_NOT_FOUND",
            message="Schedule run was not found.",
            status_code=404,
        )
    return _automation_schedule_run_response(run)


@router.get(
    "/automation-schedules/{schedule_id}/runs",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def list_automation_schedule_runs(
    schedule_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    _get_automation_schedule(schedule_id, auth, db)
    rows = db.scalars(
        select(DocumentAutomationScheduleRun)
        .where(
            DocumentAutomationScheduleRun.schedule_id == schedule_id,
            DocumentAutomationScheduleRun.tenant_id == auth.tenant_id,
        )
        .order_by(
            DocumentAutomationScheduleRun.created_at.desc(), DocumentAutomationScheduleRun.id.desc()
        )
        .limit(limit)
    ).all()
    return {"items": [_automation_schedule_run_response(row) for row in rows]}


@router.patch(
    "/automation-schedules/{schedule_id}",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def update_automation_schedule(
    schedule_id: uuid.UUID,
    payload: AutomationScheduleUpdate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_automation_schedule(schedule_id, auth, db)
    if payload.name is not None:
        if not payload.name.strip():
            raise ApiError(
                code="AUTOMATION_SCHEDULE_NAME_REQUIRED",
                message="Schedule name cannot be blank.",
                status_code=422,
            )
        row.name = payload.name.strip()
    if payload.interval_seconds is not None:
        row.interval_seconds = payload.interval_seconds
    if payload.cadence is not None:
        row.cadence = payload.cadence
    if payload.timezone is not None:
        row.timezone = payload.timezone
    if "run_time" in payload.model_fields_set:
        row.run_time = payload.run_time
    if "weekday" in payload.model_fields_set:
        row.weekday = payload.weekday
    if payload.enabled is not None:
        row.enabled = payload.enabled
    try:
        validate_schedule_settings(
            cadence=row.cadence,
            timezone_name=row.timezone,
            run_time=row.run_time,
            weekday=row.weekday,
        )
    except ValueError as exc:
        raise ApiError(
            code="AUTOMATION_SCHEDULE_INVALID", message=str(exc), status_code=422
        ) from exc
    if payload.rule_ids is not None:
        _replace_schedule_rules(
            schedule=row,
            rule_ids=_validate_schedule_rules(
                tenant_id=auth.tenant_id, rule_ids=payload.rule_ids, db=db
            ),
            db=db,
        )
    if any(
        field in payload.model_fields_set
        for field in ("interval_seconds", "cadence", "timezone", "run_time", "weekday", "enabled")
    ):
        row.next_run_at = next_schedule_run(row) if row.enabled else None
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="AUTOMATION_SCHEDULE_EXISTS",
            message="A schedule with this name already exists.",
            status_code=409,
        ) from exc
    return _automation_schedule_response(row, db)


@router.delete(
    "/automation-schedules/{schedule_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def delete_automation_schedule(
    schedule_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    row = _get_automation_schedule(schedule_id, auth, db)
    db.delete(row)
    db.commit()
