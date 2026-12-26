from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.auth.tenancy import require_request_tenant_id
from app.core.errors import ApiError
from app.core.ids import generate_uuid7_with_fallback
from app.documents.models.organization import (
    DocumentAutomationSchedule,
    DocumentAutomationScheduleRule,
    DocumentAutomationScheduleRun,
    DocumentClassificationApplication,
    DocumentClassificationRule,
    DocumentClassificationRun,
    DocumentFolder,
    DocumentFolderAssignment,
    DocumentSavedView,
    DocumentSmartCollection,
    DocumentSmartCollectionEvaluation,
    DocumentTag,
    DocumentTagAssignment,
)
from app.documents.repositories.documents import DocumentsRepository
from app.documents.services.classification_service import ClassificationService
from app.documents.services.schedule_service import next_schedule_run, validate_schedule_settings
from app.documents.services.smart_collection_service import (
    SmartCollectionValidationError,
    new_evaluation,
    normalize_conditions,
)
from app.documents.services.smart_collection_service import (
    evaluate_smart_collection as evaluate_smart_collection_page,
)
from app.platform.database.session import get_db, set_db_tenant_context

router = APIRouter(prefix="/documents/organization", tags=["documents-organization"])


class TagCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    color: str = Field(default="emerald", max_length=32)
    model_config = ConfigDict(extra="forbid")


class FolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    parent_id: uuid.UUID | None = None
    model_config = ConfigDict(extra="forbid")


