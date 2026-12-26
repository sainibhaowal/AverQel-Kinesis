from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from urllib.parse import urlencode

import anyio
from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.core.config import get_settings
from app.deepspace.models.planning.mission_snapshot import DeepSpaceMissionSnapshot
from app.integrations.models.mcp_connection_policy import MCPConnectionPolicy
from app.integrations.models.mcp_server import (
    MCPOAuthToken,
    MCPRegistryEntry,
    MCPServer,
)
from app.integrations.schemas.mcp import (
    MCPActionResponse,
    MCPCatalogReviewRead,
    MCPCatalogReviewRequest,
    MCPComposioAuthCompleteRead,
    MCPComposioAuthCompleteRequest,
    MCPComposioToolkitPageRead,
    MCPComposioToolkitRead,
    MCPConnectionCreateResponse,
    MCPConnectionOverrideRead,
    MCPConnectionOverrideUpdate,
    MCPConnectionPolicyRead,
    MCPConnectionPolicyUpdate,
    MCPConnectionRead,
    MCPInspectorRead,
    MCPMarketplaceConnectRequest,
    MCPMarketplaceEntryRead,
    MCPMarketplaceFacetsRead,
    MCPMarketplacePageRead,
    MCPOAuthStartResponse,
    MCPScopedConnectionListRead,
    MCPScopedConnectionRead,
    MCPServerRead,
    MCPServerUpdate,
    MCPToolCatalogRead,
    MCPToolPolicyUpdate,
    MCPToolRead,
)
from app.integrations.services.connectors.composio_service import (
    ComposioConfigurationError,
    ComposioService,
    composio_callback_url,
    composio_toolkit_for_entry,
    composio_toolkit_slug,
    delete_composio_api_key,
    resolve_composio_api_key,
    resolve_composio_public_origin,
    save_composio_api_key,
)
from app.integrations.services.connectors.connector_secret_crypto import ConnectorSecretCrypto
from app.integrations.services.mcp.mcp_endpoint_security import (
    MCPEndpointRejectedError,
    validate_remote_endpoint,
)
from app.integrations.services.mcp.mcp_oauth_service import MCPServerOAuthService
from app.integrations.services.mcp.mcp_runtime import build_mcp_server_runtime
from app.integrations.services.mcp.mcp_stdio_launch import stdio_launch_details
from app.integrations.workers.tasks_mcp import refresh_server_catalog
from app.platform.database.session import get_db, set_db_tenant_context
from app.query.models.conversation import Conversation
from app.realtime.event_bus import publish_event_sync
from app.system.services.cache_service import get_redis_client
from app.system.services.storage_quota import StorageQuotaService

logger = logging.getLogger(__name__)
_SENSITIVE_MARKETPLACE_METADATA_MARKERS = {
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "credential",
    "password",
    "secret",
    "token",
    "verifier",
}


def _publish_mcp_event(
    auth: AuthContext, event_type: str, server_id: uuid.UUID | None = None
) -> None:
    try:
        publish_event_sync(
            get_redis_client(),
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            event_type=event_type,
            resource="mcp",
            data={"server_id": str(server_id)} if server_id else {},
        )
    except Exception:  # noqa: BLE001
        logger.debug("MCP realtime notification failed", exc_info=True)


def _marketplace_capabilities(entry: MCPRegistryEntry) -> list[str]:
    package = entry.package_metadata if isinstance(entry.package_metadata, dict) else {}
    preview = package.get("tool_preview")
    if isinstance(preview, list):
        names = [str(item.get("name") or "").strip() for item in preview if isinstance(item, dict)]
        names = [name for name in names if name]
        if names:
            return names
    discovered = package.get("discovered_capabilities")
    if isinstance(discovered, list):
        values = [str(item).strip() for item in discovered if str(item).strip()]
        if values:
            return values
    raw_values: list[str] = []
    for key in ("tools", "capabilities", "features", "scopes"):
        value = package.get(key)
        if isinstance(value, str):
            value = [value]
        if isinstance(value, list):
            raw_values.extend(str(item).strip() for item in value if str(item).strip())
    return sorted(dict.fromkeys(raw_values))


