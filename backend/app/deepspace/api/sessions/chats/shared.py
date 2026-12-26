"""DeepSpace productivity chat, note, history, and memory endpoints."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from collections.abc import AsyncIterator, Iterable
from pathlib import Path
from time import monotonic
from typing import Annotated, Any

import redis.asyncio as aioredis
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    API_KEY_PREFIX,
    AuthContext,
    build_auth_context_from_api_key,
    build_auth_context_from_jwt,
    decode_access_token,
    get_auth_context,
)
from app.auth.rbac import require_permissions, resolve_permissions
from app.auth.roles import is_admin_role
from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.deepspace.api.sessions.events import stream_conversation_events
from app.deepspace.models.automation.workflow_job import DeepSpaceWorkflowJob
from app.deepspace.repositories.chat import DeepSpaceChatRepository
from app.deepspace.repositories.request_metrics import DeepSpaceRequestMetricsRepository
from app.deepspace.schemas.chats import (
    ApprovalDecisionRequest,
    BulkDeleteRequest,
    ChatHistoryResponse,
    ConversationAppendContentRequest,
    ConversationCreateRequest,
    ConversationForkRequest,
    ConversationListResponse,
    ConversationRetentionProtectionRequest,
    ConversationRetentionSchema,
    ConversationSchema,
    ConversationUpdate,
    MemoryFactSchema,
    MemoryPreferencesSchema,
    MemoryPreferencesUpdateRequest,
    MemoryRetentionReportSchema,
    MemoryUpdateRequest,
    MemoryWriteRequest,
    MessageEditRequest,
    MessageSchema,
    MessageVersionSchema,
    PlanModeRequest,
    PlanReviewRequest,
    QueuedTurnSchema,
    QueueStateSchema,
    QueueTurnEditRequest,
    QueueTurnRequest,
    RegenerateRequest,
    RetryFailedTurnRequest,
    SandboxModeRequest,
    VisualBlockUpdateRequest,
)
from app.deepspace.services.chat_service import DeepSpaceChatService, sse
from app.deepspace.services.context.conversation.conversation_fork import (
    get_conversation_fork_service,
)
from app.deepspace.services.context.execution.run_events import (
    cancellation_key,
    channel_name,
    decode_live_event,
    event_name_from_frame,
    frames_after,
    is_terminal_event,
    latest_sequence,
    load_events,
    timeline_events,
)
from app.deepspace.services.context.execution.turn_queue import (
    DeepSpaceTurnQueueStore,
    QueueTurnEditConflictError,
    QueueTurnNotEditableError,
)
from app.deepspace.services.context.guards.reasoning_privacy import (
    REASONING_REDACTION_VERSION,
    redact_reasoning_text,
)
from app.deepspace.services.context.window.context_cache import DeepSpaceContextCache
from app.deepspace.services.context.window.deployment_persona import deployment_persona_state
from app.deepspace.services.goals.plan_mode import PlanModeService
from app.deepspace.services.goals.plan_store import PlanStoreError
from app.deepspace.services.plugins.presets import (
    PresetStateService,
    resolve_preset,
    strictest_sandbox_mode,
)
from app.deepspace.services.remote.terminals import terminal_manager
from app.deepspace.services.runtime.runtime_store import DeepSpaceRuntimeStore
from app.deepspace.services.sandbox.sandbox_mode import (
    SANDBOX_MODES,
    SandboxModeError,
    SandboxModeService,
)
from app.deepspace.services.sessions.session_projections import (
    delegation_tree,
    fold_todos,
    tool_timeline,
    turn_boundary,
)
from app.deepspace.services.sessions.session_surfaces import (
    changed_file_projection,
    declared_deliverable_projection,
    durable_workflow_run_detail,
    durable_workflow_run_projection,
    goal_projection,
    job_projection,
    subagent_catalog_projection,
    trajectory_projection,
    workflow_run_projection,
)
from app.deepspace.services.skills.skill_registry import (
    SkillInvocationError,
    expand_user_skill_invocation,
)
from app.deepspace.services.subagents.orchestration.agent_team import (
    AgentTeamError,
    AgentTeamService,
)
from app.deepspace.services.tools.coordination.team import TEAM_TOOLS
from app.deepspace.services.tools.discovery.skill import workspace_skills
from app.deepspace.services.workflows.orchestration.workflow_jobs import WorkflowJobStore
from app.deepspace.workers.tasks import dispatch_deepspace_turn_queue, run_deepspace_task
from app.platform.database.session import get_db, managed_db_session, set_db_tenant_context
from app.providers.services.capabilities.reasoning_capabilities import (
    normalize_reasoning_effort_value,
)
from app.query.services.synthesis.visual_blocks import validate_visual_block_payload
from app.realtime.event_bus import publish_event
from app.system.models.storage_lifecycle import StorageArchiveManifest, StorageLifecycleItem
from app.system.services.cache_service import get_redis_client
from app.system.services.rate_limit_service import RateLimitService
from app.system.services.storage_lifecycle import StorageLifecycleService
from app.system.services.storage_quota import StorageQuotaExceededError
from app.system.services.storage_service import StorageService

CONVERSATION_KIND = "deepspace"
LEGACY_USER_DEFAULT_CONVERSATION_ID = uuid.UUID(int=0)


logger = logging.getLogger(__name__)


def _visible_conversation_schemas(items: Iterable[Any]) -> list[ConversationSchema]:
    """Hide the reserved legacy preset row from the user's chat list."""
    visible: list[ConversationSchema] = []
    for item in items:
        conversation = ConversationSchema.model_validate(item)
        if conversation.id != LEGACY_USER_DEFAULT_CONVERSATION_ID:
            visible.append(conversation)
    return visible


SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


async def _record_cancellation_marker(
    *,
    settings: Settings,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    client_request_id: str,
) -> None:
    """Best-effort fast cancellation signal for a live provider stream.

    The durable run and queue records are authoritative. Redis makes an
    in-flight provider read react faster, but an unavailable cache must never
    make a successfully persisted Stop request look like an HTTP failure.
    """
    from app.deepspace.services.chat_service.provider import mark_local_cancellation

    key = cancellation_key(tenant_id, user_id, client_request_id)
    mark_local_cancellation(key)
    redis_url = getattr(settings, "redis_url", None)
    if not redis_url:
        return
    client = None
    try:
        client = aioredis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
        )
        await client.set(
            key,
            "1",
            ex=60 * 60 * 24,
        )
    except Exception:  # noqa: BLE001 - durable cancellation remains authoritative
        logger.warning(
            "DeepSpace cancellation marker could not be written; worker will poll durable state",
            exc_info=True,
        )
    finally:
        if client is not None:
            try:
                await client.aclose()
            except Exception:  # noqa: BLE001 - best-effort connection cleanup
                logger.debug("Unable to close DeepSpace cancellation Redis client", exc_info=True)


def _attachment_file_ids(value: Any) -> list[str]:
    """Normalize a small list of opaque Library references before queueing."""
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value[:10]:
        try:
            parsed = str(uuid.UUID(str(item)))
        except (TypeError, ValueError, AttributeError):
            raise ApiError(
                code="INVALID_ATTACHMENT",
                message="An attachment reference is invalid.",
                status_code=422,
            ) from None
        if parsed not in result:
            result.append(parsed)
    return result


def _regeneration_source_snapshot(
    db: Session,
    *,
    auth: AuthContext,
    conversation_id: uuid.UUID,
    assistant_message_id: uuid.UUID,
) -> tuple[str, list[str]]:
    """Read the owner-scoped prompt and attachments for one assistant reply."""
    set_db_tenant_context(db, auth.tenant_id)
    repo = DeepSpaceChatRepository(db)
    assistant = repo.get_message_by_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        message_id=assistant_message_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    if assistant is None or assistant.role != "assistant":
        raise ApiError(
            code="MESSAGE_NOT_FOUND", message="DeepSpace turn not found.", status_code=404
        )
    messages = list(
        repo.get_messages(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
        )
    )
    assistant_index = next(
        (index for index, item in enumerate(messages) if item.id == assistant.id),
        -1,
    )
    if assistant_index < 0:
        raise ApiError(
            code="MESSAGE_NOT_FOUND", message="DeepSpace turn not found.", status_code=404
        )
    source_user = next(
        (item for item in reversed(messages[:assistant_index]) if item.role == "user"),
        None,
    )
    if source_user is None:
        raise ApiError(
            code="MESSAGE_NOT_FOUND",
            message="DeepSpace source prompt not found.",
            status_code=404,
        )
    prompt = str(
        source_user.active_version.content
        if source_user.active_version is not None
        else source_user.content
    )
    metadata = source_user.metadata_json if isinstance(source_user.metadata_json, dict) else {}
    attachments = metadata.get("attachments")
    attachment_ids = _attachment_file_ids(
        [item.get("id") for item in attachments if isinstance(item, dict) and item.get("id")]
        if isinstance(attachments, list)
        else []
    )
    return prompt, attachment_ids


