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
from app.providers.services.base import ProviderRequestError
from app.providers.services.codex_chatgpt_oauth import (
    CodexChatGPTOAuthError,
    codex_chatgpt_oauth_runtime,
)
from app.providers.services.codex_cli_runtime import (
    CodexCliRuntimeError,
    codex_cli_runtime,
    local_codex_cli_backend_enabled,
)
from app.providers.services.context_window import resolve_verified_context_window
from app.providers.services.openai_compatible_config import (
    openai_compatible_settings,
    provider_model_listing_enabled,
)
from app.providers.services.provider_models_service import (
    acquire_model_discovery_slot,
    provider_request_error_to_api_error,
    release_model_discovery_slot,
)
from app.providers.services.reasoning_capabilities import merge_reasoning_capabilities
from app.providers.services.registry import ProviderRegistry
from app.providers.services.selection_service import ProviderSelectionService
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
    assignment = ProviderAssignmentsRepository(db).get_active_assignment(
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


@router.get(
    "",
    response_model=ProviderConfigListResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
async def list_providers(
    workspace_id: uuid.UUID | None = OPTIONAL_WORKSPACE_QUERY,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
) -> ProviderConfigListResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    from app.deepspace.integrations.client_proxy import (
        INTERACTIVE_STORAGE_RPC_TIMEOUT_SECONDS,
        client_proxy_registry,
    )

    if client_proxy_registry.is_client_connected(str(auth.tenant_id), str(auth.user_id)):
        try:
            items_data = await client_proxy_registry.db_proxy_call(
                str(auth.tenant_id),
                str(auth.user_id),
                "db.providers.list_providers",
                {"workspace_id": str(workspace_id) if workspace_id else None},
                timeout=INTERACTIVE_STORAGE_RPC_TIMEOUT_SECONDS,
            )
            return ProviderConfigListResponse(
                items=[ProviderConfigResponse.model_validate(item) for item in items_data]
            )
        except (TimeoutError, RuntimeError, OSError):
            logger.warning(
                "Client provider storage unavailable; using server-side provider data.",
                extra={"tenant_id": str(auth.tenant_id), "user_id": str(auth.user_id)},
            )

    # Do not acquire a database connection until the client-owned storage
    # branch is complete.  A suspended client must never occupy a pool slot
    # while its RPC timeout elapses.
    with managed_db_session() as db:
        service = ProviderManagementService(db)
        try:
            items = service.list_providers(
                tenant_id=auth.tenant_id,
                actor_user_id=auth.user_id,
                workspace_id=workspace_id,
            )
        except OperationalError as exc:
            # A concurrent maintenance request can still hold a row lock if
            # it started before advisory locking was deployed.  Serve the
            # persisted provider configuration instead of surfacing a 500;
            # the next request will refresh the managed cache once the lock is
            # free.  Never hide unrelated database failures.
            if not _is_database_lock_timeout(exc):
                raise
            db.rollback()
            logger.warning(
                "Provider maintenance was lock-contended; serving persisted provider rows.",
                extra={"tenant_id": str(auth.tenant_id), "user_id": str(auth.user_id)},
            )
            items = list(
                service.configs.list_by_workspace(
                    tenant_id=auth.tenant_id,
                    workspace_id=None,
                    owner_user_id=auth.user_id,
                )
            )
        return ProviderConfigListResponse(
            items=[
                _provider_config_response(service, tenant_id=auth.tenant_id, provider=item)
                for item in items
            ]
        )


@router.post(
    "",
    response_model=ProviderConfigResponse,
    dependencies=[Depends(require_permissions("providers:write"))],
)
async def create_provider(
    payload: ProviderConfigCreateRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderConfigResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    from app.deepspace.integrations.client_proxy import client_proxy_registry

    if client_proxy_registry.is_client_connected(str(auth.tenant_id), str(auth.user_id)):
        payload_dict = payload.model_dump()
        if "workspace_id" in payload_dict and payload_dict["workspace_id"]:
            payload_dict["workspace_id"] = str(payload_dict["workspace_id"])
        provider_data = await client_proxy_registry.db_proxy_call(
            str(auth.tenant_id),
            str(auth.user_id),
            "db.providers.create_provider",
            payload_dict,
        )
        return ProviderConfigResponse.model_validate(provider_data)

    service = ProviderManagementService(db)
    provider = service.create_provider(
        tenant_id=auth.tenant_id,
        workspace_id=payload.workspace_id,
        actor_user_id=auth.user_id,
        provider_type=payload.provider_type,
        display_name=payload.display_name,
        api_base_url=payload.api_base_url,
        auth_mode=payload.auth_mode,
        enabled=payload.enabled,
        is_local=payload.is_local,
        supports_chat=payload.supports_chat,
        supports_embeddings=payload.supports_embeddings,
        supports_reranking=payload.supports_reranking,
        supports_web_search=payload.supports_web_search,
        supports_model_listing=payload.supports_model_listing,
        supports_model_install=payload.supports_model_install,
        default_chat_model=payload.default_chat_model,
        default_embedding_model=payload.default_embedding_model,
        default_reranker_model=payload.default_reranker_model,
        timeout_seconds=payload.timeout_seconds,
        priority=payload.priority,
        metadata_json=payload.metadata_json,
        api_key=payload.api_key,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to create provider config.",
        context={"tenant_id": str(auth.tenant_id), "user_id": str(auth.user_id)},
    )
    return _provider_config_response(service, tenant_id=auth.tenant_id, provider=provider)


@router.get(
    "/catalog/supported-types",
    response_model=ProviderCatalogResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
def get_supported_provider_types(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderCatalogResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = ProviderManagementService(db)
    return ProviderCatalogResponse(
        items=[ProviderCatalogEntry.model_validate(item) for item in service.list_supported_types()]
    )


@router.get(
    "/codex-local/status",
    dependencies=[Depends(require_permissions("providers:read"))],
)
async def get_local_codex_status(
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    if not local_codex_cli_backend_enabled(get_settings().redis_url):
        return {
            "available": False,
            "chatgptSignInAvailable": False,
            "accounts": [],
            "models": [],
            "message": "Codex sign-in is available only in the standalone local Kinesis backend.",
        }
    try:
        cli_status = await codex_cli_runtime.status()
    except CodexCliRuntimeError as exc:
        cli_status = {
            "available": False,
            "accounts": [],
            "models": [],
            "message": str(exc),
            "cliMessage": str(exc),
        }
    oauth_error: str | None = None
    try:
        oauth_accounts = codex_chatgpt_oauth_runtime.accounts(
            tenant_id=auth.tenant_id,
            actor_user_id=auth.user_id,
        )
    except CodexChatGPTOAuthError as exc:
        oauth_accounts = []
        oauth_error = str(exc)
    cli_accounts = cli_status.get("accounts", [])
    accounts = [
        *(cli_accounts if isinstance(cli_accounts, list) else []),
        *oauth_accounts,
    ]
    oauth_available = codex_chatgpt_oauth_runtime.available() and oauth_error is None
    cli_available = bool(cli_status.get("available"))
    message: str | None
    if cli_available and oauth_available:
        message = "Use the signed-in local Codex CLI account or continue with ChatGPT."
    elif cli_available:
        message = "Use the signed-in local Codex CLI account."
        if oauth_error:
            message = f"{message} ChatGPT sign-in is unavailable: {oauth_error}"
    elif oauth_available:
        message = "Continue with ChatGPT to connect an account on this computer."
    else:
        fallback_message = oauth_error or cli_status.get("message")
        message = fallback_message if isinstance(fallback_message, str) else None
    return {
        "available": cli_available or oauth_available,
        "chatgptSignInAvailable": oauth_available,
        "accounts": accounts,
        "models": cli_status.get("models", []) if cli_available else [],
        "cliMessage": (
            cli_status.get("cliMessage")
            or (oauth_error if cli_available else None)
            or cli_status.get("message", "")
        ),
        "message": message,
    }


@router.get(
    "/codex-local/models",
    dependencies=[Depends(require_permissions("providers:read"))],
)
async def get_local_codex_models(
    auth: AuthContext = Depends(get_auth_context),
    account_id: str | None = Query(default=None, min_length=1, max_length=64),
) -> list[dict[str, Any]]:
    if not local_codex_cli_backend_enabled(get_settings().redis_url):
        return []
    try:
        if account_id and codex_chatgpt_oauth_runtime.has_account(
            account_id=account_id,
            tenant_id=str(auth.tenant_id),
            actor_user_id=str(auth.user_id),
        ):
            return await codex_chatgpt_oauth_runtime.models(
                account_id=account_id,
                tenant_id=str(auth.tenant_id),
                actor_user_id=str(auth.user_id),
            )
    except CodexChatGPTOAuthError as exc:
        raise ApiError(
            code="PROVIDER_OAUTH_UNSUPPORTED",
            message=str(exc),
            status_code=exc.status_code,
        ) from exc
    status = await codex_cli_runtime.status()
    if account_id and not any(
        isinstance(account, dict) and account.get("id") == account_id
        for account in status.get("accounts", [])
    ):
        raise ApiError(
            code="PROVIDER_NOT_FOUND",
            message="The selected Codex account is not available to this user.",
            status_code=404,
        )
    models = status.get("models", [])
    return (
        [model for model in models if isinstance(model, dict)] if isinstance(models, list) else []
    )


class LocalOnnxInstallRequest(BaseModel):
    kind: Literal["ocr", "embedding", "reranker"]


@router.get(
    "/local-onnx/status",
    dependencies=[Depends(require_permissions("providers:read"))],
)
def get_local_onnx_status(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    _enforce_tenant_scope(request_tenant_id, auth)
    from app.local_vector.onnx_runtime import get_local_onnx_runtime_status

    status = get_local_onnx_runtime_status()
    selections = ProviderSelectionService(db, settings)
    embedding_candidates = selections.resolve_embeddings(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        record_audit=False,
    )
    reranking_candidates = selections.resolve_reranking(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        record_audit=False,
    )
    external_embedding_ready = any(
        candidate.provider_type != "sentence-transformers" and bool(candidate.model_name)
        for candidate in embedding_candidates.candidates
    )
    external_reranker_ready = any(
        candidate.provider_type != "sentence-transformers" and bool(candidate.model_name)
        for candidate in reranking_candidates.candidates
    )
    embedding_ready = bool(status["embedding"]["ready"]) or external_embedding_ready
    reranker_ready = bool(status["reranker"]["ready"]) or external_reranker_ready
    return {
        **status,
        # Explicit configuration fields distinguish assignment/model-file
        # readiness from a remote provider health check. Legacy *_ready keys
        # remain as compatible aliases for existing desktop clients.
        "embedding_configured": embedding_ready,
        "reranker_configured": reranker_ready,
        "embedding_ready": embedding_ready,
        "reranker_ready": reranker_ready,
        # Reranking improves candidate order but is optional; the retrieval
        # service preserves first-stage results when it is absent or fails.
        "query_ready": embedding_ready,
    }


@router.post(
    "/local-onnx/install",
    dependencies=[Depends(require_permissions("providers:write"))],
)
def install_local_onnx_runtime_model(
    payload: LocalOnnxInstallRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    _enforce_tenant_scope(request_tenant_id, auth)
    from app.local_vector.onnx_runtime import install_local_onnx_model

    try:
        install_local_onnx_model(payload.kind, settings=settings)
    except Exception as exc:  # noqa: BLE001
        raise ApiError(
            code="MODEL_DOWNLOAD_FAILED",
            message=f"Failed to download local ONNX {payload.kind} model. Check the network and retry.",
            status_code=502,
        ) from exc
    return get_local_onnx_status(
        request_tenant_id=request_tenant_id,
        auth=auth,
        db=db,
        settings=settings,
    )


@router.post(
    "/models/preview",
    response_model=ProviderModelListResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
def preview_models(
    payload: ProviderModelPreviewRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderModelListResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    provider = ProviderConfig(
        tenant_id=auth.tenant_id,
        owner_user_id=auth.user_id,
        workspace_id=payload.workspace_id,
        provider_type=payload.provider_type,
        display_name=payload.provider_type,
        api_base_url=payload.api_base_url,
        auth_mode=payload.auth_mode,
        enabled=True,
        is_local=payload.auth_mode == "local_no_key"
        or payload.provider_type in {"ollama", "lmstudio"},
        supports_chat=payload.supports_chat,
        supports_embeddings=payload.supports_embeddings,
        supports_reranking=payload.supports_reranking,
        supports_model_listing=payload.supports_model_listing,
        supports_model_install=False,
        default_chat_model=None,
        default_embedding_model=None,
        default_reranker_model=None,
        timeout_seconds=30,
        priority=100,
        metadata_json=dict(payload.metadata_json or {}),
    )
    registry = ProviderRegistry(settings)
    acquire_model_discovery_slot("preview")
    try:
        discovery_api_key = (
            None if payload.provider_type.strip().lower() == "cline" else payload.api_key
        )
        discovery = registry.get_model_discovery_provider_from_config(
            provider, api_key=discovery_api_key
        )
        logger.info(
            f"Model discovery for {payload.provider_type}: base_url={getattr(discovery, 'base_url', 'N/A')}"
        )
        listing_available = bool(
            provider_model_listing_enabled(
                payload.provider_type,
                payload.supports_model_listing,
            )
            and getattr(discovery, "supports_model_listing", True)
        )
        infos = list(discovery.list_models()) if listing_available and payload.supports_chat else []
        logger.info(f"Found {len(infos)} chat models, supports_chat={payload.supports_chat}")
        if listing_available and payload.supports_embeddings:
            infos.extend(list(discovery.list_embedding_models()))
        if listing_available and payload.supports_reranking:
            infos.extend(list(discovery.list_reranker_models()))
    except ProviderRequestError as exc:
        logger.error(f"ProviderRequestError: {exc}")
        raise provider_request_error_to_api_error(exc, operation="preview") from exc
    except Exception as exc:  # noqa: BLE001
        logger.error(f"Exception in model preview: {exc}", exc_info=True)
        raise ApiError(
            code="PROVIDER_TEST_FAILED",
            message="Provider model preview failed.",
            status_code=502,
        ) from exc
    finally:
        release_model_discovery_slot()

    items: list[ProviderModelResponse] = []
    seen: set[tuple[str, str]] = set()
    for info in infos:
        key = (info.name, info.kind)
        if key in seen:
            continue
        seen.add(key)
        context_window = info.context_window
        context_source = info.context_window_source
        if not isinstance(context_window, int) or context_window <= 0:
            verified = resolve_verified_context_window(
                info.name,
                provider_type=payload.provider_type,
            )
            context_window = verified.context_window
            context_source = context_source or verified.source
        capabilities = dict(info.capabilities)
        capabilities.update(
            merge_reasoning_capabilities(
                payload.provider_type,
                info.name,
                base_url=payload.api_base_url,
                advertised=capabilities,
            )
        )
        if context_source:
            capabilities["context_window_source"] = context_source
        items.append(
            ProviderModelResponse(
                id=None,
                provider_config_id=None,
                model_name=info.name,
                model_kind=info.kind,
                display_name=info.display_name,
                context_window=context_window,
                capabilities_json=capabilities,
                is_available=True,
                last_seen_at=None,
            )
        )
    return ProviderModelListResponse(items=items)


@router.post(
    "/assignments",
    response_model=ProviderAssignmentResponse,
    dependencies=[Depends(require_permissions("providers:assign"))],
)
def create_assignment(
    payload: ProviderAssignmentCreateRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderAssignmentResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = ProviderManagementService(db).create_assignment(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        workspace_id=payload.workspace_id,
        feature_scope=payload.feature_scope,
        provider_config_id=payload.provider_config_id,
        model_name=payload.model_name,
        enabled=payload.enabled,
        priority=payload.priority,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to create provider assignment.",
        context={
            "tenant_id": str(auth.tenant_id),
            "provider_id": str(payload.provider_config_id),
        },
    )
    return _assignment_response(row)


@router.get(
    "/assignments",
    response_model=ProviderAssignmentListResponse,
    dependencies=[Depends(require_permissions("providers:assign"))],
)
def list_assignments(
    workspace_id: uuid.UUID | None = OPTIONAL_WORKSPACE_QUERY,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderAssignmentListResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    rows = ProviderManagementService(db).list_assignments(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        workspace_id=workspace_id,
    )
    return ProviderAssignmentListResponse(items=[_assignment_response(row) for row in rows])


@router.patch(
    "/assignments/{assignment_id}",
    response_model=ProviderAssignmentResponse,
    dependencies=[Depends(require_permissions("providers:assign"))],
)
def update_assignment(
    assignment_id: uuid.UUID,
    payload: ProviderAssignmentUpdateRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderAssignmentResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    values = payload.model_dump(exclude_none=True)
    row = ProviderManagementService(db).update_assignment(
        tenant_id=auth.tenant_id,
        assignment_id=assignment_id,
        actor_user_id=auth.user_id,
        values=values,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to update provider assignment.",
        context={"tenant_id": str(auth.tenant_id), "assignment_id": str(assignment_id)},
    )
    return _assignment_response(row)


@router.delete(
    "/assignments/{assignment_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("providers:assign"))],
)
def delete_assignment(
    assignment_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    _enforce_tenant_scope(request_tenant_id, auth)
    deleted = ProviderManagementService(db).delete_assignment(
        tenant_id=auth.tenant_id,
        assignment_id=assignment_id,
        actor_user_id=auth.user_id,
    )
    if not deleted:
        raise ApiError(
            code="PROVIDER_ASSIGNMENT_INVALID",
            message="Provider assignment not found.",
            status_code=404,
        )
    _commit_or_rollback(
        db=db,
        message="Failed to delete provider assignment.",
        context={"tenant_id": str(auth.tenant_id), "assignment_id": str(assignment_id)},
    )
    return Response(status_code=204)


@router.get(
    "/{provider_id}",
    response_model=ProviderConfigResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
def get_provider(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderConfigResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = ProviderManagementService(db)
    provider = service.get_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    return _provider_config_response(service, tenant_id=auth.tenant_id, provider=provider)


@router.patch(
    "/{provider_id}",
    response_model=ProviderConfigResponse,
    dependencies=[Depends(require_permissions("providers:write"))],
)
def update_provider(
    provider_id: uuid.UUID,
    payload: ProviderConfigUpdateRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderConfigResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    values = payload.model_dump(exclude_none=True, exclude={"api_key"})
    service = ProviderManagementService(db)
    provider = service.update_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
        values=values,
        api_key=payload.api_key,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to update provider config.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return _provider_config_response(service, tenant_id=auth.tenant_id, provider=provider)


@router.delete(
    "/{provider_id}",
    response_model=ProviderDeleteResponse,
    dependencies=[Depends(require_permissions("providers:write"))],
)
def delete_provider(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderDeleteResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = ProviderManagementService(db)
    status = service.delete_or_disable_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to delete or disable provider config.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return ProviderDeleteResponse(provider_id=provider_id, status=status)


@router.post(
    "/{provider_id}/test",
    response_model=ProviderTestResponse,
    dependencies=[Depends(require_permissions("providers:test"))],
)
def test_provider(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderTestResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    row = ProviderModelsService(db, ProviderRegistry(settings)).test_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    if row.status.lower() not in {"healthy", "ok", "success"}:
        provider = ProviderManagementService(db).get_provider(
            tenant_id=auth.tenant_id,
            provider_config_id=provider_id,
            actor_user_id=auth.user_id,
        )
        recipient_id = provider.owner_user_id or auth.user_id
        add_user_notification(
            db,
            tenant_id=auth.tenant_id,
            recipient_user_id=recipient_id,
            event_domain="provider",
            event_type="health_check_failed",
            title="Provider health check failed",
            message=f"{provider.display_name} is not responding successfully. Review provider settings and health details.",
            href="/dashboard/settings/providers",
            resource_id=provider_id,
            idempotency_key=f"provider:failed:{provider_id}:{row.checked_at.strftime('%Y%m%d%H%M')}",
        )
        notify_platform_admins(
            db,
            event_domain="provider",
            event_type="health_check_failed",
            title="Provider health check failed",
            message=f"A provider health check failed for {provider.display_name}.",
            href="/dashboard/settings/providers",
            resource_id=provider_id,
        )
    _commit_or_rollback(
        db=db,
        message="Failed to test provider.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return ProviderTestResponse(
        provider_id=str(provider_id),
        status=row.status,
        latency_ms=row.latency_ms,
        http_status=row.http_status,
        error_code=row.error_code,
        error_message_redacted=row.error_message_redacted,
        metadata_json=dict(row.metadata_json or {}),
        checked_at=row.checked_at,
    )


@router.get(
    "/{provider_id}/health",
    response_model=ProviderHealthResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
def get_provider_health(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderHealthResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    ProviderManagementService(db).get_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    service = ProviderHealthService(db, ProviderRegistry(settings))
    row = service.latest(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
    )
    if row is None:
        raise ApiError(
            code="PROVIDER_HEALTH_CHECK_FAILED",
            message="Provider health has not been checked yet.",
            status_code=404,
        )
    response = _health_response(row)
    if response is None:
        raise ApiError(
            code="PROVIDER_HEALTH_CHECK_FAILED",
            message="Provider health has not been checked yet.",
            status_code=404,
        )
    return response


@router.post(
    "/{provider_id}/models/refresh",
    response_model=ProviderModelListResponse,
    dependencies=[Depends(require_permissions("providers:test"))],
)
def refresh_provider_models(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderModelListResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    # Keep the provider row loaded before refresh. Its defaults can change while
    # the catalog is refreshed, so snapshot it after refresh but before commit.
    provider_row = db.get(ProviderConfig, provider_id)
    assigned_chat_model = _active_chat_model_for_provider(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        provider_config_id=provider_id,
    )
    models_service = ProviderModelsService(db, ProviderRegistry(settings))
    rows = models_service.refresh_models(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    provider = (
        _ProviderModelContext(
            id=provider_row.id,
            provider_type=provider_row.provider_type,
            api_base_url=provider_row.api_base_url,
            metadata_json=dict(provider_row.metadata_json or {}),
            supports_chat=provider_row.supports_chat,
            default_chat_model=provider_row.default_chat_model,
        )
        if provider_row is not None
        else None
    )
    _commit_or_rollback(
        db=db,
        message="Failed to refresh provider models.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return ProviderModelListResponse(
        items=_provider_model_responses(
            rows,
            provider=provider,
            assigned_chat_model=assigned_chat_model,
        )
    )


@router.get(
    "/{provider_id}/models",
    response_model=ProviderModelListResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
def list_provider_models(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderModelListResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    models_service = ProviderModelsService(db, ProviderRegistry(settings))
    rows = models_service.list_models(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    provider = db.get(ProviderConfig, provider_id)
    assigned_chat_model = _active_chat_model_for_provider(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        provider_config_id=provider_id,
    )
    return ProviderModelListResponse(
        items=_provider_model_responses(
            rows,
            provider=provider,
            assigned_chat_model=assigned_chat_model,
        )
    )


@router.post(
    "/{provider_id}/models/reasoning-capabilities",
    response_model=ModelReasoningCapabilitiesResponse,
    dependencies=[Depends(require_permissions("providers:read"))],
)
def get_model_reasoning_capabilities(
    provider_id: uuid.UUID,
    payload: ModelReasoningCapabilitiesRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ModelReasoningCapabilitiesResponse:
    """Get reasoning capabilities for a specific model from a provider."""
    _enforce_tenant_scope(request_tenant_id, auth)
    provider = db.get(ProviderConfig, provider_id)
    if not provider or provider.tenant_id != auth.tenant_id:
        raise ApiError(code="PROVIDER_NOT_FOUND", message="Provider not found.", status_code=404)

    # Resolve API key
    models_service = ProviderModelsService(db, ProviderRegistry(settings))
    api_key = None
    if provider.auth_mode not in {"none", "local_no_key"}:
        try:
            api_key = models_service._resolve_api_key(tenant_id=auth.tenant_id, provider=provider)
        except Exception:
            api_key = None

    # Import here to avoid circular imports
    # Run async discovery in sync context
    import asyncio

    from app.providers.services.reasoning_cache import (
        discover_reasoning_capabilities,
        get_reasoning_cache,
    )

    async def _discover() -> dict[str, Any] | None:
        return await discover_reasoning_capabilities(
            provider.provider_type,
            payload.model_name,
            base_url=provider.api_base_url,
            api_key=api_key,
        )

    try:
        capabilities = asyncio.run(_discover())
    except Exception as e:
        logger.warning(
            "Reasoning discovery failed for %s/%s: %s",
            provider.provider_type,
            payload.model_name,
            e,
        )
        # Return static profile as fallback
        from app.providers.services.reasoning_capabilities import reasoning_capabilities

        capabilities = reasoning_capabilities(
            provider.provider_type, payload.model_name, base_url=provider.api_base_url
        )

    capability_data = capabilities if isinstance(capabilities, dict) else {}

    # Check if cached
    cache = get_reasoning_cache()
    cached_entry = cache.get(provider.provider_type, payload.model_name, provider.api_base_url)
    is_cached = cached_entry is not None and not cached_entry.is_expired()
    source = cached_entry.source if cached_entry else "static"

    return ModelReasoningCapabilitiesResponse(
        provider_type=provider.provider_type,
        model_name=payload.model_name,
        base_url=provider.api_base_url,
        supports_reasoning=capability_data.get("supports_reasoning", False),
        reasoning_capabilities_known=capability_data.get("reasoning_capabilities_known", False),
        reasoning_visibility=capability_data.get("reasoning_visibility", "hidden"),
        supports_thinking_summary_stream=capability_data.get(
            "supports_thinking_summary_stream", False
        ),
        supported_reasoning_efforts=capability_data.get("supported_reasoning_efforts", []),
        supports_thinking_toggle=capability_data.get("supports_thinking_toggle", False),
        request_controls_on=capability_data.get("request_controls_on", []),
        request_controls_off=capability_data.get("request_controls_off", []),
        reasoning_effort_values=capability_data.get("reasoning_effort_values", {}),
        response_formats=capability_data.get("response_formats", []),
        source=source,
        cached=is_cached,
        fetched_at=cached_entry.fetched_at if cached_entry else None,
    )


@router.post(
    "/{provider_id}/models/pull",
    response_model=ProviderModelPullResponse,
    dependencies=[Depends(require_permissions("providers:write"))],
)
def pull_provider_model(
    provider_id: uuid.UUID,
    payload: ProviderModelPullRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderModelPullResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    model_name = ProviderModelsService(db, ProviderRegistry(settings)).pull_model(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        model_name=payload.model_name,
        actor_user_id=auth.user_id,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to pull provider model.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return ProviderModelPullResponse(
        status="accepted", message=f"Model {model_name} pull requested."
    )


@router.post(
    "/oauth/openai/start",
    response_model=ProviderOAuthStartResponse,
    dependencies=[Depends(require_permissions("providers:oauth"))],
)
def start_openai_oauth(
    payload: ProviderOAuthStartRequest,
    request: Request,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderOAuthStartResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    if payload.provider_type != "openai":
        raise ApiError(
            code="PROVIDER_OAUTH_UNSUPPORTED",
            message="OAuth is only defined for OpenAI/Codex in this phase.",
            status_code=400,
        )
    client_host = request.client.host if request.client else ""
    try:
        is_loopback = ipaddress.ip_address(client_host).is_loopback
    except ValueError:
        is_loopback = False
    port = request.url.port
    if not is_loopback or request.url.scheme != "http" or port is None:
        raise ApiError(
            code="PROVIDER_OAUTH_UNSUPPORTED",
            message="ChatGPT sign-in can start only from the local Kinesis application.",
            status_code=400,
        )
    redirect_uri = f"http://127.0.0.1:{port}{settings.api_prefix}/providers/oauth/openai/callback"
    available, authorization_url, flow_id, message = ProviderOAuthService(db, settings).start(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        redirect_uri=redirect_uri,
        account_id=payload.account_id,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to initialize provider OAuth flow.",
        context={"tenant_id": str(auth.tenant_id), "provider_type": "openai"},
    )
    return ProviderOAuthStartResponse(
        available=available,
        authorization_url=authorization_url,
        flow_id=flow_id,
        message=message,
    )


@router.get("/oauth/openai/callback")
async def openai_oauth_callback(
    request: Request,
    code: str | None = OPTIONAL_CODE_QUERY,
    state: str | None = OPTIONAL_STATE_QUERY,
    client_id: str | None = Query(default=None, max_length=255),
    error: str | None = Query(default=None, max_length=128),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    client_host = request.client.host if request.client else ""
    try:
        is_loopback = ipaddress.ip_address(client_host).is_loopback
    except ValueError:
        is_loopback = False
    if not is_loopback or request.url.hostname != "127.0.0.1" or request.url.scheme != "http":
        raise ApiError(
            code="PROVIDER_OAUTH_UNSUPPORTED",
            message="The ChatGPT callback is accepted only by the local Kinesis backend.",
            status_code=403,
        )
    connected, _message = await ProviderOAuthService(db, settings).callback(
        code=code,
        state=state,
        callback_client_id=client_id,
        error=error,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to handle provider OAuth callback.",
        context={"provider_type": "openai"},
    )
    content = (
        "<!doctype html><html><head><meta charset='utf-8'><title>AverQel Kinesis</title></head>"
        "<body><main><h1>ChatGPT connected</h1><p>Return to AverQel Kinesis to choose a model.</p>"
        "</main></body></html>"
        if connected
        else "<!doctype html><html><head><meta charset='utf-8'><title>AverQel Kinesis</title></head>"
        "<body><main><h1>Sign-in incomplete</h1><p>Return to AverQel Kinesis and try again.</p>"
        "</main></body></html>"
    )
    return Response(content=content, media_type="text/html; charset=utf-8")


@router.get(
    "/oauth/openai/flows/{flow_id}",
    response_model=ProviderOAuthFlowStatusResponse,
    dependencies=[Depends(require_permissions("providers:oauth"))],
)
def openai_oauth_flow_status(
    flow_id: str,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderOAuthFlowStatusResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    result = ProviderOAuthService(db, settings).flow_status(
        flow_id=flow_id,
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
    )
    return ProviderOAuthFlowStatusResponse.model_validate(result)


@router.get(
    "/oauth/openai/status",
    response_model=ProviderOAuthStatusResponse,
    dependencies=[Depends(require_permissions("providers:oauth"))],
)
def openai_oauth_status(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProviderOAuthStatusResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    service = ProviderOAuthService(db, settings)
    available, message = service.status(tenant_id=auth.tenant_id)
    return ProviderOAuthStatusResponse(
        available=available,
        connected=service.connected(
            tenant_id=auth.tenant_id,
            actor_user_id=auth.user_id,
        ),
        provider_type="openai",
        message=message,
    )


@router.post(
    "/oauth/openai/accounts/{account_id}/disconnect",
    dependencies=[Depends(require_permissions("providers:oauth"))],
)
async def disconnect_openai_oauth_account(
    account_id: str,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    _enforce_tenant_scope(request_tenant_id, auth)
    revoked = await ProviderOAuthService(db, settings).disconnect(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.user_id,
        account_id=account_id,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to record OpenAI account disconnection.",
        context={"tenant_id": str(auth.tenant_id), "provider_type": "openai"},
    )
    return {"account_id": account_id, "revoked": revoked}


@router.post(
    "/{provider_id}/disconnect",
    response_model=ProviderDisconnectResponse,
    dependencies=[Depends(require_permissions("providers:write"))],
)
def disconnect_provider(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderDisconnectResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    count = ProviderManagementService(db).disconnect_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to disconnect provider.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return ProviderDisconnectResponse(provider_id=str(provider_id), revoked_secret_count=count)


@router.post(
    "/{provider_id}/refresh-token",
    dependencies=[Depends(require_permissions("providers:oauth"))],
)
def refresh_provider_token(
    provider_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderDisconnectResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    ProviderManagementService(db).get_provider(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        actor_user_id=auth.user_id,
    )
    raise ApiError(
        code="PROVIDER_OAUTH_UNSUPPORTED",
        message="Provider token refresh is not available until officially supported and implemented.",
        status_code=400,
    )


@router.post(
    "/{provider_id}/rotate-secret",
    response_model=ProviderDisconnectResponse,
    dependencies=[Depends(require_permissions("providers:write"))],
)
def rotate_provider_secret(
    provider_id: uuid.UUID,
    payload: ProviderRotateSecretRequest,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ProviderDisconnectResponse:
    _enforce_tenant_scope(request_tenant_id, auth)
    ProviderManagementService(db).rotate_secret(
        tenant_id=auth.tenant_id,
        provider_config_id=provider_id,
        secret_type=payload.secret_type,
        secret_value=payload.secret_value,
        actor_user_id=auth.user_id,
    )
    _commit_or_rollback(
        db=db,
        message="Failed to rotate provider secret.",
        context={"tenant_id": str(auth.tenant_id), "provider_id": str(provider_id)},
    )
    return ProviderDisconnectResponse(provider_id=str(provider_id), revoked_secret_count=0)
