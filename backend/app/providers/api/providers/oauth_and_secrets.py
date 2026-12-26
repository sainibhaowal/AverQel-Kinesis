from __future__ import annotations

from fastapi import Depends, Query

from .shared import (
    OPTIONAL_CODE_QUERY,
    OPTIONAL_STATE_QUERY,
    Any,
    ApiError,
    AuthContext,
    ModelReasoningCapabilitiesRequest,
    ModelReasoningCapabilitiesResponse,
    ProviderConfig,
    ProviderDisconnectResponse,
    ProviderManagementService,
    ProviderModelPullRequest,
    ProviderModelPullResponse,
    ProviderModelsService,
    ProviderOAuthFlowStatusResponse,
    ProviderOAuthService,
    ProviderOAuthStartRequest,
    ProviderOAuthStartResponse,
    ProviderOAuthStatusResponse,
    ProviderRegistry,
    ProviderRotateSecretRequest,
    Request,
    Response,
    Session,
    Settings,
    _commit_or_rollback,
    _enforce_tenant_scope,
    get_auth_context,
    get_db,
    get_settings,
    ipaddress,
    logger,
    require_permissions,
    require_request_tenant_id,
    router,
    uuid,
)  # noqa: F401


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

    from app.providers.services.capabilities.reasoning_cache import (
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
        from app.providers.services.capabilities.reasoning_capabilities import (
            reasoning_capabilities,
        )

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
