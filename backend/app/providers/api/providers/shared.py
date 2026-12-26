from __future__ import annotations

import ipaddress
import logging
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.auth.tenancy import require_request_tenant_id
from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.platform.database.session import get_db, managed_db_session
from app.providers.models.provider_config import ProviderConfig
from app.providers.repositories.provider_assignments import ProviderAssignmentsRepository
from app.providers.schemas import (
    MaskedProviderSecretResponse,
    ModelReasoningCapabilitiesRequest,
    ModelReasoningCapabilitiesResponse,
    ProviderAssignmentCreateRequest,
    ProviderAssignmentListResponse,
    ProviderAssignmentResponse,
    ProviderAssignmentUpdateRequest,
    ProviderCatalogEntry,
    ProviderCatalogResponse,
    ProviderConfigCreateRequest,
    ProviderConfigListResponse,
    ProviderConfigResponse,
    ProviderConfigUpdateRequest,
    ProviderDeleteResponse,
    ProviderDisconnectResponse,
    ProviderHealthResponse,
    ProviderModelListResponse,
    ProviderModelPreviewRequest,
    ProviderModelPullRequest,
    ProviderModelPullResponse,
    ProviderModelResponse,
    ProviderOAuthFlowStatusResponse,
    ProviderOAuthStartRequest,
    ProviderOAuthStartResponse,
    ProviderOAuthStatusResponse,
    ProviderRotateSecretRequest,
    ProviderTestResponse,
)
from app.providers.services import (
    ProviderHealthService,
    ProviderManagementService,
    ProviderModelsService,
    ProviderOAuthService,
)
from app.providers.services.adapters.codex_chatgpt_oauth import (
    CodexChatGPTOAuthError,
    codex_chatgpt_oauth_runtime,
)
from app.providers.services.adapters.openai_compatible_config import (
    openai_compatible_settings,
    provider_model_listing_enabled,
)
from app.providers.services.capabilities.context_window import resolve_verified_context_window
from app.providers.services.capabilities.reasoning_capabilities import merge_reasoning_capabilities
from app.providers.services.core.base import ProviderRequestError
from app.providers.services.core.registry import ProviderRegistry
from app.providers.services.core.selection_service import ProviderSelectionService
from app.providers.services.management.provider_models_service import (
    acquire_model_discovery_slot,
    provider_request_error_to_api_error,
    release_model_discovery_slot,
)
from app.providers.services.runtimes.codex_cli_runtime import (
    CodexCliRuntimeError,
    codex_cli_runtime,
    local_codex_cli_backend_enabled,
)
from app.system.services.user_notifications import add_user_notification, notify_platform_admins

logger = logging.getLogger(__name__)


router = APIRouter(prefix="/providers", tags=["providers"])


OPTIONAL_WORKSPACE_QUERY = Query(default=None)


OPTIONAL_CODE_QUERY = Query(default=None)


OPTIONAL_STATE_QUERY = Query(default=None)


def _local_model_assets_present(path: Any) -> bool:
    """Return true only when a downloaded local model has usable config and weights."""
    if not path.is_dir() or not (path / "config.json").is_file():
        return False
    return any(
        (path / filename).is_file()
        for filename in ("model.safetensors", "pytorch_model.bin", "model.onnx")
    )


@dataclass(frozen=True, slots=True)
class _ProviderModelContext:
    id: uuid.UUID
    provider_type: str
    api_base_url: str | None
    metadata_json: dict[str, Any]
    supports_chat: bool
    default_chat_model: str | None


def _is_database_lock_timeout(exc: OperationalError) -> bool:
    """Return whether a provider-list failure was caused by a transient lock."""

    original = getattr(exc, "orig", None)
    if getattr(original, "pgcode", None) == "55P03":
        return True
    detail = str(original or exc).lower()
    return (
        "lock timeout" in detail or "locknotavailable" in detail or "database is locked" in detail
    )


