from __future__ import annotations

from typing import Literal

from fastapi import Body, Depends

from .oauth import MCPTokenBypassRequest
from .shared import (
    UTC,
    Annotated,
    Any,
    AuthContext,
    BaseModel,
    ComposioConfigurationError,
    ComposioService,
    ConnectorSecretCrypto,
    Field,
    HTTPException,
    MCPActionResponse,
    MCPConnectionCreateResponse,
    MCPConnectionOverrideRead,
    MCPConnectionOverrideUpdate,
    MCPConnectionPolicyRead,
    MCPConnectionPolicyUpdate,
    MCPConnectionRead,
    MCPEndpointRejectedError,
    MCPMarketplaceConnectRequest,
    MCPOAuthToken,
    MCPRegistryEntry,
    MCPScopedConnectionListRead,
    MCPServer,
    MCPServerOAuthService,
    MCPServerUpdate,
    MCPToolCatalogRead,
    MCPToolPolicyUpdate,
    MCPToolRead,
    Request,
    Response,
    Session,
    StorageQuotaService,
    _apply_policy_update,
    _connection_payload,
    _get_policy,
    _marketplace_auth_type,
    _marketplace_connectability,
    _owned_server,
    _publish_mcp_event,
    _scope_owner,
    _scoped_connections,
    _start_composio_connection,
    _tool_mode,
    _tool_payload,
    anyio,
    build_mcp_server_runtime,
    composio_toolkit_for_entry,
    datetime,
    get_auth_context,
    get_db,
    get_settings,
    json,
    logger,
    refresh_server_catalog,
    router,
    select,
    set_db_tenant_context,
    status,
    stdio_launch_details,
    text,
    uuid,
    validate_remote_endpoint,
)  # noqa: F401