def _marketplace_tool_preview(entry: MCPRegistryEntry) -> list[dict[str, Any]]:
    package = entry.package_metadata if isinstance(entry.package_metadata, dict) else {}
    preview = package.get("tool_preview")
    if not isinstance(preview, list):
        return []
    return [
        {
            "name": str(item.get("name") or "").strip(),
            "description": str(item.get("description") or "").strip() or None,
            "category": _tool_category(
                str(item.get("name") or ""),
                _safe_string_list(item.get("risk_labels")),
                item.get("category"),
            ),
            "risk_labels": _safe_string_list(item.get("risk_labels")),
        }
        for item in preview
        if isinstance(item, dict) and str(item.get("name") or "").strip()
    ]


def _marketplace_tools(entry: MCPRegistryEntry) -> list[dict[str, Any]]:
    """Return only the complete reviewed tool catalog for this entry.

    Live MCP discovery is intentionally not used for marketplace metadata.
    The catalog worker writes reviewed ``tools`` data; ``tool_preview`` is a
    compatibility fallback for older curated rows.
    """
    package = entry.package_metadata if isinstance(entry.package_metadata, dict) else {}
    values = package.get("tools")
    if not isinstance(values, list):
        values = package.get("tool_preview")
    if not isinstance(values, list):
        return []
    return [
        {
            "name": str(item.get("name") or "").strip(),
            "description": str(item.get("description") or "").strip() or None,
            "category": _tool_category(
                str(item.get("name") or ""),
                _safe_string_list(item.get("risk_labels")),
                item.get("category"),
            ),
            "risk_labels": _safe_string_list(item.get("risk_labels")),
        }
        for item in values
        if isinstance(item, dict) and str(item.get("name") or "").strip()
    ]


def _marketplace_auth_type(entry: MCPRegistryEntry) -> str:
    if composio_toolkit_for_entry(entry) is not None:
        # Composio owns provider authorization for these apps. Toolkits that
        # Composio publishes without an auth scheme connect anonymously.
        package = entry.package_metadata if isinstance(entry.package_metadata, dict) else {}
        return "anonymous" if package.get("composio_no_auth") is True else "oauth"
    requirements = entry.oauth_requirements if isinstance(entry.oauth_requirements, dict) else {}
    return str(requirements.get("type") or "setup_required")


def _marketplace_docs_url(entry: MCPRegistryEntry) -> str | None:
    if isinstance(entry.documentation_url, str) and entry.documentation_url.strip().startswith(
        ("https://", "http://")
    ):
        return entry.documentation_url.strip()
    raw = entry.raw_metadata if isinstance(entry.raw_metadata, dict) else {}
    server = raw.get("server") if isinstance(raw.get("server"), dict) else raw
    for key in (
        "documentationUrl",
        "documentation_url",
        "docsUrl",
        "docs_url",
        "documentation",
        "homepage",
    ):
        value = server.get(key)
        if isinstance(value, str) and value.strip().startswith(("https://", "http://")):
            return value.strip()
    repository = server.get("repository")
    if isinstance(repository, dict):
        value = repository.get("url") or repository.get("web")
        if isinstance(value, str) and value.strip().startswith(("https://", "http://")):
            return value.strip()
    return None


def _marketplace_connection_options(entry: MCPRegistryEntry) -> list[dict[str, Any]]:
    """Expose registry-declared connection choices without vendor code."""
    raw = entry.raw_metadata if isinstance(entry.raw_metadata, dict) else {}
    server = raw.get("server") if isinstance(raw.get("server"), dict) else raw
    options: list[dict[str, Any]] = []
    for remote in server.get("remotes") or []:
        if not isinstance(remote, dict):
            continue
        url = remote.get("url") or remote.get("urlTemplate")
        options.append(
            {
                "transport": remote.get("type") or "streamable_http",
                "url": url,
                "security_schemes": _safe_marketplace_metadata(remote.get("securitySchemes") or {}),
            }
        )
    return options