def _enforce_tenant_scope(request_tenant_id: uuid.UUID, auth: AuthContext) -> None:
    if request_tenant_id != auth.tenant_id:
        raise ApiError(
            code="TENANT_SCOPE_MISMATCH",
            message="Requested tenant does not match authenticated tenant scope.",
            status_code=403,
        )


def _health_response(row: Any) -> ProviderHealthResponse | None:
    if row is None:
        return None
    return ProviderHealthResponse(
        status=row.status,
        latency_ms=row.latency_ms,
        http_status=row.http_status,
        error_code=row.error_code,
        error_message_redacted=row.error_message_redacted,
        metadata_json=dict(row.metadata_json or {}),
        checked_at=row.checked_at,
    )


def _masked_secret_response(row: Any) -> MaskedProviderSecretResponse:
    return MaskedProviderSecretResponse(
        secret_type=row.secret_type,
        masked_value=row.masked_value,
        expires_at=row.expires_at,
        metadata=dict(row.metadata or {}),
    )


def _provider_config_response(
    service: ProviderManagementService,
    *,
    tenant_id: uuid.UUID,
    provider: Any,
) -> ProviderConfigResponse:
    supports_web_search = provider.provider_type in {"tavily", "searxng"} or bool(
        dict(provider.metadata_json or {}).get("supports_web_search")
    )
    return ProviderConfigResponse(
        id=provider.id,
        tenant_id=provider.tenant_id,
        workspace_id=provider.workspace_id,
        owner_user_id=provider.owner_user_id,
        visibility_scope=provider.visibility_scope,
        provider_type=provider.provider_type,
        display_name=provider.display_name,
        api_base_url=provider.api_base_url,
        auth_mode=provider.auth_mode,
        enabled=provider.enabled,
        is_local=provider.is_local,
        supports_chat=provider.supports_chat,
        supports_embeddings=provider.supports_embeddings,
        supports_reranking=provider.supports_reranking,
        supports_web_search=supports_web_search,
        supports_model_listing=provider.supports_model_listing,
        supports_model_install=provider.supports_model_install,
        default_chat_model=provider.default_chat_model,
        default_embedding_model=provider.default_embedding_model,
        default_reranker_model=provider.default_reranker_model,
        timeout_seconds=provider.timeout_seconds,
        priority=provider.priority,
        metadata_json=dict(provider.metadata_json or {}),
        created_at=provider.created_at,
        updated_at=provider.updated_at,
        secrets=[
            _masked_secret_response(item)
            for item in service.list_masked_secrets(
                tenant_id=tenant_id,
                provider_config_id=provider.id,
            )
        ],
        latest_health=_health_response(
            service.get_latest_health(
                tenant_id=tenant_id,
                provider_config_id=provider.id,
            )
        ),
    )