@router.get("/servers", response_model=list[MCPConnectionRead])
def list_servers(session: Session = Depends(get_db), auth: AuthContext = Depends(get_auth_context)):
    set_db_tenant_context(session, auth.tenant_id)
    servers = list(
        session.execute(
            select(MCPServer)
            .where(
                MCPServer.tenant_id == auth.tenant_id,
                MCPServer.user_id == auth.user_id,
            )
            .order_by(MCPServer.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [_connection_payload(session, server) for server in servers]


@router.get("/servers/{server_id}", response_model=MCPConnectionRead)
def get_server(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    return _connection_payload(session, _owned_server(session, auth, server_id))


@router.patch("/servers/{server_id}", response_model=MCPConnectionRead)
def update_server(
    server_id: uuid.UUID,
    payload: MCPServerUpdate,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    server = _owned_server(session, auth, server_id)
    if payload.enabled is not None:
        server.enabled = payload.enabled
    session.add(server)
    session.commit()
    set_db_tenant_context(session, auth.tenant_id)
    session.refresh(server)
    _publish_mcp_event(auth, "mcp.server.updated", server.id)
    return _connection_payload(session, server)


@router.post("/servers/{server_id}/toggle", response_model=MCPConnectionRead)
def toggle_server(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    server = _owned_server(session, auth, server_id)
    server.enabled = not bool(server.enabled)
    session.add(server)
    session.commit()
    set_db_tenant_context(session, auth.tenant_id)
    session.refresh(server)
    _publish_mcp_event(auth, "mcp.server.updated", server.id)
    return _connection_payload(session, server)


@router.get("/servers/{server_id}/policy", response_model=MCPConnectionPolicyRead)
def get_server_policy(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    server = _owned_server(session, auth, server_id)
    policy = _get_policy(session, server, create=True)
    session.commit()
    # Tenant context is transaction-local; restore it before refreshing or
    # serializing ORM state after the commit.
    set_db_tenant_context(session, auth.tenant_id)
    session.refresh(policy)
    return policy


@router.put("/servers/{server_id}/policy", response_model=MCPConnectionPolicyRead)
def update_server_policy(
    server_id: uuid.UUID,
    payload: MCPConnectionPolicyUpdate,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    server = _owned_server(session, auth, server_id)
    policy = _get_policy(session, server, create=True)
    _apply_policy_update(policy, payload)
    session.commit()
    set_db_tenant_context(session, auth.tenant_id)
    session.refresh(policy)
    return policy


@router.get("/servers/{server_id}/tools", response_model=MCPToolCatalogRead)
def list_server_tools(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    server = _owned_server(session, auth, server_id)
    policy = _get_policy(session, server, create=False)
    config = server.config if isinstance(server.config, dict) else {}
    cached_tools = (
        config.get("mcp_tools_cache") if isinstance(config.get("mcp_tools_cache"), list) else []
    )
    tools = [
        _tool_payload(server, str(item["name"]), _tool_mode(policy, str(item["name"])))
        for item in cached_tools
        if isinstance(item, dict) and str(item.get("name") or "").strip()
    ]
    return MCPToolCatalogRead(
        server_id=server.id,
        catalog_revision=int(server.catalog_revision or 0),
        tools=tools,
    )


@router.put("/servers/{server_id}/tools/{tool_name}/policy", response_model=MCPToolRead)
def update_server_tool_policy(
    server_id: uuid.UUID,
    tool_name: str,
    payload: MCPToolPolicyUpdate,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    server = _owned_server(session, auth, server_id)
    normalized_tool_name = tool_name.strip()
    if not normalized_tool_name or len(normalized_tool_name) > 240:
        raise HTTPException(status_code=422, detail="Invalid MCP tool name")
    config = server.config if isinstance(server.config, dict) else {}
    cached_tools = (
        config.get("mcp_tools_cache") if isinstance(config.get("mcp_tools_cache"), list) else []
    )
    known_tools = {
        str(item.get("name"))
        for item in cached_tools
        if isinstance(item, dict) and str(item.get("name") or "").strip()
    }
    if normalized_tool_name not in known_tools:
        raise HTTPException(
            status_code=404, detail="MCP tool is not present in the current catalog"
        )
    policy = _get_policy(session, server, create=True)
    modes = dict(policy.tool_modes or {})
    modes[normalized_tool_name] = payload.mode
    policy.tool_modes = modes
    policy.updated_at = datetime.now(UTC)
    session.commit()
    set_db_tenant_context(session, auth.tenant_id)
    return _tool_payload(server, normalized_tool_name, payload.mode)


def _set_scoped_connection(
    session: Session,
    auth: AuthContext,
    *,
    scope: Literal["deepspace", "conversation"],
    scope_id: uuid.UUID,
    server_id: uuid.UUID,
    payload: MCPConnectionOverrideUpdate,
) -> MCPConnectionOverrideRead:
    _scope_owner(session, auth, scope, scope_id)
    server = _owned_server(session, auth, server_id)
    policy = _get_policy(session, server, create=True)
    key = str(scope_id)
    if scope == "deepspace":
        overrides = dict(policy.deepspace_overrides or {})
        overrides[key] = payload.enabled
        policy.deepspace_overrides = overrides
    else:
        overrides = dict(policy.conversation_overrides or {})
        overrides[key] = payload.enabled
        policy.conversation_overrides = overrides
    policy.updated_at = datetime.now(UTC)
    session.commit()
    return MCPConnectionOverrideRead(
        scope=scope,
        scope_id=scope_id,
        server_id=server.id,
        enabled=payload.enabled,
    )


@router.get("/deepspaces/{deepspace_id}/connections", response_model=MCPScopedConnectionListRead)
def list_deepspace_connections(
    deepspace_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    return _scoped_connections(session, auth, scope="deepspace", scope_id=deepspace_id)


@router.put(
    "/deepspaces/{deepspace_id}/connections/{server_id}",
    response_model=MCPConnectionOverrideRead,
)
def update_deepspace_connection(
    deepspace_id: uuid.UUID,
    server_id: uuid.UUID,
    payload: MCPConnectionOverrideUpdate,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    return _set_scoped_connection(
        session,
        auth,
        scope="deepspace",
        scope_id=deepspace_id,
        server_id=server_id,
        payload=payload,
    )


@router.get(
    "/conversations/{conversation_id}/connections",
    response_model=MCPScopedConnectionListRead,
)
def list_conversation_connections(
    conversation_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    return _scoped_connections(session, auth, scope="conversation", scope_id=conversation_id)


@router.put(
    "/conversations/{conversation_id}/connections/{server_id}",
    response_model=MCPConnectionOverrideRead,
)
def update_conversation_connection(
    conversation_id: uuid.UUID,
    server_id: uuid.UUID,
    payload: MCPConnectionOverrideUpdate,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    return _set_scoped_connection(
        session,
        auth,
        scope="conversation",
        scope_id=conversation_id,
        server_id=server_id,
        payload=payload,
    )


@router.post(
    "/marketplace/{entry_id}/connect",
    response_model=MCPConnectionCreateResponse,
    status_code=201,
)
def connect_marketplace_entry(
    entry_id: uuid.UUID,
    request: Request,
    payload: Annotated[MCPMarketplaceConnectRequest | None, Body()] = None,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    """Create a tenant connection only from a trusted marketplace entry."""
    set_db_tenant_context(session, auth.tenant_id)
    entry = session.get(MCPRegistryEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="MCP marketplace entry not found")
    if entry.trust_status != "approved":
        raise HTTPException(
            status_code=403, detail="Only AverQel-approved MCP entries can be connected"
        )
    is_stdio = entry.transport == "stdio"
    if not entry.remote_url and not is_stdio:
        raise HTTPException(
            status_code=409, detail="This MCP entry does not publish a remote endpoint"
        )
    connectable, connectability_reason = _marketplace_connectability(entry)
    if not connectable:
        raise HTTPException(
            status_code=409,
            detail=connectability_reason or "This MCP entry is not ready to connect",
        )
    composio_toolkit = composio_toolkit_for_entry(entry)
    if composio_toolkit is not None:
        # Composio apps never dial the catalog URL. Composio hosts the endpoint
        # and owns provider authorization for the connected account.
        try:
            server, authorization_url = _start_composio_connection(
                session, auth, toolkit_slug=composio_toolkit, request=request
            )
        except ComposioConfigurationError as exc:
            raise _composio_error(exc) from exc
        set_db_tenant_context(session, auth.tenant_id)
        result = MCPConnectionCreateResponse(server=_connection_payload(session, server))
        result.authorization_url = authorization_url
        return result
    if is_stdio:
        launch = stdio_launch_details(entry)
        if launch is None:
            raise HTTPException(
                status_code=409, detail="This local MCP provider has invalid launch metadata."
            )
        if payload is None or not payload.confirm_local_launch:
            raise HTTPException(
                status_code=428,
                detail=(
                    "Connecting this local MCP server requires confirming its launch command "
                    "and desktop-account permissions."
                ),
            )
        endpoint = "stdio://local"
        auth_type = "anonymous"
        oauth_mode = "none"
        command = launch["command"]
        args = launch["args"]
    else:
        try:
            endpoint = validate_remote_endpoint(entry.remote_url)
        except MCPEndpointRejectedError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        auth_type = _marketplace_auth_type(entry)
        if auth_type not in {"anonymous", "oauth"}:
            raise HTTPException(
                status_code=409,
                detail="This MCP entry is not ready for a supported connection",
            )
        oauth_mode = "mcp_oauth" if auth_type == "oauth" else "none"
        command = None
        args = []

    config = {
        "server_url": endpoint,
        "oauth_mode": oauth_mode,
        "auth_type": auth_type,
        "registry_entry_id": str(entry.id),
        "provider_slug": entry.provider_slug,
        "vendor_slug": entry.provider_slug,
        "source": entry.source,
        "categories": entry.categories or [],
    }
    if command:
        config["command"] = command
        config["args"] = args

    # Populate previewed tool names so tools are immediately known
    pkg_meta = entry.package_metadata or {}
    declared = [
        str(t["name"]) for t in (pkg_meta.get("tools") or []) if isinstance(t, dict) and "name" in t
    ]
    if declared and not is_stdio:
        config["mcp_tools"] = declared
        config["mcp_catalog_tool_count"] = len(declared)
    server_is_new = True
    if is_stdio:
        # Serialize concurrent Connect clicks for one tenant/user/catalog item.
        # This avoids duplicate local server rows without changing the schema.
        session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
            {"lock_key": f"mcp-connect:{auth.tenant_id}:{auth.user_id}:{entry.id}"},
        )
        server = session.execute(
            select(MCPServer).where(
                MCPServer.tenant_id == auth.tenant_id,
                MCPServer.user_id == auth.user_id,
                MCPServer.registry_entry_id == entry.id,
                MCPServer.transport == "stdio",
            )
        ).scalar_one_or_none()
        if server is not None and server.status == "connected" and server.enabled:
            return MCPConnectionCreateResponse(server=_connection_payload(session, server))
        if server is None:
            server = MCPServer(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                registry_entry_id=entry.id,
                provider_slug=entry.provider_slug,
                name=entry.display_name,
                transport="stdio",
                config=config,
                account_identity={"display_name": "Local Account", "email": "local@machine"},
                catalog_revision=0,
                enabled=True,
                status="connecting",
            )
        else:
            # A fresh explicit Connect click retries a failed or still-pending
            # startup. The worker's advisory lock prevents duplicate active
            # launches; no second connection row is created.
            server_is_new = False
            server.name = entry.display_name
            server.provider_slug = entry.provider_slug
            server.config = config
            server.enabled = True
            server.status = "connecting"
            server.last_error = None
            server.catalog_revision = 0
            server.updated_at = datetime.now(UTC)
    else:
        server = MCPServer(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            registry_entry_id=entry.id,
            provider_slug=entry.provider_slug,
            name=entry.display_name,
            transport="streamable_http",
            config=config,
            account_identity={},
            catalog_revision=0,
            enabled=True,
            status="needs_auth" if auth_type == "oauth" else "connected",
        )
    if server_is_new:
        StorageQuotaService(session).ensure_capacity(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            additional_bytes=StorageQuotaService.estimate_bytes(
                server.name,
                server.transport,
                server.config,
                server.account_identity,
            ),
        )
    session.add(server)
    session.flush()
    _get_policy(session, server, create=True)
    session.commit()
    set_db_tenant_context(session, auth.tenant_id)
    session.refresh(server)
    result = MCPConnectionCreateResponse(
        server=_connection_payload(session, server),
    )
    if oauth_mode == "none":
        try:
            refresh_server_catalog.delay(str(server.id), str(auth.tenant_id))
        except Exception as exc:  # noqa: BLE001
            if is_stdio:
                # In the standalone app Celery can execute eagerly and
                # propagate a real startup exception from the worker. Preserve
                # that verified failure state instead of reporting it as a
                # queue outage; the chat client can then show a retry action.
                set_db_tenant_context(session, auth.tenant_id)
                session.refresh(server)
                if server.status == "failed":
                    _publish_mcp_event(auth, "mcp.server.status_changed", server.id)
                    logger.warning(
                        "Local MCP startup failed during eager catalog refresh for %s",
                        server.id,
                    )
                    return MCPConnectionCreateResponse(server=_connection_payload(session, server))
                server.status = "failed"
                server.last_error = "MCP startup could not be scheduled"
                server.enabled = False
                session.commit()
                set_db_tenant_context(session, auth.tenant_id)
                session.refresh(server)
                _publish_mcp_event(auth, "mcp.server.status_changed", server.id)
                logger.warning("MCP catalog refresh could not be queued for %s", server.id)
                raise HTTPException(
                    status_code=503,
                    detail="The local MCP server could not be started because its worker is unavailable.",
                ) from exc
            logger.warning("MCP catalog refresh could not be queued for %s", server.id)
        else:
            if is_stdio:
                # Celery may run eagerly in the standalone desktop app. Reload
                # after dispatch so a completed local handshake is not returned
                # as a stale `connecting` response.
                set_db_tenant_context(session, auth.tenant_id)
                session.refresh(server)
                _publish_mcp_event(auth, "mcp.server.status_changed", server.id)
    else:
        try:
            result.authorization_url = MCPServerOAuthService(session, get_settings()).start(
                server=server,
                user_id=auth.user_id,
            )
        except Exception:  # noqa: BLE001
            logger.info(
                "Standard OAuth setup not available for %s; directing to direct token or manual connect",
                server.id,
            )
            server.status = "needs_auth"
            server.last_error = None
            session.commit()
            set_db_tenant_context(session, auth.tenant_id)
            result.setup_required = True
    # OAuth setup writes its transaction and lifecycle event in one or more
    # commits.  ``set_config(..., true)`` is transaction-local, so every
    # commit clears the RLS tenant context.  Rebind it before serializing the
    # response; otherwise the policy query is evaluated with an empty UUID and
    # PostgreSQL returns ``invalid input syntax for type uuid: \"\"``.
    set_db_tenant_context(session, auth.tenant_id)
    result.server = _connection_payload(session, server)
    return result


@router.post("/servers/{server_id}/refresh", response_model=MCPActionResponse)
def refresh_server(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    set_db_tenant_context(session, auth.tenant_id)
    server = session.execute(
        select(MCPServer).where(
            MCPServer.id == server_id,
            MCPServer.tenant_id == auth.tenant_id,
            MCPServer.user_id == auth.user_id,
        )
    ).scalar_one_or_none()
    if server is None:
        raise HTTPException(status_code=404, detail="MCP server not found")
    refresh_server_catalog.delay(str(server.id), str(auth.tenant_id))
    _publish_mcp_event(auth, "mcp.catalog.refresh.requested", server.id)
    return MCPActionResponse(status="scheduled", server_id=server.id)


@router.delete("/servers/{server_id}", status_code=status.HTTP_204_NO_CONTENT)
def uninstall_server(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> Response:
    """Disconnect and permanently remove a tenant/user-owned MCP server."""
    set_db_tenant_context(session, auth.tenant_id)
    server = session.execute(
        select(MCPServer).where(
            MCPServer.id == server_id,
            MCPServer.tenant_id == auth.tenant_id,
            MCPServer.user_id == auth.user_id,
        )
    ).scalar_one_or_none()
    if server is None:
        raise HTTPException(status_code=404, detail="MCP server not found")
    session.delete(server)
    session.commit()
    _publish_mcp_event(auth, "mcp.server.deleted", server_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/servers/{server_id}/token", response_model=MCPConnectionRead)
def save_direct_token(
    server_id: uuid.UUID,
    payload: MCPTokenBypassRequest,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    """Direct Token Bypass: connect immediately with an API key or Personal Access Token."""
    set_db_tenant_context(session, auth.tenant_id)
    server = session.execute(
        select(MCPServer).where(
            MCPServer.id == server_id,
            MCPServer.tenant_id == auth.tenant_id,
            MCPServer.user_id == auth.user_id,
        )
    ).scalar_one_or_none()
    if server is None:
        raise HTTPException(status_code=404, detail="MCP server not found")

    token_str = payload.token.strip()
    if not token_str:
        raise HTTPException(status_code=422, detail="Token cannot be empty")

    crypto = ConnectorSecretCrypto(get_settings())
    token_payload = {
        "access_token": token_str,
        "token": token_str,
        "token_type": payload.token_type or "Bearer",
        "provider_slug": server.provider_slug,
    }
    encrypted = crypto.encrypt(
        json.dumps(token_payload, separators=(",", ":")),
        aad=str(server.tenant_id).encode(),
    )

    record = (
        session.query(MCPOAuthToken)
        .filter(
            MCPOAuthToken.server_id == server.id,
            MCPOAuthToken.tenant_id == server.tenant_id,
            MCPOAuthToken.user_id == server.user_id,
        )
        .one_or_none()
    )
    if record is None:
        record = MCPOAuthToken(
            tenant_id=server.tenant_id,
            user_id=server.user_id,
            server_id=server.id,
            registry_entry_id=server.registry_entry_id,
            provider_slug=server.provider_slug,
            secret_ciphertext=encrypted.ciphertext,
            secret_nonce=encrypted.nonce,
            secret_kid=encrypted.kid,
            expires_at=None,
            granted_scopes=[],
        )
        StorageQuotaService(session).ensure_capacity(
            tenant_id=server.tenant_id,
            user_id=server.user_id,
            additional_bytes=StorageQuotaService.estimate_bytes(
                record.secret_ciphertext,
                record.secret_nonce,
                record.secret_kid,
                record.granted_scopes,
            ),
        )
        session.add(record)
    else:
        record.secret_ciphertext = encrypted.ciphertext
        record.secret_nonce = encrypted.nonce
        record.secret_kid = encrypted.kid
        record.expires_at = None

    # Update server status to connected and clear errors
    server.status = "connected"
    server.enabled = True
    server.last_error = None
    account_email = payload.account_email or f"token@{server.provider_slug or 'direct'}"
    account_name = payload.account_name or f"Direct Token ({server.name})"
    server.account_identity = {
        "email": account_email,
        "display_name": account_name,
    }
    session.commit()
    set_db_tenant_context(session, auth.tenant_id)
    session.refresh(server)

    try:
        refresh_server_catalog.delay(str(server.id), str(server.tenant_id))
    except Exception:
        pass

    _publish_mcp_event(auth, "mcp.server.token_saved", server.id)


class MCPCustomServerCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    server_url: str = Field(...)
    transport: str = Field(default="streamable_http")
    auth_token: str | None = None
    auth_header: str = "Authorization"
    headers: dict[str, str] = Field(default_factory=dict)
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    confirm_local_launch: bool = False
    description: str | None = None
    categories: list[str] = Field(default_factory=lambda: ["Custom", "Remote"])


@router.post("/servers/custom", response_model=MCPConnectionRead, status_code=201)
def create_custom_server(
    payload: MCPCustomServerCreateRequest,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    """Add any custom or remote MCP server with endpoint URL, transport, and credentials."""
    set_db_tenant_context(session, auth.tenant_id)
    name = payload.name.strip()
    transport = payload.transport.strip().lower()
    if transport not in {"streamable_http", "sse", "stdio"}:
        raise HTTPException(
            status_code=422,
            detail="Transport must be streamable_http, sse, or stdio",
        )

    is_stdio = transport == "stdio"
    if is_stdio:
        if not payload.confirm_local_launch:
            raise HTTPException(
                status_code=428,
                detail=(
                    "Adding this local MCP server requires confirming its command "
                    "and desktop-account permissions."
                ),
            )
        server_url = "stdio://local"
        raw_cmd = (payload.command or "npx").strip()
        if not raw_cmd or len(raw_cmd) > 512 or "\x00" in raw_cmd:
            raise HTTPException(status_code=422, detail="Local MCP command is invalid.")
        parts = raw_cmd.split()
        if len(parts) > 1:
            command = parts[0]
            extra_args = parts[1:]
        else:
            command = raw_cmd
            extra_args = []
        requested_args = [str(a).strip() for a in payload.args if str(a).strip()]
        if len(requested_args) + len(extra_args) > 128 or any(
            len(item) > 4096 or "\x00" in item for item in [*extra_args, *requested_args]
        ):
            raise HTTPException(status_code=422, detail="Local MCP arguments are invalid.")
        args = extra_args + requested_args
    else:
        server_url = payload.server_url.strip()
        if not server_url.startswith(("http://", "https://")):
            raise HTTPException(
                status_code=422,
                detail="Remote server URL must start with http:// or https://",
            )
        command = None
        args = []

    unique_slug = f"custom-{uuid.uuid4().hex[:8]}"
    token_str = (payload.auth_token or "").strip() or None

    config: dict[str, Any] = {
        "server_url": server_url,
        "transport": transport,
        "oauth_mode": "none",
        "auth_type": "bearer" if token_str else "anonymous",
        "provider_slug": unique_slug,
        "vendor_slug": unique_slug,
        "source": "custom-remote",
        "categories": payload.categories or ["Custom", "Remote"],
        "description": payload.description or f"Custom {transport.upper()} MCP server.",
        "mcp_tools": [],
        "mcp_tools_cache": [],
        "mcp_catalog_tool_count": 0,
    }
    if command:
        config["command"] = command
        config["args"] = args

    if payload.headers:
        config["headers"] = {
            str(k).strip(): str(v).strip()
            for k, v in payload.headers.items()
            if str(k).strip() and str(v).strip()
        }

    if token_str and payload.auth_header != "Authorization":
        config["api_key"] = token_str
        config["api_key_header"] = payload.auth_header

    server = MCPServer(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        provider_slug=unique_slug,
        name=name,
        transport=transport,
        config=config,
        account_identity={
            "display_name": name,
            "email": "token@remote" if token_str else "custom@remote",
        },
        catalog_revision=0,
        enabled=True,
        status="connecting" if is_stdio else "connected",
    )
    StorageQuotaService(session).ensure_capacity(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        additional_bytes=StorageQuotaService.estimate_bytes(
            server.name,
            server.transport,
            server.config,
            server.account_identity,
        ),
    )
    session.add(server)
    session.flush()

    if token_str:
        crypto = ConnectorSecretCrypto(get_settings())
        token_payload = {
            "access_token": token_str,
            "token": token_str,
            "token_type": "Bearer",
            "provider_slug": unique_slug,
        }
        encrypted = crypto.encrypt(
            json.dumps(token_payload, separators=(",", ":")),
            aad=str(server.tenant_id).encode(),
        )
        tok_record = MCPOAuthToken(
            tenant_id=server.tenant_id,
            user_id=server.user_id,
            server_id=server.id,
            provider_slug=unique_slug,
            secret_ciphertext=encrypted.ciphertext,
            secret_nonce=encrypted.nonce,
            secret_kid=encrypted.kid,
            expires_at=None,
            granted_scopes=[],
        )
        session.add(tok_record)

    _get_policy(session, server, create=True)
    session.commit()
    set_db_tenant_context(session, auth.tenant_id)
    session.refresh(server)

    if is_stdio:
        # The worker owns readiness: an accepted connection is not usable
        # until the local process starts and returns its live catalog.
        try:
            refresh_server_catalog.delay(str(server.id), str(auth.tenant_id))
        except Exception as exc:  # noqa: BLE001
            set_db_tenant_context(session, auth.tenant_id)
            session.refresh(server)
            if server.status == "failed":
                _publish_mcp_event(auth, "mcp.server.status_changed", server.id)
                logger.warning(
                    "Custom local MCP startup failed during eager catalog refresh for %s",
                    server.id,
                )
                return _connection_payload(session, server)
            server.status = "failed"
            server.enabled = False
            server.last_error = "MCP startup could not be scheduled"
            session.commit()
            set_db_tenant_context(session, auth.tenant_id)
            session.refresh(server)
            _publish_mcp_event(auth, "mcp.server.status_changed", server.id)
            logger.warning("Custom MCP catalog refresh could not be queued for %s", server.id)
            raise HTTPException(
                status_code=503,
                detail="The MCP server could not be started because its worker is unavailable.",
            ) from exc
        set_db_tenant_context(session, auth.tenant_id)
        session.refresh(server)
        _publish_mcp_event(auth, "mcp.server.status_changed", server.id)
    else:
        # Preserve the existing remote HTTP/SSE readiness path. This change is
        # specific to local process launches.
        try:
            runtime = build_mcp_server_runtime(db=session, settings=get_settings(), server=server)
            if runtime is not None:

                async def _fetch() -> list[dict[str, Any]]:
                    async with runtime.session() as mcp_session:
                        result = await mcp_session.list_tools()
                        return [
                            {
                                "name": tool.name,
                                "description": getattr(tool, "description", "") or "",
                                "inputSchema": getattr(tool, "inputSchema", None)
                                or {"type": "object", "properties": {}},
                            }
                            for tool in (result.tools or [])
                        ]

                discovered_tools = anyio.run(_fetch)
                if discovered_tools:
                    server.config = {
                        **server.config,
                        "mcp_tools": [tool["name"] for tool in discovered_tools],
                        "mcp_tools_cache": discovered_tools,
                        "mcp_catalog_tool_count": len(discovered_tools),
                        "mcp_catalog_last_sync_at": datetime.now(UTC).isoformat(),
                    }
                    server.catalog_revision = 1
                    server.status = "connected"
                    session.add(server)
                    session.commit()
                    session.refresh(server)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Initial custom remote MCP tool discovery deferred or failed: %s", exc)
        _publish_mcp_event(auth, "mcp.server.created", server.id)
    return _connection_payload(session, server)


class MCPComposioSettingsPayload(BaseModel):
    api_key: str


def _composio_service(session: Session) -> ComposioService:
    """Return the Composio broker bound to this request's session."""
    return ComposioService(session, get_settings())


def _composio_error(exc: ComposioConfigurationError) -> HTTPException:
    """Map a broker failure to the client-facing HTTP error."""
    return HTTPException(status_code=400, detail=str(exc))


def _masked_composio_key(key: str) -> str:
    """Return a display-only rendering of a saved Composio API key."""
    return key[:4] + "••••••••" + key[-4:] if len(key) >= 8 else "••••••••"