def _marketplace_catalog_metadata(entry: MCPRegistryEntry) -> dict[str, Any]:
    raw = entry.raw_metadata if isinstance(entry.raw_metadata, dict) else {}
    catalog = raw.get("catalog")
    result = dict(catalog) if isinstance(catalog, dict) else {}
    direct_values = {
        "provider_slug": entry.provider_slug,
        "publisher_type": entry.publisher_type,
        "documentation_url": entry.documentation_url,
        "author_website_url": entry.author_website_url,
        "support_url": entry.support_url,
        "privacy_policy_url": entry.privacy_policy_url,
        "trusted_logo_key": entry.trusted_logo_key,
        "supported_products": entry.supported_products,
        "tool_categories": entry.tool_categories,
        "risk_policy": entry.risk_policy,
    }
    for key, value in direct_values.items():
        if value not in (None, [], {}):
            result[key] = value
    if isinstance(entry.catalog_badges, dict) and entry.catalog_badges:
        result["badges"] = entry.catalog_badges
    result["health"] = {
        "status": entry.health_status,
        "last_checked_at": (
            entry.health_checked_at.isoformat() if entry.health_checked_at else None
        ),
    }
    if entry.health_status == "not_checked":
        result["health"]["detail"] = "Live health is checked only after user authentication."
    return result


def _safe_string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _tool_category(tool_name: str, risk_labels: list[str], category: object) -> str:
    """Return a stable user-facing category when providers omit one."""
    explicit = str(category or "").strip()
    if explicit:
        return explicit
    labels = {label.casefold() for label in risk_labels}
    if "external_message" in labels:
        return "External communication"
    if "delete" in labels:
        return "Delete"
    if "write" in labels:
        return "Write"
    if "read" in labels:
        return "Read"
    normalized = tool_name.casefold()
    if any(word in normalized for word in ("send", "message", "email", "post", "comment")):
        return "External communication"
    if any(word in normalized for word in ("delete", "remove", "destroy", "revoke")):
        return "Delete"
    if any(word in normalized for word in ("create", "update", "write", "upload", "append")):
        return "Write"
    if any(word in normalized for word in ("search", "list", "get", "read", "find", "fetch")):
        return "Read"
    return "General"


def _safe_badges(value: object) -> dict[str, bool]:
    if not isinstance(value, dict):
        return {}
    allowed = {
        "official",
        "community",
        "new",
        "trending",
        "interactive",
        "developer_preview",
    }
    return {key: bool(value[key]) for key in allowed if isinstance(value.get(key), bool)}


def _safe_marketplace_metadata(value: object) -> Any:
    """Strip credentials from legacy registry metadata before serializing it."""
    if isinstance(value, dict):
        safe: dict[str, Any] = {}
        for key, nested in value.items():
            normalized_key = str(key).replace("-", "_").casefold()
            if any(marker in normalized_key for marker in _SENSITIVE_MARKETPLACE_METADATA_MARKERS):
                continue
            safe[str(key)] = _safe_marketplace_metadata(nested)
        return safe
    if isinstance(value, list):
        return [_safe_marketplace_metadata(item) for item in value]
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    return str(value)


def _safe_marketplace_package_metadata(entry: MCPRegistryEntry) -> dict[str, Any]:
    package = entry.package_metadata if isinstance(entry.package_metadata, dict) else {}
    allowed = {
        "provider_slug",
        "auth_type",
        "supported_products",
        "tool_categories",
        "tool_preview",
        "discovered_capabilities",
    }
    safe = {key: package[key] for key in allowed if key in package}
    safe["tool_preview"] = _marketplace_tool_preview(entry)
    safe["tools"] = _marketplace_tools(entry)
    return _safe_marketplace_metadata(safe)


def _safe_marketplace_oauth_requirements(entry: MCPRegistryEntry) -> dict[str, Any]:
    requirements = entry.oauth_requirements if isinstance(entry.oauth_requirements, dict) else {}
    allowed = {"type", "requested_scopes", "scope_mode", "scope_note"}
    safe = {key: requirements[key] for key in allowed if key in requirements}
    safe["requested_scopes"] = _safe_string_list(entry.requested_scopes) or _safe_string_list(
        requirements.get("requested_scopes")
    )
    return _safe_marketplace_metadata(safe)


def _policy_defaults(server: MCPServer) -> MCPConnectionPolicy:
    return MCPConnectionPolicy(
        tenant_id=server.tenant_id,
        user_id=server.user_id,
        server_id=server.id,
        allowed_tools=[],
        denied_tools=[],
        read_only=True,
        risk_ceiling="read",
        approval_rules={
            "write": "needs_approval",
            "delete": "needs_approval",
            "external_message": "needs_approval",
        },
        tool_modes={},
        default_tool_mode="always_allow",
        # New standard MCP connections remain read-only with a read risk
        # ceiling, so this automatically permits safe inspection calls only.
        # A user must explicitly widen the connection policy before writes can
        # run, and high-risk actions retain their own approval gate.
        default_enabled=True,
        deepspace_overrides={},
        conversation_overrides={},
    )


