from __future__ import annotations

from fastapi import Depends

from .servers import (
    MCPComposioSettingsPayload,
    _composio_error,
    _composio_service,
    _masked_composio_key,
)
from .shared import (
    AuthContext,
    ComposioConfigurationError,
    HTTPException,
    MCPComposioAuthCompleteRead,
    MCPComposioAuthCompleteRequest,
    MCPComposioToolkitPageRead,
    MCPComposioToolkitRead,
    MCPConnectionCreateResponse,
    MCPServer,
    Request,
    Session,
    _connection_payload,
    _start_composio_connection,
    composio_toolkit_slug,
    delete_composio_api_key,
    get_auth_context,
    get_db,
    get_settings,
    logger,
    refresh_server_catalog,
    resolve_composio_api_key,
    router,
    save_composio_api_key,
    select,
    set_db_tenant_context,
    status,
    uuid,
)  # noqa: F401


@router.get("/composio/status")
def composio_status():
    """Return whether a Composio API key is available to this deployment."""
    return {"configured": resolve_composio_api_key(get_settings()) is not None}


@router.get("/composio/settings")
def get_composio_settings():
    """Return whether Composio is configured and a masked key representation."""
    key = resolve_composio_api_key(get_settings())
    if key:
        return {"configured": True, "masked_key": _masked_composio_key(key)}
    return {"configured": False, "masked_key": None}


@router.post("/composio/settings")
def save_composio_settings(payload: MCPComposioSettingsPayload):
    """Encrypt and save the Composio API key locally (never plaintext or localStorage)."""
    key = payload.api_key.strip()
    if not key:
        raise HTTPException(status_code=400, detail="API key cannot be empty")
    try:
        save_composio_api_key(key, get_settings())
    except (OSError, ComposioConfigurationError, Exception) as exc:
        raise HTTPException(
            status_code=500, detail="The Composio API key could not be encrypted and saved"
        ) from exc
    return {"status": "saved", "configured": True, "masked_key": _masked_composio_key(key)}


@router.delete("/composio/settings")
def delete_composio_settings():
    """Delete the locally saved encrypted Composio API key."""
    try:
        delete_composio_api_key()
    except OSError as exc:
        raise HTTPException(
            status_code=500, detail="The Composio API key could not be removed"
        ) from exc
    return {"status": "deleted", "configured": False, "masked_key": None}


@router.get("/composio/toolkits", response_model=MCPComposioToolkitPageRead)
def composio_toolkits(
    limit: int = 24,
    cursor: str | None = None,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    """List the Composio apps this deployment can connect."""
    set_db_tenant_context(session, auth.tenant_id)
    try:
        page = _composio_service(session).list_toolkits(limit=limit, cursor=cursor)
    except ComposioConfigurationError as exc:
        raise _composio_error(exc) from exc
    return MCPComposioToolkitPageRead(
        items=[
            MCPComposioToolkitRead(
                slug=str(item["slug"]),
                name=str(item["name"]),
                description=item["description"] or None,
                logo_url=item["logo"],
                categories=list(item["categories"]),
                tool_count=int(item["tools_count"]),
                trigger_count=int(item["triggers_count"]),
                requires_authorization=not item["no_auth"],
            )
            for item in page["items"]
        ],
        next_cursor=page["next_cursor"],
    )


@router.post(
    "/composio/toolkits/{toolkit_slug}/connect",
    response_model=MCPConnectionCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def connect_composio_toolkit(
    toolkit_slug: str,
    request: Request,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    """Start the Composio authorization for one toolkit and return its link."""
    set_db_tenant_context(session, auth.tenant_id)
    try:
        server, authorization_url = _start_composio_connection(
            session, auth, toolkit_slug=toolkit_slug, request=request
        )
    except ComposioConfigurationError as exc:
        raise _composio_error(exc) from exc
    result = MCPConnectionCreateResponse(server=_connection_payload(session, server))
    result.authorization_url = authorization_url
    return result


@router.post("/composio/oauth/complete", response_model=MCPComposioAuthCompleteRead)
def complete_composio_oauth(
    payload: MCPComposioAuthCompleteRequest,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    """Verify a Composio redirect against the connection this user started."""
    set_db_tenant_context(session, auth.tenant_id)
    try:
        server = _composio_service(session).complete_auth(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            toolkit_slug=payload.toolkit_slug,
            connected_account_id=payload.connected_account_id,
            status=payload.status,
        )
    except ComposioConfigurationError as exc:
        raise _composio_error(exc) from exc
    set_db_tenant_context(session, auth.tenant_id)
    if server.status == "connecting":
        try:
            refresh_server_catalog.delay(str(server.id), str(server.tenant_id))
        except Exception:  # noqa: BLE001
            logger.warning("Composio MCP catalog refresh could not be queued for %s", server.id)
        return MCPComposioAuthCompleteRead(status="connecting", server_id=server.id)
    return MCPComposioAuthCompleteRead(status="failed", server_id=server.id)


@router.post("/servers/{server_id}/composio/connect", response_model=MCPConnectionCreateResponse)
def start_composio_connect(
    server_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
):
    """Re-run the Composio authorization for one already-created app."""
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
    toolkit_slug = composio_toolkit_slug(server.provider_slug)
    if toolkit_slug is None:
        raise HTTPException(
            status_code=409, detail="This MCP server is not a Composio-brokered app"
        )
    try:
        server, authorization_url = _start_composio_connection(
            session, auth, toolkit_slug=toolkit_slug, request=request
        )
    except ComposioConfigurationError as exc:
        raise _composio_error(exc) from exc
    result = MCPConnectionCreateResponse(server=_connection_payload(session, server))
    result.authorization_url = authorization_url
    return result