def _assignment_response(row: Any) -> ProviderAssignmentResponse:
    return ProviderAssignmentResponse(
        id=row.id,
        tenant_id=row.tenant_id,
        workspace_id=row.workspace_id,
        owner_user_id=row.owner_user_id,
        visibility_scope=row.visibility_scope,
        feature_scope=row.feature_scope,
        provider_config_id=row.provider_config_id,
        model_name=row.model_name,
        enabled=row.enabled,
        priority=row.priority,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _custom_reasoning_capabilities(
    provider: ProviderConfig | _ProviderModelContext | None,
) -> dict[str, Any] | None:
    if provider is None or provider.provider_type != "custom":
        return None
    configured = openai_compatible_settings(provider.metadata_json).reasoning
    efforts = (
        [effort for effort in configured.supported_efforts if effort in configured.effort_values]
        if configured.effort_parameter
        else []
    )
    return {
        "supports_reasoning": bool(efforts or configured.toggle_parameter),
        "reasoning_capabilities_known": True,
        "reasoning_visibility": "provider_exposed" if efforts else "hidden",
        "supports_thinking_summary_stream": bool(efforts) and configured.expose_response_reasoning,
        "supported_reasoning_efforts": efforts,
        "supports_thinking_toggle": bool(
            configured.toggle_parameter or configured.effort_off_value is not None
        ),
        "request_controls_on": (
            [configured.effort_parameter] if configured.effort_parameter else []
        )
        + ([configured.toggle_parameter] if configured.toggle_parameter else []),
        "request_controls_off": (
            [configured.toggle_parameter] if configured.toggle_parameter else []
        )
        + (
            [configured.effort_parameter]
            if configured.effort_off_value is not None and configured.effort_parameter
            else []
        ),
        "reasoning_effort_values": {effort: configured.effort_values[effort] for effort in efforts},
    }


def _model_response(
    row: Any,
    *,
    provider_type: str | None = None,
    base_url: str | None = None,
    custom_reasoning: dict[str, Any] | None = None,
) -> ProviderModelResponse:
    advertised_capabilities = dict(row.capabilities_json or {})
    capabilities = dict(advertised_capabilities)
    # Older cache rows can predate reasoning profiles. Resolve those profiles
    # in the response without rewriting persisted user/provider metadata; a
    # successful model refresh stores the merged result for subsequent reads.
    capabilities.update(
        merge_reasoning_capabilities(
            provider_type,
            row.model_name,
            base_url=base_url,
            advertised=capabilities,
        )
    )
    if custom_reasoning and advertised_capabilities.get("reasoning_capabilities_known") is not True:
        capabilities.update(custom_reasoning)
    context_window = row.context_window
    context_source = capabilities.get("context_window_source")
    if not isinstance(context_window, int) or context_window <= 0:
        verified = resolve_verified_context_window(
            row.model_name,
            provider_type=provider_type,
        )
        context_window = verified.context_window
        context_source = context_source or verified.source
    if context_source:
        capabilities["context_window_source"] = context_source
    return ProviderModelResponse(
        id=getattr(row, "id", None),
        provider_config_id=getattr(row, "provider_config_id", None),
        model_name=row.model_name,
        model_kind=row.model_kind,
        display_name=row.display_name,
        context_window=context_window,
        capabilities_json=capabilities,
        is_available=row.is_available,
        last_seen_at=row.last_seen_at,
    )


def _provider_model_responses(
    rows: list[Any],
    *,
    provider: ProviderConfig | _ProviderModelContext | None,
    assigned_chat_model: str | None = None,
) -> list[ProviderModelResponse]:
    provider_type = provider.provider_type if provider is not None else None
    custom_reasoning = _custom_reasoning_capabilities(provider)
    responses = [
        _model_response(
            row,
            provider_type=provider_type,
            base_url=provider.api_base_url if provider is not None else None,
            custom_reasoning=custom_reasoning,
        )
        for row in rows
    ]
    default_model = (
        provider.default_chat_model.strip()
        if provider is not None and provider.supports_chat and provider.default_chat_model
        else ""
    )
    candidate_models = list(
        dict.fromkeys(model for model in (default_model, assigned_chat_model) if model)
    )
    for model_name in candidate_models:
        if any(
            response.model_kind == "chat" and response.model_name == model_name
            for response in responses
        ):
            continue

        # A default or assigned model can be valid before its first successful
        # catalog refresh (including when model listing is disabled). Return its
        # verified profile so DeepSpace can render controls on first use.
        verified = resolve_verified_context_window(
            model_name,
            provider_type=provider_type,
        )
        capabilities = merge_reasoning_capabilities(
            provider_type,
            model_name,
            base_url=provider.api_base_url if provider is not None else None,
        )
        if custom_reasoning is not None:
            capabilities = custom_reasoning
        responses.append(
            ProviderModelResponse(
                id=None,
                provider_config_id=provider.id if provider is not None else None,
                model_name=model_name,
                model_kind="chat",
                display_name=model_name,
                context_window=verified.context_window,
                capabilities_json={
                    **capabilities,
                    **({"context_window_source": verified.source} if verified.source else {}),
                },
                is_available=True,
                last_seen_at=None,
            )
        )
    return responses


def _active_chat_model_for_provider(
    db: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    provider_config_id: uuid.UUID,
) -> str | None:
    """Return this user's active chat model for the provider, within tenant scope."""
    from app.providers.api import providers as _prov_facade

    assignment = _prov_facade.ProviderAssignmentsRepository(db).get_active_assignment(
        tenant_id=tenant_id,
        workspace_id=None,
        feature_scope="chat",
        owner_user_id=user_id,
    )
    if assignment is None or assignment.provider_config_id != provider_config_id:
        return None
    model_name = assignment.model_name
    return model_name.strip() or None if isinstance(model_name, str) else None


def _commit_or_rollback(
    *,
    db: Session,
    message: str,
    context: dict[str, str],
) -> None:
    try:
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.warning(message, extra=context, exc_info=True)
        raise ApiError(
            code="INTERNAL_SERVER_ERROR",
            message="Provider operation failed.",
            status_code=500,
        ) from exc


__all__ = [
    "APIRouter",
    "Any",
    "ApiError",
    "AuthContext",
    "BaseModel",
    "CodexChatGPTOAuthError",
    "CodexCliRuntimeError",
    "Depends",
    "Literal",
    "MaskedProviderSecretResponse",
    "ModelReasoningCapabilitiesRequest",
    "ModelReasoningCapabilitiesResponse",
    "OPTIONAL_CODE_QUERY",
    "OPTIONAL_STATE_QUERY",
    "OPTIONAL_WORKSPACE_QUERY",
    "OperationalError",
    "ProviderAssignmentCreateRequest",
    "ProviderAssignmentListResponse",
    "ProviderAssignmentResponse",
    "ProviderAssignmentUpdateRequest",
    "ProviderAssignmentsRepository",
    "ProviderCatalogEntry",
    "ProviderCatalogResponse",
    "ProviderConfig",
    "ProviderConfigCreateRequest",
    "ProviderConfigListResponse",
    "ProviderConfigResponse",
    "ProviderConfigUpdateRequest",
    "ProviderDeleteResponse",
    "ProviderDisconnectResponse",
    "ProviderHealthResponse",
    "ProviderHealthService",
    "ProviderManagementService",
    "ProviderModelListResponse",
    "ProviderModelPreviewRequest",
    "ProviderModelPullRequest",
    "ProviderModelPullResponse",
    "ProviderModelResponse",
    "ProviderModelsService",
    "ProviderOAuthFlowStatusResponse",
    "ProviderOAuthService",
    "ProviderOAuthStartRequest",
    "ProviderOAuthStartResponse",
    "ProviderOAuthStatusResponse",
    "ProviderRegistry",
    "ProviderRequestError",
    "ProviderRotateSecretRequest",
    "ProviderSelectionService",
    "ProviderTestResponse",
    "Query",
    "Request",
    "Response",
    "Session",
    "Settings",
    "_ProviderModelContext",
    "_active_chat_model_for_provider",
    "_assignment_response",
    "_commit_or_rollback",
    "_custom_reasoning_capabilities",
    "_enforce_tenant_scope",
    "_health_response",
    "_is_database_lock_timeout",
    "_local_model_assets_present",
    "_masked_secret_response",
    "_model_response",
    "_provider_config_response",
    "_provider_model_responses",
    "acquire_model_discovery_slot",
    "add_user_notification",
    "codex_chatgpt_oauth_runtime",
    "codex_cli_runtime",
    "dataclass",
    "get_auth_context",
    "get_db",
    "get_settings",
    "ipaddress",
    "local_codex_cli_backend_enabled",
    "logger",
    "logging",
    "managed_db_session",
    "merge_reasoning_capabilities",
    "notify_platform_admins",
    "openai_compatible_settings",
    "provider_model_listing_enabled",
    "provider_request_error_to_api_error",
    "release_model_discovery_slot",
    "require_permissions",
    "require_request_tenant_id",
    "resolve_verified_context_window",
    "router",
    "uuid",
]
