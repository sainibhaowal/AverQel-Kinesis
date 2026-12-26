from __future__ import annotations

from fastapi import Depends

from .shared import (
    AuthContext,
    BaseModel,
    HTTPException,
    MCPOAuthStartResponse,
    MCPServer,
    MCPServerOAuthService,
    RedirectResponse,
    Response,
    Session,
    get_auth_context,
    get_db,
    get_settings,
    logger,
    refresh_server_catalog,
    router,
    select,
    set_db_tenant_context,
    status,
    urlencode,
    uuid,
)  # noqa: F401


@router.post("/servers/{server_id}/oauth/start", response_model=MCPOAuthStartResponse)
def start_oauth(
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
    try:
        url = MCPServerOAuthService(session, get_settings()).start(
            server=server, user_id=auth.user_id
        )
    except Exception as exc:
        logger.exception("MCP OAuth start request failed for server %s", server_id)
        raise HTTPException(status_code=400, detail="MCP OAuth setup failed") from exc
    return MCPOAuthStartResponse(authorization_url=url)


@router.get("/servers/{server_id}/oauth/callback")
def oauth_callback(server_id: uuid.UUID, code: str, state: str, session: Session = Depends(get_db)):
    service = MCPServerOAuthService(session, get_settings())
    try:
        state_payload = service.verify_state(state)
        if state_payload.get("mcp_server_id") != str(server_id):
            raise ValueError("OAuth state does not belong to this MCP server")
        tenant_id = uuid.UUID(str(state_payload["tenant_id"]))
        set_db_tenant_context(session, tenant_id)
    except Exception as exc:
        logger.exception("MCP OAuth callback failed for server %s", server_id)
        raise HTTPException(status_code=400, detail="MCP OAuth callback failed") from exc
    server = session.execute(
        select(MCPServer).where(
            MCPServer.id == server_id,
            MCPServer.tenant_id == tenant_id,
            MCPServer.user_id == uuid.UUID(str(state_payload["user_id"])),
        )
    ).scalar_one_or_none()
    if server is None:
        raise HTTPException(status_code=404, detail="MCP server not found")
    try:
        service.finish(server=server, code=code, state=state)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    refresh_server_catalog.delay(str(server.id), str(server.tenant_id))
    origin = (get_settings().averqel_public_origin or "").strip().rstrip("/")
    if origin:
        query = urlencode({"mcp_status": "connected", "server_id": str(server.id)})
        return RedirectResponse(url=f"{origin}/dashboard/mcp?{query}", status_code=303)
    return {"status": "connected", "server_id": str(server.id)}


@router.get("/oauth/callback")
def stable_oauth_callback(code: str, state: str, session: Session = Depends(get_db)):
    """Stable provider callback; server identity comes only from signed state."""
    service = MCPServerOAuthService(session, get_settings())
    try:
        state_payload = service.verify_state(state)
        server_id = uuid.UUID(str(state_payload["mcp_server_id"]))
        tenant_id = uuid.UUID(str(state_payload["tenant_id"]))
        user_id = uuid.UUID(str(state_payload["user_id"]))
        set_db_tenant_context(session, tenant_id)
        server = session.execute(
            select(MCPServer).where(
                MCPServer.id == server_id,
                MCPServer.tenant_id == tenant_id,
                MCPServer.user_id == user_id,
            )
        ).scalar_one_or_none()
        if server is None:
            raise ValueError("MCP server not found")
        service.finish(server=server, code=code, state=state)
    except Exception as exc:
        logger.exception("MCP OAuth callback failed")
        raise HTTPException(status_code=400, detail="MCP OAuth callback failed") from exc
    refresh_server_catalog.delay(str(server.id), str(server.tenant_id))
    origin = (get_settings().averqel_public_origin or "").strip().rstrip("/")
    if origin:
        query = urlencode({"mcp_status": "connected", "server_id": str(server.id)})
        return RedirectResponse(url=f"{origin}/dashboard/mcp?{query}", status_code=303)
    return {"status": "connected", "server_id": str(server.id)}


@router.delete("/servers/{server_id}/oauth", status_code=status.HTTP_204_NO_CONTENT)
def disconnect_oauth(
    server_id: uuid.UUID,
    session: Session = Depends(get_db),
    auth: AuthContext = Depends(get_auth_context),
) -> Response:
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
    try:
        MCPServerOAuthService(session, get_settings()).disconnect(
            server=server,
            user_id=auth.user_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="MCP OAuth disconnect failed") from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class MCPTokenBypassRequest(BaseModel):
    token: str
