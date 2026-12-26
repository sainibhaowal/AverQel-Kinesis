from __future__ import annotations

from typing import Literal

from fastapi import Depends, Query

from .shared import (
    OPTIONAL_WORKSPACE_QUERY,
    Any,
    ApiError,
    AuthContext,
    BaseModel,
    CodexChatGPTOAuthError,
    CodexCliRuntimeError,
    OperationalError,
    ProviderAssignmentCreateRequest,
    ProviderAssignmentListResponse,
    ProviderAssignmentResponse,
    ProviderAssignmentUpdateRequest,
    ProviderCatalogEntry,
    ProviderCatalogResponse,
    ProviderConfig,
    ProviderConfigCreateRequest,
    ProviderConfigListResponse,
    ProviderConfigResponse,
    ProviderConfigUpdateRequest,
    ProviderDeleteResponse,
    ProviderHealthResponse,
    ProviderHealthService,
    ProviderManagementService,
    ProviderModelListResponse,
    ProviderModelPreviewRequest,
    ProviderModelResponse,
    ProviderModelsService,
    ProviderRequestError,
    ProviderTestResponse,
    Response,
    Session,
    Settings,
    _active_chat_model_for_provider,
    _assignment_response,
    _commit_or_rollback,
    _enforce_tenant_scope,
    _health_response,
    _is_database_lock_timeout,
    _provider_config_response,
    _provider_model_responses,
    _ProviderModelContext,
    add_user_notification,
    codex_chatgpt_oauth_runtime,
    codex_cli_runtime,
    get_auth_context,
    get_db,
    get_settings,
    local_codex_cli_backend_enabled,
    logger,
    managed_db_session,
    merge_reasoning_capabilities,
    notify_platform_admins,
    provider_model_listing_enabled,
    provider_request_error_to_api_error,
    require_permissions,
    require_request_tenant_id,
    resolve_verified_context_window,
    router,
    uuid,
)  # noqa: F401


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
    selections = _prov_facade().ProviderSelectionService(db, settings)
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
    registry = _prov_facade().ProviderRegistry(settings)
    _prov_facade().acquire_model_discovery_slot("preview")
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
        _prov_facade().release_model_discovery_slot()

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
    row = ProviderModelsService(db, _prov_facade().ProviderRegistry(settings)).test_provider(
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
    service = ProviderHealthService(db, _prov_facade().ProviderRegistry(settings))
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
    models_service = ProviderModelsService(db, _prov_facade().ProviderRegistry(settings))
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
    models_service = ProviderModelsService(db, _prov_facade().ProviderRegistry(settings))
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


def _prov_facade() -> Any:
    from app.providers.api import providers as _m

    return _m