def _configure_composio_authorized_policy(policy: MCPConnectionPolicy) -> None:
    """Set conservative defaults after the user grants a Composio OAuth scope."""
    policy.read_only = False
    policy.risk_ceiling = "external_message"
    policy.default_enabled = True
    policy.default_tool_mode = "always_allow"
    policy.approval_rules = {
        "write": "always_allow",
        "delete": "needs_approval",
        "external_message": "needs_approval",
    }


def _get_policy(session: Session, server: MCPServer, *, create: bool) -> MCPConnectionPolicy | None:
    policy = session.execute(
        select(MCPConnectionPolicy).where(
            MCPConnectionPolicy.server_id == server.id,
            MCPConnectionPolicy.tenant_id == server.tenant_id,
            MCPConnectionPolicy.user_id == server.user_id,
        )
    ).scalar_one_or_none()
    if policy is None and create:
        policy = _policy_defaults(server)
        session.add(policy)
        session.flush()
        server.connection_policy_id = policy.id
    return policy


def _connection_payload(session: Session, server: MCPServer) -> MCPConnectionRead:
    policy = _get_policy(session, server, create=False)
    token = session.execute(
        select(MCPOAuthToken).where(
            MCPOAuthToken.server_id == server.id,
            MCPOAuthToken.tenant_id == server.tenant_id,
            MCPOAuthToken.user_id == server.user_id,
        )
    ).scalar_one_or_none()
    granted_scopes = []
    if token is not None and isinstance(token.granted_scopes, list):
        granted_scopes = sorted(
            {str(scope).strip() for scope in token.granted_scopes if str(scope).strip()}
        )
    return MCPConnectionRead.model_validate(server).model_copy(
        update={
            "policy": (MCPConnectionPolicyRead.model_validate(policy) if policy else None),
            "granted_scopes": granted_scopes,
        }
    )


def _owned_server(session: Session, auth: AuthContext, server_id: uuid.UUID) -> MCPServer:
    server = session.execute(
        select(MCPServer).where(
            MCPServer.id == server_id,
            MCPServer.tenant_id == auth.tenant_id,
            MCPServer.user_id == auth.user_id,
        )
    ).scalar_one_or_none()
    if server is None:
        raise HTTPException(status_code=404, detail="MCP server not found")
    return server


def _tool_payload(server: MCPServer, tool_name: str, mode: str) -> MCPToolRead:
    config = server.config if isinstance(server.config, dict) else {}
    cached_tools = (
        config.get("mcp_tools_cache") if isinstance(config.get("mcp_tools_cache"), list) else []
    )
    item = next(
        (
            value
            for value in cached_tools
            if isinstance(value, dict) and value.get("name") == tool_name
        ),
        None,
    )
    item = item or {"name": tool_name}
    risk_labels = _safe_string_list(item.get("risk_labels"))
    return MCPToolRead(
        name=tool_name,
        description=str(item.get("description") or "").strip() or None,
        category=_tool_category(tool_name, risk_labels, item.get("category")),
        risk_labels=risk_labels,
        mode=(mode if mode in {"always_allow", "needs_approval", "blocked"} else "needs_approval"),
    )


def _scope_owner(session: Session, auth: AuthContext, scope: str, scope_id: uuid.UUID) -> None:
    model = DeepSpaceMissionSnapshot if scope == "deepspace" else Conversation
    id_column = model.mission_id if scope == "deepspace" else model.id
    owner = session.execute(
        select(id_column).where(
            id_column == scope_id,
            model.tenant_id == auth.tenant_id,
            model.user_id == auth.user_id,
        )
    ).scalar_one_or_none()
    if owner is None:
        raise HTTPException(status_code=404, detail=f"{scope.title()} not found")