def _dispatch_deepspace_queue(
    *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> None:
    """Best-effort wake-up; the durable queue poll retries broker failures."""
    try:
        dispatch_deepspace_turn_queue.apply_async(
            kwargs={
                "tenant_id": str(tenant_id),
                "user_id": str(user_id),
                "conversation_id": str(conversation_id),
            }
        )
    except Exception:  # noqa: BLE001
        logger.exception(
            "Failed to dispatch a DeepSpace queue; the durable queue will retry",
            extra={"tenant_id": str(tenant_id), "conversation_id": str(conversation_id)},
        )


async def _publish_conversation_event(
    *,
    auth: AuthContext,
    event_type: str,
    conversation_id: uuid.UUID,
    data: dict[str, Any] | None = None,
) -> None:
    """Best-effort realtime notification; REST remains authoritative."""
    try:
        await publish_event(
            get_settings(),
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            event_type=event_type,
            resource="conversations",
            data={"conversation_id": str(conversation_id), **(data or {})},
        )
    except Exception:  # noqa: BLE001
        logger.warning("Failed to publish conversation realtime event", exc_info=True)


def _safe_history_metadata(value: Any) -> dict[str, Any]:
    """Never return legacy raw reasoning from a history/reload response."""
    metadata = dict(value or {})
    # Continuation blobs are encrypted provider protocol data, never history
    # or activity content for a client.
    metadata.pop("_deepspace_provider_continuations", None)
    thinking = metadata.get("thinking")
    if not isinstance(thinking, dict):
        return metadata
    if metadata.get("thinking_redaction_version") != REASONING_REDACTION_VERSION:
        metadata.pop("thinking", None)
        return metadata
    metadata["thinking"] = {
        **thinking,
        "content": redact_reasoning_text(str(thinking.get("content") or "")),
    }
    return metadata


def _serialize_message(message: Any) -> MessageSchema:
    versions = [
        MessageVersionSchema.model_validate(item).model_copy(
            update={"metadata_json": _safe_history_metadata(item.metadata_json)}
        )
        for item in message.versions
    ]
    active_version = message.active_version
    return MessageSchema(
        id=message.id,
        role=message.role,
        content=(active_version.content if active_version is not None else message.content),
        metadata_json=_safe_history_metadata(
            active_version.metadata_json if active_version is not None else message.metadata_json
        ),
        created_at=message.created_at,
        active_version_id=message.active_version_id,
        active_version_index=(active_version.version_index if active_version is not None else 1),
        version_count=max(len(versions), 1),
        versions=versions,
    )


_VISUAL_FENCE_CONTENT_RE = re.compile(
    r"(?P<open>```(?P<kind>chart|card|graph|gallery)[^\r\n]*\r?\n)"
    r"(?P<body>[\s\S]*?)(?P<close>\r?\n```)",
    re.IGNORECASE,
)


def _replace_visual_fence_content(content: str, *, block_id: str, block: dict[str, Any]) -> str:
    """Refresh the Markdown source for a visual edit so chat reloads its model."""
    source_markdown = block.get("source_markdown")

    def replace(match: re.Match[str]) -> str:
        body = match.group("body")
        try:
            parsed = json.loads(body)
        except (TypeError, ValueError):
            return match.group(0)
        if not isinstance(parsed, dict):
            return match.group(0)
        id_matches = parsed.get("id") == block_id or parsed.get("block_id") == block_id
        source_matches = (
            isinstance(source_markdown, str) and body.strip() == source_markdown.strip()
        )
        if not id_matches and not source_matches:
            return match.group(0)
        updated = dict(block)
        updated["id"] = block_id
        updated["block_id"] = block_id
        # Once the canonical id is present, subsequent edits find the block by
        # id. Keeping the original source string would become stale.
        updated["source_markdown"] = None
        return f"{match.group('open')}{json.dumps(updated, ensure_ascii=False, indent=2)}{match.group('close')}"

    return _VISUAL_FENCE_CONTENT_RE.sub(replace, content, count=1)


async def _authenticate_websocket_auth_context(
    websocket: Any,
    *,
    db: Session,
    settings: Settings,
) -> AuthContext:
    """Shared authentication helper for client storage and collection sockets."""
    ticket = str(websocket.query_params.get("ticket") or "").strip()
    if ticket:
        raw = None
        try:
            redis_client = get_redis_client()
            key = f"collection_ws_ticket:{ticket}"
            raw = redis_client.get(key)
            if raw is not None:
                redis_client.delete(key)
        except Exception:  # noqa: BLE001
            logger.warning("Collection WebSocket ticket lookup failed", exc_info=True)
        if raw is None:
            raise ApiError(
                code="AUTH_REQUIRED",
                message="The WebSocket ticket is invalid or expired.",
                status_code=401,
            )
        try:
            payload = json.loads(raw)
            return AuthContext(
                user_id=uuid.UUID(str(payload["user_id"])),
                tenant_id=uuid.UUID(str(payload["tenant_id"])),
                roles=frozenset(str(role) for role in payload.get("roles", [])),
                permissions=frozenset(
                    str(permission) for permission in payload.get("permissions", [])
                ),
                token_id=str(payload.get("token_id") or "collection-ws-ticket"),
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ApiError(
                code="AUTH_REQUIRED",
                message="The WebSocket ticket is invalid.",
                status_code=401,
            ) from exc
    headers = getattr(websocket, "headers", {})
    authorization = str(headers.get("authorization") or "").strip()
    scheme, separator, credential = authorization.partition(" ")
    token = credential.strip() if separator and scheme.casefold() == "bearer" else ""
    # Keep query-token compatibility for existing clients. New clients should
    # use Authorization headers to avoid credentials in proxy/access logs.
    token = token or str(websocket.query_params.get("token") or "").strip()
    tenant_id = str(websocket.query_params.get("tenant_id") or "").strip() or None

    is_sqlite = False
    try:
        bind = getattr(db, "bind", None) or db.get_bind()
        is_sqlite = bind is not None and bind.dialect.name == "sqlite"
    except Exception:
        pass

    if is_sqlite and (not token or token in {"local-token", "null", "undefined"}):
        local_tenant_id = uuid.UUID("00000000-0000-0000-0000-000000000001")
        local_user_id = uuid.UUID("00000000-0000-0000-0000-000000000002")
        return AuthContext(
            user_id=local_user_id,
            tenant_id=local_tenant_id,
            roles=frozenset(
                {"admin", "staff", "feedback_manager", "collection_moderator", "support_manager"}
            ),
            permissions=frozenset({"*"}),
            token_id="local-token",
            auth_type="local",
        )

    if not token:
        raise ApiError(
            code="AUTH_REQUIRED",
            message="Bearer access token or API key is required.",
            status_code=401,
        )

    if token.startswith(API_KEY_PREFIX):
        from app.auth.repositories.api_keys import ApiKeysRepository

        repo = ApiKeysRepository(db)
        api_key = repo.get_by_hash(key_hash=repo.hash_key(token))
        if api_key is None:
            raise ApiError(
                code="INVALID_API_KEY",
                message="API key is invalid or revoked.",
                status_code=401,
            )
        requested_tenant_id = None
        if tenant_id:
            try:
                requested_tenant_id = uuid.UUID(tenant_id)
            except ValueError as exc:
                raise ApiError(
                    code="INVALID_TENANT_ID",
                    message="tenant_id must be a valid UUID.",
                    status_code=400,
                ) from exc
        return build_auth_context_from_api_key(
            api_key=api_key,
            requested_tenant_id=requested_tenant_id,
            db=db,
        )

    return build_auth_context_from_jwt(
        claims=decode_access_token(token, settings),
        x_tenant_id=tenant_id,
        db=db,
    )


def _require_websocket_permissions(auth: AuthContext) -> None:
    granted = resolve_permissions(
        roles=frozenset(auth.roles),
        direct_permissions=getattr(auth, "permissions", frozenset()),
    )
    if "queries:run" not in granted:
        raise ApiError(
            code="FORBIDDEN",
            message="Insufficient permissions for requested operation.",
            status_code=403,
            details={"missing_permissions": ["queries:run"]},
        )


def _conversation_retention_item(
    db: Session, *, tenant_id: uuid.UUID, conversation_id: uuid.UUID
) -> StorageLifecycleItem | None:
    return db.execute(
        select(StorageLifecycleItem).where(
            StorageLifecycleItem.tenant_id == tenant_id,
            StorageLifecycleItem.category == "chat_history",
            StorageLifecycleItem.source_type == "conversation",
            StorageLifecycleItem.source_id == str(conversation_id),
        )
    ).scalar_one_or_none()


def _conversation_retention_response(
    item: StorageLifecycleItem, *, restored_at: object | None = None
) -> ConversationRetentionSchema:
    # The caller may supply the restored timestamp through the item only when
    # needed; the archive manifest is queried by the route for full fidelity.
    return ConversationRetentionSchema(
        conversation_id=uuid.UUID(item.source_id),
        state=item.state,
        archived_at=item.archived_at,
        restored_at=restored_at if hasattr(restored_at, "isoformat") else None,
        pinned=bool(item.pinned),
        legal_hold=bool(item.legal_hold),
        admin_exempt=bool(item.admin_exempt),
        protection_reason=item.protection_reason,
    )


class ConversationRevertRequest(BaseModel):
    message_id: uuid.UUID
    selected_paths: list[str] | None = None
    rewind_messages: bool = False


def _resolve_chat_workspace_root(
    db: Session,
    auth: AuthContext,
    settings: Settings,
    conversation_id: uuid.UUID,
) -> Path:
    from app.deepspace.services.workspace.core.workspace_root import workspace_root_for

    repo = DeepSpaceChatRepository(db)
    conv = repo.get_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    workspace_id = getattr(conv, "workspace_id", None)
    return workspace_root_for(
        settings,
        auth.tenant_id,
        auth.user_id,
        str(workspace_id) if workspace_id is not None else None,
    )


class ConversationHandoffRequest(BaseModel):
    mode: str = "worktree"  # "worktree" | "workspace" | "directory"
    branch_name: str | None = None
    base_ref: str | None = None
    target_workspace_id: str | None = None
    target_path: str | None = None
    target_name: str | None = None
    summary: str | None = None
    create_new_session: bool = False


def _sandbox_mode_payload(
    *,
    db: Session,
    auth: AuthContext,
    conversation_id: uuid.UUID,
    settings: Settings,
    requested_mode: str | None,
) -> dict[str, Any]:
    """Return both the user's selection and the mode the backend will enforce."""
    deployment_default = str(getattr(settings, "deepspace_permission_mode", "workspace-write"))
    deployment_maximum = str(
        getattr(settings, "deepspace_sandbox_policy", None) or deployment_default
    )
    requested = requested_mode or deployment_default
    default_preset = str(getattr(settings, "deepspace_default_preset", "standard") or "standard")
    preset_id, custom_settings = PresetStateService(db).effective_preset_entry(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        deployment_default=default_preset,
    )
    resolution = resolve_preset(preset_id, settings=settings, custom_settings=custom_settings)
    preset_mode = resolution.preset.sandbox_mode
    effective = strictest_sandbox_mode(requested, preset_mode, deployment_maximum)
    effective = effective or deployment_default
    limit_reason = None
    if effective != requested:
        limit_reason = (
            "agent_mode" if preset_mode and effective == preset_mode else "deployment_policy"
        )
    return {
        "mode": requested,
        "requested_mode": requested,
        "effective_mode": effective,
        "recorded_mode": requested_mode,
        "deployment_default": deployment_default,
        "deployment_maximum": deployment_maximum,
        "preset": preset_id,
        "preset_mode": preset_mode,
        "mode_limited": effective != requested,
        "limit_reason": limit_reason,
        "available_modes": list(SANDBOX_MODES),
    }


router = APIRouter(prefix="/deepspace/chats", tags=["deepspace-chats"])

__all__ = [
    "APIRouter",
    "API_KEY_PREFIX",
    "AgentTeamError",
    "AgentTeamService",
    "Annotated",
    "Any",
    "ApiError",
    "ApprovalDecisionRequest",
    "AsyncIterator",
    "AuthContext",
    "BaseModel",
    "BulkDeleteRequest",
    "CONVERSATION_KIND",
    "ChatHistoryResponse",
    "ConversationAppendContentRequest",
    "ConversationCreateRequest",
    "ConversationForkRequest",
    "ConversationHandoffRequest",
    "ConversationListResponse",
    "ConversationRetentionProtectionRequest",
    "ConversationRetentionSchema",
    "ConversationRevertRequest",
    "ConversationSchema",
    "ConversationUpdate",
    "DeepSpaceChatRepository",
    "DeepSpaceChatService",
    "DeepSpaceContextCache",
    "DeepSpaceRequestMetricsRepository",
    "DeepSpaceRuntimeStore",
    "DeepSpaceTurnQueueStore",
    "DeepSpaceWorkflowJob",
    "Depends",
    "HTTPException",
    "Iterable",
    "LEGACY_USER_DEFAULT_CONVERSATION_ID",
    "MemoryFactSchema",
    "MemoryPreferencesSchema",
    "MemoryPreferencesUpdateRequest",
    "MemoryRetentionReportSchema",
    "MemoryUpdateRequest",
    "MemoryWriteRequest",
    "MessageEditRequest",
    "MessageSchema",
    "MessageVersionSchema",
    "Path",
    "PlanModeRequest",
    "PlanModeService",
    "PlanReviewRequest",
    "PlanStoreError",
    "PresetStateService",
    "Query",
    "QueueStateSchema",
    "QueueTurnEditConflictError",
    "QueueTurnEditRequest",
    "QueueTurnNotEditableError",
    "QueueTurnRequest",
    "QueuedTurnSchema",
    "REASONING_REDACTION_VERSION",
    "RateLimitService",
    "RegenerateRequest",
    "Request",
    "Response",
    "RetryFailedTurnRequest",
    "SANDBOX_MODES",
    "SSE_HEADERS",
    "SandboxModeError",
    "SandboxModeRequest",
    "SandboxModeService",
    "Session",
    "Settings",
    "SkillInvocationError",
    "StorageArchiveManifest",
    "StorageLifecycleItem",
    "StorageLifecycleService",
    "StorageQuotaExceededError",
    "StorageService",
    "StreamingResponse",
    "TEAM_TOOLS",
    "VisualBlockUpdateRequest",
    "WorkflowJobStore",
    "_VISUAL_FENCE_CONTENT_RE",
    "_attachment_file_ids",
    "_authenticate_websocket_auth_context",
    "_conversation_retention_item",
    "_conversation_retention_response",
    "_dispatch_deepspace_queue",
    "_publish_conversation_event",
    "_record_cancellation_marker",
    "_regeneration_source_snapshot",
    "_replace_visual_fence_content",
    "_require_websocket_permissions",
    "_resolve_chat_workspace_root",
    "_safe_history_metadata",
    "_sandbox_mode_payload",
    "_serialize_message",
    "_visible_conversation_schemas",
    "aioredis",
    "asyncio",
    "build_auth_context_from_api_key",
    "build_auth_context_from_jwt",
    "cancellation_key",
    "changed_file_projection",
    "channel_name",
    "declared_deliverable_projection",
    "decode_access_token",
    "decode_live_event",
    "delegation_tree",
    "deployment_persona_state",
    "dispatch_deepspace_turn_queue",
    "durable_workflow_run_detail",
    "durable_workflow_run_projection",
    "event_name_from_frame",
    "expand_user_skill_invocation",
    "fold_todos",
    "frames_after",
    "get_auth_context",
    "get_conversation_fork_service",
    "get_db",
    "get_redis_client",
    "get_settings",
    "goal_projection",
    "is_admin_role",
    "is_terminal_event",
    "job_projection",
    "json",
    "latest_sequence",
    "load_events",
    "logger",
    "logging",
    "managed_db_session",
    "monotonic",
    "normalize_reasoning_effort_value",
    "publish_event",
    "re",
    "redact_reasoning_text",
    "require_permissions",
    "resolve_permissions",
    "resolve_preset",
    "router",
    "run_deepspace_task",
    "select",
    "set_db_tenant_context",
    "sse",
    "stream_conversation_events",
    "strictest_sandbox_mode",
    "subagent_catalog_projection",
    "terminal_manager",
    "timeline_events",
    "tool_timeline",
    "trajectory_projection",
    "turn_boundary",
    "uuid",
    "validate_visual_block_payload",
    "workflow_run_projection",
    "workspace_skills",
]