class RenamePayload(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    model_config = ConfigDict(extra="forbid")


class TagUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    color: str = Field(default="emerald", max_length=32)
    model_config = ConfigDict(extra="forbid")


class SavedViewFilters(BaseModel):
    """The durable, API-safe subset of the Documents Hub filter contract."""

    q: str | None = Field(default=None, max_length=256)
    status: str | None = Field(default=None, max_length=32)
    content_type: str | None = Field(default=None, max_length=128)
    ocr_used: bool | None = None
    quarantined: bool | None = None
    tag_id: uuid.UUID | None = None
    created_from: date | None = None
    created_to: date | None = None
    model_config = ConfigDict(extra="forbid")


class SavedViewCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    filters: SavedViewFilters = Field(default_factory=SavedViewFilters)
    description: str = Field(default="", max_length=2000)
    model_config = ConfigDict(extra="forbid")


class SavedViewUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    filters: SavedViewFilters | None = None
    description: str | None = Field(default=None, max_length=2000)
    model_config = ConfigDict(extra="forbid")


def _saved_view_filters(filters: object) -> SavedViewFilters:
    """Validate persisted JSON too, while keeping old empty records readable."""
    if not isinstance(filters, dict):
        return SavedViewFilters()
    try:
        return SavedViewFilters.model_validate(filters)
    except ValueError as exc:
        raise ApiError(
            code="DOCUMENT_SAVED_VIEW_FILTERS_INVALID",
            message="This saved view contains invalid filters and must be edited before it can run.",
            status_code=422,
        ) from exc


def _saved_view_filter_json(filters: SavedViewFilters) -> dict:
    return filters.model_dump(mode="json", exclude_none=True)


def _validate_classification_targets(
    *,
    tenant_id: uuid.UUID,
    tag_id: uuid.UUID | None,
    folder_id: uuid.UUID | None,
    db: Session,
) -> None:
    if (
        tag_id
        and db.scalar(
            select(DocumentTag.id).where(
                DocumentTag.id == tag_id, DocumentTag.tenant_id == tenant_id
            )
        )
        is None
    ):
        raise ApiError(
            code="DOCUMENT_TAG_NOT_FOUND",
            message="Tag was not found in this organization.",
            status_code=404,
        )
    if (
        folder_id
        and db.scalar(
            select(DocumentFolder.id).where(
                DocumentFolder.id == folder_id, DocumentFolder.tenant_id == tenant_id
            )
        )
        is None
    ):
        raise ApiError(
            code="DOCUMENT_FOLDER_NOT_FOUND",
            message="Folder was not found in this organization.",
            status_code=404,
        )


def _classification_run_response(run: DocumentClassificationRun) -> dict:
    return {
        "id": run.id,
        "rule_id": run.rule_id,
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


def _classification_rule_response(rule: DocumentClassificationRule, db: Session) -> dict:
    last_run = db.scalar(
        select(DocumentClassificationRun)
        .where(
            DocumentClassificationRun.tenant_id == rule.tenant_id,
            DocumentClassificationRun.rule_id == rule.id,
        )
        .order_by(DocumentClassificationRun.created_at.desc(), DocumentClassificationRun.id.desc())
        .limit(1)
    )
    tag_name = (
        db.scalar(select(DocumentTag.name).where(DocumentTag.id == rule.tag_id))
        if rule.tag_id
        else None
    )
    folder_name = (
        db.scalar(select(DocumentFolder.name).where(DocumentFolder.id == rule.folder_id))
        if rule.folder_id
        else None
    )
    return {
        "id": rule.id,
        "name": rule.name,
        "filename_pattern": rule.filename_pattern,
        "content_type": rule.content_type,
        "tag_id": rule.tag_id,
        "tag_name": tag_name,
        "folder_id": rule.folder_id,
        "folder_name": folder_name,
        "priority": rule.priority,
        "enabled": rule.enabled,
        "last_run": _classification_run_response(last_run) if last_run else None,
    }


class SmartCollectionCondition(BaseModel):
    field: str = Field(
        pattern="^(status|quarantined|ocr_confidence|content_type|filename|tag|folder)$"
    )
    operator: str = Field(
        pattern="^(equals|not_equals|contains|starts_with|greater_than|less_than)$"
    )
    value: str | float | bool
    model_config = ConfigDict(extra="forbid")


class SmartCollectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    match_mode: str = Field(default="all", pattern="^(all|any)$")
    conditions: list[SmartCollectionCondition] = Field(min_length=1, max_length=12)
    model_config = ConfigDict(extra="forbid")


class SmartCollectionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    match_mode: str | None = Field(default=None, pattern="^(all|any)$")
    conditions: list[SmartCollectionCondition] | None = Field(
        default=None, min_length=1, max_length=12
    )
    enabled: bool | None = None
    model_config = ConfigDict(extra="forbid")


class ClassificationRuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    filename_pattern: str = Field(default="*", min_length=1, max_length=256)
    content_type: str | None = Field(default=None, max_length=128)
    tag_id: uuid.UUID | None = None
    folder_id: uuid.UUID | None = None
    priority: int = Field(default=100, ge=0, le=10000)
    enabled: bool = True
    model_config = ConfigDict(extra="forbid")


class ClassificationRuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    filename_pattern: str | None = Field(default=None, min_length=1, max_length=256)
    content_type: str | None = Field(default=None, max_length=128)
    tag_id: uuid.UUID | None = None
    folder_id: uuid.UUID | None = None
    priority: int | None = Field(default=None, ge=0, le=10000)
    enabled: bool | None = None
    model_config = ConfigDict(extra="forbid")


class AutomationScheduleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    interval_seconds: int = Field(default=3600, ge=60, le=31_536_000)
    cadence: str = Field(default="interval", pattern="^(interval|hourly|daily|weekly)$")
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    run_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    weekday: int | None = Field(default=None, ge=0, le=6)
    rule_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    enabled: bool = True
    model_config = ConfigDict(extra="forbid")


class AutomationScheduleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    interval_seconds: int | None = Field(default=None, ge=60, le=31_536_000)
    cadence: str | None = Field(default=None, pattern="^(interval|hourly|daily|weekly)$")
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    run_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    weekday: int | None = Field(default=None, ge=0, le=6)
    rule_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    enabled: bool | None = None
    model_config = ConfigDict(extra="forbid")


def _scope(request_tenant_id: uuid.UUID, auth: AuthContext, db: Session) -> None:
    if request_tenant_id != auth.tenant_id:
        raise ApiError(
            code="TENANT_SCOPE_MISMATCH", message="Tenant scope mismatch.", status_code=403
        )
    set_db_tenant_context(db, auth.tenant_id)


__all__ = [
    "APIRouter",
    "ApiError",
    "AuthContext",
    "AutomationScheduleCreate",
    "AutomationScheduleUpdate",
    "BaseModel",
    "ClassificationRuleCreate",
    "ClassificationRuleUpdate",
    "ClassificationService",
    "ConfigDict",
    "Depends",
    "DocumentAutomationSchedule",
    "DocumentAutomationScheduleRule",
    "DocumentAutomationScheduleRun",
    "DocumentClassificationApplication",
    "DocumentClassificationRule",
    "DocumentClassificationRun",
    "DocumentFolder",
    "DocumentFolderAssignment",
    "DocumentSavedView",
    "DocumentSmartCollection",
    "DocumentSmartCollectionEvaluation",
    "DocumentTag",
    "DocumentTagAssignment",
    "DocumentsRepository",
    "Field",
    "FolderCreate",
    "Query",
    "RenamePayload",
    "SavedViewCreate",
    "SavedViewFilters",
    "SavedViewUpdate",
    "Session",
    "SmartCollectionCondition",
    "SmartCollectionCreate",
    "SmartCollectionUpdate",
    "SmartCollectionValidationError",
    "TagCreate",
    "TagUpdate",
    "UTC",
    "_classification_rule_response",
    "_classification_run_response",
    "_saved_view_filter_json",
    "_saved_view_filters",
    "_scope",
    "_validate_classification_targets",
    "date",
    "datetime",
    "evaluate_smart_collection_page",
    "func",
    "generate_uuid7_with_fallback",
    "get_auth_context",
    "get_db",
    "new_evaluation",
    "next_schedule_run",
    "normalize_conditions",
    "require_permissions",
    "require_request_tenant_id",
    "router",
    "select",
    "set_db_tenant_context",
    "time",
    "uuid",
    "validate_schedule_settings",
]