def _apply_policy_update(policy: MCPConnectionPolicy, payload: MCPConnectionPolicyUpdate) -> None:
    policy.allowed_tools = list(dict.fromkeys(payload.allowed_tools))
    policy.denied_tools = list(dict.fromkeys(payload.denied_tools))
    policy.read_only = payload.read_only
    policy.risk_ceiling = payload.risk_ceiling
    policy.approval_rules = payload.approval_rules or {
        "write": "needs_approval",
        "delete": "needs_approval",
        "external_message": "needs_approval",
    }
    policy.tool_modes = dict(payload.tool_modes)
    policy.default_tool_mode = payload.default_tool_mode
    policy.default_enabled = payload.default_enabled
    policy.deepspace_overrides = dict(payload.deepspace_overrides)
    policy.conversation_overrides = dict(payload.conversation_overrides)
    policy.updated_at = datetime.now(UTC)


def _tool_mode(policy: MCPConnectionPolicy | None, tool_name: str) -> str:
    if policy is None:
        return "needs_approval"
    if tool_name in (policy.denied_tools or []):
        return "blocked"
    configured = (policy.tool_modes or {}).get(tool_name)
    return (
        configured
        if configured in {"always_allow", "needs_approval", "blocked"}
        else (
            policy.default_tool_mode
            if policy.default_tool_mode in {"always_allow", "needs_approval", "blocked"}
            else "needs_approval"
        )
    )


def _marketplace_connectability(entry: MCPRegistryEntry) -> tuple[bool, str | None]:
    """Keep legacy approved entries working while allowing stdio and token connections."""
    if entry.trust_status != "approved":
        return False, "This provider has not been approved by AverQel."
    if entry.transport == "stdio":
        if stdio_launch_details(entry) is None:
            return False, "This local provider has invalid command metadata."
        return True, None
    if not entry.remote_url:
        return False, "This provider does not publish a remote endpoint."
    return True, None


def _marketplace_entry_payload(entry: MCPRegistryEntry) -> dict[str, Any]:
    """Return public marketplace data without OAuth or connection secrets."""
    catalog = _marketplace_catalog_metadata(entry)
    connectable, connectability_reason = _marketplace_connectability(entry)
    requested_scopes = _safe_string_list(entry.requested_scopes)
    if not requested_scopes:
        requested_scopes = _safe_string_list(
            (entry.oauth_requirements if isinstance(entry.oauth_requirements, dict) else {}).get(
                "requested_scopes"
            )
        )
    logo_url = None
    candidate_logo = entry.logo_url or catalog.get("logo_url")
    if isinstance(candidate_logo, str) and candidate_logo.strip():
        stripped_logo = candidate_logo.strip()
        if stripped_logo.startswith("/"):
            logo_url = stripped_logo
        elif stripped_logo.startswith(("https://", "http://")):
            try:
                logo_url = validate_remote_endpoint(stripped_logo)
            except MCPEndpointRejectedError:
                if stripped_logo.startswith("https://"):
                    logo_url = stripped_logo
                else:
                    logo_url = None
    return {
        "id": str(entry.id),
        "name": entry.display_name,
        "version": entry.version,
        "server_name": entry.server_name,
        "publisher": entry.publisher,
        "description": entry.description,
        "transport": entry.transport,
        "remote_url": entry.remote_url,
        "categories": entry.categories,
        "official": entry.official,
        "verified": entry.verified,
        "source": entry.source,
        "oauth_requirements": _safe_marketplace_oauth_requirements(entry),
        "package_metadata": _safe_marketplace_package_metadata(entry),
        "action": "connect" if connectable else "install",
        # Curated logos are resolved by the frontend from ``trusted_logo_key``;
        # never pass through an arbitrary registry-hosted image URL.
        "logo_url": logo_url,
        "tool_count": entry.tool_count,
        "last_catalog_sync_at": (
            entry.last_catalog_sync_at.isoformat() if entry.last_catalog_sync_at else None
        ),
        "verification_reason": entry.verification_reason,
        "last_seen_at": entry.last_seen_at.isoformat(),
        "docs_url": _marketplace_docs_url(entry),
        "connection_options": _marketplace_connection_options(entry),
        "capabilities": _marketplace_capabilities(entry),
        "composio_toolkit": composio_toolkit_for_entry(entry),
        "tool_preview": _marketplace_tool_preview(entry),
        "tools": _marketplace_tools(entry),
        "catalog_status": entry.catalog_status,
        "auth_type": _marketplace_auth_type(entry),
        "trust_status": entry.trust_status,
        "verification_source": entry.verification_source,
        "popularity_rank": entry.popularity_rank,
        "provider_slug": (
            catalog.get("provider_slug") if isinstance(catalog.get("provider_slug"), str) else None
        ),
        "publisher_type": (
            catalog.get("publisher_type")
            if isinstance(catalog.get("publisher_type"), str)
            else None
        ),
        "author_name": (
            catalog.get("author_name") if isinstance(catalog.get("author_name"), str) else None
        ),
        "author_website_url": (
            catalog.get("author_website_url")
            if isinstance(catalog.get("author_website_url"), str)
            else None
        ),
        "support_url": (
            catalog.get("support_url") if isinstance(catalog.get("support_url"), str) else None
        ),
        "privacy_policy_url": (
            catalog.get("privacy_policy_url")
            if isinstance(catalog.get("privacy_policy_url"), str)
            else None
        ),
        "badges": _safe_badges(catalog.get("badges")),
        "availability": (
            catalog.get("availability") if isinstance(catalog.get("availability"), str) else None
        ),
        "trusted_logo_key": (
            catalog.get("trusted_logo_key")
            if isinstance(catalog.get("trusted_logo_key"), str)
            else None
        ),
        "supported_products": _safe_string_list(catalog.get("supported_products")),
        "tool_categories": _safe_string_list(catalog.get("tool_categories")),
        "risk_policy": (
            catalog.get("risk_policy") if isinstance(catalog.get("risk_policy"), dict) else {}
        ),
        "health": (catalog.get("health") if isinstance(catalog.get("health"), dict) else {}),
        "reviewed_at": (
            catalog.get("reviewed_at") if isinstance(catalog.get("reviewed_at"), str) else None
        ),
        "review_due_at": (
            catalog.get("review_due_at") if isinstance(catalog.get("review_due_at"), str) else None
        ),
        "requested_scopes": requested_scopes,
        "scope_mode": (
            entry.oauth_requirements.get("scope_mode")
            if isinstance(entry.oauth_requirements, dict)
            and isinstance(entry.oauth_requirements.get("scope_mode"), str)
            else None
        ),
        "scope_note": (
            entry.oauth_requirements.get("scope_note")
            if isinstance(entry.oauth_requirements, dict)
            and isinstance(entry.oauth_requirements.get("scope_note"), str)
            else None
        ),
        "connectable": connectable,
        "connectability_reason": connectability_reason,
        "stdio_launch": stdio_launch_details(entry),
    }


def _scoped_connections(
    session: Session,
    auth: AuthContext,
    *,
    scope: Literal["deepspace", "conversation"],
    scope_id: uuid.UUID,
) -> MCPScopedConnectionListRead:
    _scope_owner(session, auth, scope, scope_id)
    servers = (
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
    connections: list[MCPScopedConnectionRead] = []
    key = str(scope_id)
    for server in servers:
        policy = _get_policy(session, server, create=False)
        overrides = (
            (policy.deepspace_overrides if scope == "deepspace" else policy.conversation_overrides)
            if policy
            else {}
        )
        enabled = (
            bool(overrides.get(key))
            if isinstance(overrides, dict) and isinstance(overrides.get(key), bool)
            else False
        )
        connections.append(
            MCPScopedConnectionRead(
                server=_connection_payload(session, server),
                enabled=enabled,
            )
        )
    return MCPScopedConnectionListRead(scope=scope, scope_id=scope_id, connections=connections)


def _start_composio_connection(
    session: Session,
    auth: AuthContext,
    *,
    toolkit_slug: str,
    request: Request | None = None,
) -> tuple[MCPServer, str | None]:
    """Start or reuse a Composio authorization and return the durable server.

    Composio owns provider authorization for these apps, so the connection
    applies an explicit policy instead of inheriting a remote registry entry:
    routine writes within granted scopes may run automatically, while
    deletions, external messages, and other sensitive actions remain gated.
    """
    settings = get_settings()
    public_origin = resolve_composio_public_origin(
        settings,
        request_origin=request.headers.get("origin") if request else None,
        request_referer=request.headers.get("referer") if request else None,
    )
    from .composio import _composio_service

    result = _composio_service(session).start_connection(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        toolkit_slug=toolkit_slug,
        callback_url=composio_callback_url(public_origin, toolkit_slug),
    )
    set_db_tenant_context(session, auth.tenant_id)
    server = result.server
    policy_was_missing = _get_policy(session, server, create=False) is None
    policy = _get_policy(session, server, create=True)
    if policy_was_missing and policy is not None:
        _configure_composio_authorized_policy(policy)
    session.commit()
    set_db_tenant_context(session, auth.tenant_id)
    server = session.get(MCPServer, server.id)
    if server is None:
        raise HTTPException(status_code=500, detail="Composio connection could not be saved.")
    if not result.authorization_required and not result.already_connected:
        try:
            refresh_server_catalog.delay(str(server.id), str(server.tenant_id))
        except Exception:  # noqa: BLE001
            logger.warning("Composio MCP catalog refresh could not be queued for %s", server.id)
    return server, result.authorization_url


router = APIRouter(prefix="/mcp", tags=["mcp"])

__all__ = [
    "APIRouter",
    "Annotated",
    "Any",
    "AuthContext",
    "BaseModel",
    "Body",
    "ComposioConfigurationError",
    "ComposioService",
    "ConnectorSecretCrypto",
    "Conversation",
    "DeepSpaceMissionSnapshot",
    "Depends",
    "Field",
    "HTTPException",
    "Literal",
    "MCPActionResponse",
    "MCPCatalogReviewRead",
    "MCPCatalogReviewRequest",
    "MCPComposioAuthCompleteRead",
    "MCPComposioAuthCompleteRequest",
    "MCPComposioToolkitPageRead",
    "MCPComposioToolkitRead",
    "MCPConnectionCreateResponse",
    "MCPConnectionOverrideRead",
    "MCPConnectionOverrideUpdate",
    "MCPConnectionPolicy",
    "MCPConnectionPolicyRead",
    "MCPConnectionPolicyUpdate",
    "MCPConnectionRead",
    "MCPEndpointRejectedError",
    "MCPInspectorRead",
    "MCPMarketplaceConnectRequest",
    "MCPMarketplaceEntryRead",
    "MCPMarketplaceFacetsRead",
    "MCPMarketplacePageRead",
    "MCPOAuthStartResponse",
    "MCPOAuthToken",
    "MCPRegistryEntry",
    "MCPScopedConnectionListRead",
    "MCPScopedConnectionRead",
    "MCPServer",
    "MCPServerOAuthService",
    "MCPServerRead",
    "MCPServerUpdate",
    "MCPToolCatalogRead",
    "MCPToolPolicyUpdate",
    "MCPToolRead",
    "RedirectResponse",
    "Request",
    "Response",
    "Session",
    "StorageQuotaService",
    "UTC",
    "_SENSITIVE_MARKETPLACE_METADATA_MARKERS",
    "_apply_policy_update",
    "_configure_composio_authorized_policy",
    "_connection_payload",
    "_get_policy",
    "_marketplace_auth_type",
    "_marketplace_capabilities",
    "_marketplace_catalog_metadata",
    "_marketplace_connectability",
    "_marketplace_connection_options",
    "_marketplace_docs_url",
    "_marketplace_entry_payload",
    "_marketplace_tool_preview",
    "_marketplace_tools",
    "_owned_server",
    "_policy_defaults",
    "_publish_mcp_event",
    "_safe_badges",
    "_safe_marketplace_metadata",
    "_safe_marketplace_oauth_requirements",
    "_safe_marketplace_package_metadata",
    "_safe_string_list",
    "_scope_owner",
    "_scoped_connections",
    "_start_composio_connection",
    "_tool_category",
    "_tool_mode",
    "_tool_payload",
    "anyio",
    "build_mcp_server_runtime",
    "composio_callback_url",
    "composio_toolkit_for_entry",
    "composio_toolkit_slug",
    "datetime",
    "delete_composio_api_key",
    "get_auth_context",
    "get_db",
    "get_redis_client",
    "get_settings",
    "json",
    "logger",
    "logging",
    "or_",
    "publish_event_sync",
    "refresh_server_catalog",
    "require_permissions",
    "resolve_composio_api_key",
    "resolve_composio_public_origin",
    "router",
    "save_composio_api_key",
    "select",
    "set_db_tenant_context",
    "status",
    "stdio_launch_details",
    "text",
    "urlencode",
    "uuid",
    "validate_remote_endpoint",
]
