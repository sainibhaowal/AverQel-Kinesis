from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .catalog import MCPRuntimeError, MCPToolPolicyDecision
    from .runtime import MCPConnectorRuntime

import hashlib
import json
import logging
import os
import re
import uuid
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

import anyio
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.integrations.models.connector import Connector
from app.integrations.models.connector_secret import ConnectorSecret
from app.integrations.models.mcp_connection_policy import MCPConnectionPolicy
from app.integrations.models.mcp_server import (
    MCPOAuthToken,
    MCPRegistryEntry,
    MCPServer,
)
from app.integrations.services.connectors.composio_service import (
    ComposioConfigurationError,
    ComposioService,
    is_composio_server,
)
from app.integrations.services.connectors.config_utils import (
    resolve_config_dict,
    resolve_config_value,
)
from app.integrations.services.connectors.connector_secret_crypto import ConnectorSecretCrypto
from app.integrations.services.connectors.connector_service import ConnectorService
from app.integrations.services.connectors.health_utils import (
    build_health_report,
    classify_health_status,
)
from app.integrations.services.mcp.mcp_http_client import build_safe_async_client

try:  # pragma: no cover - optional runtime dependency
    from mcp.client.auth.oauth2 import OAuthClientProvider
    from mcp.client.session import ClientSession
    from mcp.client.sse import sse_client
    from mcp.client.streamable_http import streamable_http_client
    from mcp.shared.auth import (
        OAuthClientInformationFull,
        OAuthClientMetadata,
        OAuthMetadata,
        OAuthToken,
        ProtectedResourceMetadata,
    )

    MCP_SDK_AVAILABLE = True
except ImportError:  # pragma: no cover - graceful fallback when MCP is unavailable
    OAuthClientProvider = Any  # type: ignore[assignment,misc]
    ClientSession = Any  # type: ignore[assignment,misc]
    streamable_http_client = None  # type: ignore[assignment]
    sse_client = None  # type: ignore[assignment]
    OAuthClientInformationFull = Any  # type: ignore[assignment,misc]
    OAuthClientMetadata = Any  # type: ignore[assignment,misc]
    OAuthMetadata = Any  # type: ignore[assignment,misc]
    OAuthToken = Any  # type: ignore[assignment,misc]
    ProtectedResourceMetadata = Any  # type: ignore[assignment,misc]
    MCP_SDK_AVAILABLE = False

logger = logging.getLogger(__name__)

MCPRiskLevel = Literal["read", "write", "delete", "external_message"]

MCPPolicyMode = Literal["always_allow", "needs_approval", "blocked", "mode_required"]

_MCP_RISK_RANK: dict[str, int] = {
    "read": 0,
    "write": 1,
    "delete": 2,
    "external_message": 3,
}

_MCP_RISK_LABELS = set(_MCP_RISK_RANK)

_MCP_DELETE_WORDS = frozenset(
    {"delete", "destroy", "drop", "erase", "format", "purge", "remove", "revoke", "wipe"}
)

_MCP_EXTERNAL_ACTIONS = frozenset(
    {"comment", "notify", "post", "publish", "respond", "send", "submit"}
)

_MCP_WRITE_WORDS = frozenset(
    {
        "add",
        "append",
        "archive",
        "attach",
        "configure",
        "copy",
        "create",
        "detach",
        "disable",
        "edit",
        "enable",
        "insert",
        "install",
        "modify",
        "move",
        "patch",
        "replace",
        "save",
        "set",
        "unarchive",
        "uninstall",
        "update",
        "upload",
        "write",
    }
)

_MCP_READ_WORDS = frozenset(
    {
        "browse",
        "check",
        "count",
        "describe",
        "download",
        "export",
        "fetch",
        "find",
        "get",
        "history",
        "inspect",
        "list",
        "lookup",
        "preview",
        "query",
        "read",
        "retrieve",
        "search",
        "show",
        "status",
    }
)


def _safe_remote_detail(value: Any, *, limit: int = 500) -> str:
    """Keep provider diagnostics useful without returning credentials or URLs."""
    detail = re.sub(r"https?://[^\s]+", "[remote-endpoint]", str(value or "")).strip()
    detail = re.sub(
        r"(?i)(bearer|token|access_token|refresh_token)[=: ]+[^\s,;]+",
        r"\1=[redacted]",
        detail,
    )
    return detail[:limit]


_MCP_HTTP_STATUS_RE = re.compile(r"\b(?:HTTP\s*)?(400|401|403|422)\b", re.IGNORECASE)


def classify_mcp_error(error: BaseException) -> dict[str, Any]:
    """Return a safe, provider-neutral classification for an MCP failure.

    Remote MCP implementations expose failures through different exception
    types (HTTPX, the SDK, and provider-specific wrappers).  We deliberately
    classify from the redacted exception text only; credentials and response
    bodies are never copied into the returned metadata.
    """
    text = str(error or "").strip()
    lowered = text.lower()
    status_match = _MCP_HTTP_STATUS_RE.search(text)
    http_status = int(status_match.group(1)) if status_match else None
    if http_status == 401 or any(
        marker in lowered
        for marker in (
            "unauthorized",
            "invalid_token",
            "token expired",
            "no refresh token",
            "oauth flow error",
        )
    ):
        return {
            "error_code": "oauth_unauthorized",
            "error_category": "oauth",
            "http_status": 401,
            "requires_reconnect": True,
            "message": "The connected MCP account rejected its access token. Reconnect it if this persists.",
        }
    if http_status == 403 or any(
        marker in lowered for marker in ("forbidden", "insufficient_scope", "permission denied")
    ):
        return {
            "error_code": "mcp_forbidden",
            "error_category": "remote",
            "http_status": 403,
            "requires_reconnect": True,
            "message": "The connected MCP account or requested scope was rejected by the remote service. Reconnect it if the permission has changed.",
        }
    if any(marker in lowered for marker in ("timeout", "timed out")):
        return {
            "error_code": "mcp_timeout",
            "error_category": "remote",
            "requires_reconnect": False,
            "message": "The MCP service did not respond in time. Please retry.",
        }
    if http_status in {400, 422}:
        return {
            "error_code": "mcp_invalid_request",
            "error_category": "remote",
            "http_status": http_status,
            "requires_reconnect": False,
            "message": (
                "The MCP provider rejected the request. "
                f"{_safe_remote_detail(text) or 'Check the provider account and tool arguments.'}"
            ),
        }
    return {
        "error_code": "mcp_remote_error",
        "error_category": "remote",
        "requires_reconnect": False,
        "message": "The connected MCP service returned an error. Please retry.",
    }


def build_mcp_runtime(
    config: dict[str, Any],
    *,
    on_tokens_updated: Any | None = None,
    message_handler: Any | None = None,
    notification_handler: Any | None = None,
) -> MCPConnectorRuntime | None:
    from .catalog import MCPRuntimeError
    from .runtime import MCPConnectorRuntime

    try:
        return MCPConnectorRuntime.from_config(
            config,
            on_tokens_updated=on_tokens_updated,
            message_handler=message_handler,
            notification_handler=notification_handler,
        )
    except MCPRuntimeError as exc:
        logger.warning("Unable to build MCP runtime: %s", exc)
        return None


def mcp_server_provider_available(db: Session, server: MCPServer) -> tuple[bool, str | None]:
    """Return whether a catalog-backed provider is still approved for use."""
    registry_entry_id = getattr(server, "registry_entry_id", None)
    if registry_entry_id is None:
        # Legacy/manual MCP servers have no global provider record. Their
        # tenant-owned policy and connection state remain the authority.
        return True, None
    entry = db.execute(
        select(MCPRegistryEntry).where(
            MCPRegistryEntry.id == registry_entry_id,
        )
    ).scalar_one_or_none()
    if entry is None:
        return False, "MCP provider catalog entry is unavailable."
    if entry.trust_status != "approved":
        return False, "MCP provider is no longer approved by AverQel."
    if entry.catalog_status in {"disabled", "revoked", "rejected"}:
        return False, "MCP provider has been disabled."
    return True, None


def infer_mcp_tool_risk(tool_name: str, tool: dict[str, Any] | None = None) -> MCPRiskLevel:
    """Classify remote tools conservatively from reviewed labels and action names."""
    labels = {
        str(label).strip().lower()
        for label in ((tool or {}).get("risk_labels") or [])
        if str(label).strip().lower() in _MCP_RISK_LABELS
    }
    normalized = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(tool_name).strip())
    words = {word for word in re.split(r"[^a-z0-9]+", normalized.lower()) if word}
    name_risk: MCPRiskLevel | None
    if words & _MCP_DELETE_WORDS:
        name_risk = "delete"
    elif words & _MCP_EXTERNAL_ACTIONS or ("message" in words and words & _MCP_WRITE_WORDS):
        name_risk = "external_message"
    elif words & _MCP_WRITE_WORDS:
        name_risk = "write"
    elif words & _MCP_READ_WORDS:
        name_risk = "read"
    else:
        name_risk = None

    label_risk = max(labels, key=lambda risk: _MCP_RISK_RANK[risk], default=None)
    risks = [risk for risk in (name_risk, label_risk) if risk is not None]
    # Without a reviewed label or recognizable read/write verb, assume a
    # mutation. This fails closed under the default read-only risk ceiling.
    return max(risks, key=lambda risk: _MCP_RISK_RANK[risk]) if risks else "write"


_MCP_SENSITIVE_WRITE_WORDS = frozenset(
    {
        "access",
        "admin",
        "account",
        "authorization",
        "auth",
        "billing",
        "config",
        "configure",
        "configuration",
        "credential",
        "credentials",
        "execute",
        "firewall",
        "install",
        "network",
        "password",
        "payment",
        "permission",
        "permissions",
        "process",
        "role",
        "run",
        "script",
        "security",
        "setting",
        "settings",
        "secret",
        "secrets",
        "shell",
        "system",
        "terminal",
        "uninstall",
    }
)

_MCP_COMMAND_EXECUTION_WORDS = frozenset({"execute", "script", "shell", "terminal"})


def _mcp_write_needs_human_review(
    tool_name: str,
    risk_level: MCPRiskLevel,
    tool: dict[str, Any] | None = None,
) -> bool:
    """Keep irreversible and security-sensitive remote actions behind review."""
    normalized = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(tool_name).strip())
    words = {word for word in re.split(r"[^a-z0-9]+", normalized.lower()) if word}
    if words & _MCP_COMMAND_EXECUTION_WORDS or (
        "command" in words and words & {"invoke", "run", "start"}
    ):
        return True
    if risk_level in {"delete", "external_message"}:
        return True
    labels = {
        str(label).strip().lower()
        for label in ((tool or {}).get("risk_labels") or [])
        if str(label).strip().lower() in _MCP_RISK_LABELS
    }
    if risk_level != "write":
        return False
    if not (words & _MCP_WRITE_WORDS) and "write" not in labels:
        return True
    return bool(words & _MCP_SENSITIVE_WRITE_WORDS)


def _scope_is_owned(
    db: Session,
    *,
    model: Any,
    id_column: Any,
    raw_id: str | uuid.UUID | None,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
) -> bool:
    if raw_id is None:
        return False
    try:
        scope_id = raw_id if isinstance(raw_id, uuid.UUID) else uuid.UUID(str(raw_id))
    except (TypeError, ValueError, AttributeError):
        return False
    return (
        db.execute(
            select(id_column).where(
                id_column == scope_id,
                model.tenant_id == tenant_id,
                model.user_id == user_id,
            )
        ).scalar_one_or_none()
        is not None
    )


def evaluate_mcp_tool_policy(
    *,
    db: Session,
    server: MCPServer,
    tool_name: str,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    conversation_id: str | uuid.UUID | None,
    deepspace_id: str | uuid.UUID | None = None,
    tool: dict[str, Any] | None = None,
    expected_catalog_revision: int | None = None,
    max_age_seconds: int | None = None,
) -> MCPToolPolicyDecision:
    """Evaluate connected-account MCP access before every remote call."""
    from .catalog import MCPToolPolicyDecision

    if server.tenant_id != tenant_id or server.user_id != user_id:
        return MCPToolPolicyDecision(False, reason="MCP connection ownership check failed.")
    if not server.enabled or server.status != "connected":
        return MCPToolPolicyDecision(False, reason="MCP connection is disabled or disconnected.")
    provider_available, provider_reason = mcp_server_provider_available(db, server)
    if not provider_available:
        return MCPToolPolicyDecision(False, reason=provider_reason or "MCP provider is disabled.")
    if max_age_seconds is not None and not mcp_catalog_is_fresh(
        server, max_age_seconds=max_age_seconds
    ):
        return MCPToolPolicyDecision(False, reason="MCP tool catalog is stale.")
    if expected_catalog_revision is not None and int(server.catalog_revision or 0) != int(
        expected_catalog_revision
    ):
        return MCPToolPolicyDecision(
            False, reason="MCP tool catalog changed; refresh the tool list."
        )

    policy = db.execute(
        select(MCPConnectionPolicy).where(
            MCPConnectionPolicy.server_id == server.id,
            MCPConnectionPolicy.tenant_id == tenant_id,
            MCPConnectionPolicy.user_id == user_id,
        )
    ).scalar_one_or_none()
    if policy is None:
        return MCPToolPolicyDecision(False, reason="MCP connection policy is not configured.")
    if not policy.default_enabled:
        return MCPToolPolicyDecision(False, reason="MCP connection is disabled by policy.")

    # A connected account is user-scoped, not conversation-scoped. Tenant and
    # user ownership were verified above; tool allow/deny, risk, read-only,
    # and approval policy below remain enforced for every call.

    normalized_name = str(tool_name).strip()
    denied_tools = {str(value).strip() for value in (policy.denied_tools or [])}
    allowed_tools = {str(value).strip() for value in (policy.allowed_tools or [])}
    if normalized_name in denied_tools:
        return MCPToolPolicyDecision(False, reason="MCP tool is explicitly blocked by policy.")
    if allowed_tools and normalized_name not in allowed_tools:
        return MCPToolPolicyDecision(False, reason="MCP tool is not in the connection allowlist.")

    risk_level = infer_mcp_tool_risk(normalized_name, tool)
    risk_ceiling = str(policy.risk_ceiling or "read").strip().lower()
    if risk_level not in _MCP_RISK_RANK or _MCP_RISK_RANK[risk_level] > _MCP_RISK_RANK.get(
        risk_ceiling, 0
    ):
        return MCPToolPolicyDecision(
            False,
            risk_level=risk_level,
            reason="MCP tool exceeds the connection risk ceiling.",
        )
    if policy.read_only and risk_level != "read":
        return MCPToolPolicyDecision(
            False,
            risk_level=risk_level,
            reason="MCP tool is blocked by read-only mode.",
        )

    approval_rule = (
        (policy.approval_rules or {}).get(risk_level)
        if isinstance(policy.approval_rules, dict)
        else None
    )
    configured_mode = (
        (policy.tool_modes or {}).get(normalized_name)
        if isinstance(policy.tool_modes, dict)
        else None
    )
    if approval_rule == "blocked" or configured_mode == "blocked":
        return MCPToolPolicyDecision(
            False,
            mode="blocked",
            risk_level=risk_level,
            reason=(
                "MCP tool is blocked by its risk-level policy."
                if approval_rule == "blocked"
                else "MCP tool is blocked by its tool-specific policy."
            ),
        )
    # A risk-level approval rule is a safeguard, so Needs approval cannot be
    # bypassed by a per-tool Always allow setting. A specific tool may still
    # narrow the master permission or explicitly allow a routine action when
    # no risk-level approval is configured.
    if policy.default_tool_mode == "blocked" and configured_mode != "always_allow":
        mode = "blocked"
    elif approval_rule == "needs_approval" or configured_mode == "needs_approval":
        mode = "needs_approval"
    elif configured_mode == "always_allow" or approval_rule == "always_allow":
        mode = "always_allow"
    else:
        mode = (
            policy.default_tool_mode
            if policy.default_tool_mode in {"always_allow", "needs_approval", "blocked"}
            else "needs_approval"
        )
    if mode == "blocked":
        return MCPToolPolicyDecision(
            False,
            mode=mode,
            risk_level=risk_level,
            reason="MCP tool is blocked by its effective permission policy.",
        )
    approval_requirement: Literal["auto", "human", "block"] = "human"
    can_auto_run = (
        mode == "always_allow"
        and risk_level in {"read", "write"}
        and not _mcp_write_needs_human_review(normalized_name, risk_level, tool)
    )
    if can_auto_run:
        approval_requirement = "auto"
    return MCPToolPolicyDecision(
        True,
        mode=mode,
        risk_level=risk_level,
        approval_requirement=approval_requirement,
        reason=(
            "MCP tool allowed by connection policy."
            if approval_requirement == "auto"
            else "MCP tool requires approval by policy."
        ),
    )


def build_mcp_server_runtime(
    *,
    db: Session,
    settings: Settings,
    server: MCPServer,
    message_handler: Any | None = None,
    notification_handler: Any | None = None,
) -> MCPConnectorRuntime | None:
    """Build a runtime from a durable generic MCP server record.

    OAuth material is decrypted only for the lifetime of this runtime and is
    never copied back into the server JSON configuration. Refreshed tokens are
    encrypted back into ``mcp_oauth_tokens`` through the callback supplied to
    the SDK token storage.
    """
    provider_available, provider_reason = mcp_server_provider_available(db, server)
    if not provider_available:
        logger.warning("MCP runtime blocked for server %s: %s", server.id, provider_reason)
        return None

    if is_composio_server(server):
        # Composio owns the provider authorization for these apps. The session
        # endpoint and its headers exist only for this runtime's lifetime and
        # are never written back to the server row.
        try:
            endpoint_config = ComposioService(db, settings).mcp_endpoint_config(
                tenant_id=server.tenant_id,
                user_id=server.user_id,
                server=server,
            )
        except ComposioConfigurationError as exc:
            logger.warning("Composio MCP runtime unavailable for server %s: %s", server.id, exc)
            return None
        return build_mcp_runtime(
            endpoint_config,
            message_handler=message_handler,
            notification_handler=notification_handler,
        )

    token_record = db.execute(
        select(MCPOAuthToken).where(
            MCPOAuthToken.server_id == server.id,
            MCPOAuthToken.tenant_id == server.tenant_id,
            MCPOAuthToken.user_id == server.user_id,
        )
    ).scalar_one_or_none()
    if token_record is not None and (
        token_record.tenant_id != server.tenant_id
        or token_record.user_id != server.user_id
        or (
            token_record.provider_slug
            and server.provider_slug
            and token_record.provider_slug != server.provider_slug
        )
    ):
        logger.warning("MCP token identity mismatch for server %s", server.id)
        return None
    config = dict(server.config or {})
    if token_record is None and str(config.get("oauth_mode") or "").lower() != "none":
        return None
    crypto = ConnectorSecretCrypto(settings)
    if token_record is None:
        token_payload = {}
    else:
        try:
            plaintext = crypto.decrypt(
                ciphertext=token_record.secret_ciphertext,
                nonce=token_record.secret_nonce,
                kid=token_record.secret_kid,
                aad=str(server.tenant_id).encode(),
            )
            token_payload = json.loads(plaintext.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise MCPRuntimeError(f"Unable to decrypt MCP OAuth token: {exc}") from exc
    if not isinstance(token_payload, dict):
        raise MCPRuntimeError("MCP OAuth token payload is invalid")

    runtime_config_keys = {
        "server_url",
        "transport",
        "mcp_sse_fallback",
        "oauth_mode",
        "auth_type",
        "vendor_slug",
        "declared_tools",
        "mcp_tools",
        "command",
        "args",
        "env",
    }
    credentials = {key: config[key] for key in runtime_config_keys if key in config}
    credentials.update(token_payload)
    credentials["auth_mode"] = "mcp"
    credentials["transport"] = server.transport
    credentials["command"] = config.get("command")
    credentials["args"] = config.get("args")
    credentials["env"] = config.get("env")
    credentials["server_url"] = config.get("server_url")
    credentials["client_info"] = token_payload.get("client_info") or config.get("oauth_client_info")
    credentials["client_metadata"] = token_payload.get("client_metadata") or config.get(
        "client_metadata"
    )
    credentials["oauth_metadata"] = token_payload.get("oauth_metadata") or config.get(
        "oauth_metadata"
    )
    credentials["resource_metadata"] = token_payload.get("resource_metadata") or config.get(
        "resource_metadata"
    )
    if token_record is not None and token_record.expires_at is not None:
        credentials["token_expires_at"] = token_record.expires_at.isoformat()

    async def _persist(tokens: Any) -> None:
        if token_record is None:
            return
        refreshed = (
            tokens.model_dump(mode="json", exclude_none=True)
            if hasattr(tokens, "model_dump")
            else dict(vars(tokens))
        )
        payload = dict(token_payload)
        payload.update(refreshed)
        encrypted = crypto.encrypt(
            json.dumps(payload, separators=(",", ":")),
            aad=str(server.tenant_id).encode(),
        )
        token_record.secret_ciphertext = encrypted.ciphertext
        token_record.secret_nonce = encrypted.nonce
        token_record.secret_kid = encrypted.kid
        # Only use the value from the refresh response.  Some OAuth servers
        # omit ``expires_in`` on refresh; falling back to the old payload would
        # incorrectly reset the database expiry from a stale token response.
        expires_in = refreshed.get("expires_in")
        if expires_in is not None:
            from datetime import UTC, datetime, timedelta

            try:
                token_record.expires_at = datetime.now(UTC) + timedelta(seconds=int(expires_in))
            except (TypeError, ValueError):
                pass
        try:
            db.add(token_record)
            from app.integrations.repositories.mcp_events import MCPEventsRepository

            MCPEventsRepository(db).append(
                tenant_id=server.tenant_id,
                server_id=server.id,
                user_id=server.user_id,
                event_type="oauth_token_refreshed",
                payload={
                    "has_refresh_token": bool(payload.get("refresh_token")),
                    "expires_in": expires_in,
                },
            )
            db.commit()
        except Exception:  # noqa: BLE001
            # A database hiccup must not turn a successful remote refresh into
            # a failed Gmail/Drive/GitHub request or poison the Session used by
            # the surrounding chat turn.  The next request will retry the
            # refresh and the maintenance worker will surface persistence
            # health separately.
            db.rollback()
            logger.exception("Unable to persist refreshed MCP OAuth token")

    return build_mcp_runtime(
        {"auth_mode": "mcp", "credentials": credentials, **config},
        on_tokens_updated=_persist,
        message_handler=message_handler,
        notification_handler=notification_handler,
    )


async def execute_mcp_server_tool(
    *,
    db: Session,
    settings: Settings,
    server: MCPServer,
    tool_name: str,
    arguments: dict[str, Any],
    conversation_id: str | uuid.UUID | None = None,
    deepspace_id: str | uuid.UUID | None = None,
    approval_granted: bool = False,
) -> dict[str, Any]:
    """Execute a tool for a generic installed MCP server and persist its events."""
    from app.integrations.repositories.mcp_events import MCPEventsRepository

    events = MCPEventsRepository(db)
    config = server.config if isinstance(server.config, dict) else {}
    if not server.enabled or server.status != "connected":
        return {
            "status": "error",
            "message": "MCP server is not connected",
            "error_code": "server_not_connected",
            "is_error": True,
        }
    cached_tools = (
        config.get("mcp_tools_cache") if isinstance(config.get("mcp_tools_cache"), list) else []
    )
    catalog_tool = next(
        (item for item in cached_tools if isinstance(item, dict) and item.get("name") == tool_name),
        None,
    )
    if catalog_tool is None:
        return {
            "status": "error",
            "message": "MCP tool is not present in the current catalog",
            "error_code": "unknown_tool",
            "is_error": True,
        }
    policy_decision = evaluate_mcp_tool_policy(
        db=db,
        server=server,
        tool_name=tool_name,
        tenant_id=server.tenant_id,
        user_id=server.user_id,
        conversation_id=conversation_id,
        deepspace_id=deepspace_id,
        tool=catalog_tool,
        expected_catalog_revision=server.catalog_revision,
        # DeepSpace uses stale-while-revalidate: a connected account's last
        # known tool remains callable while the maintenance worker refreshes
        # its catalog. Ownership, connection, policy, schema, and approval
        # checks still run for every invocation.
        max_age_seconds=None,
    )
    if not policy_decision.allowed:
        return {
            "status": "error",
            "message": policy_decision.reason,
            "error_code": "mcp_policy_blocked",
            "is_error": True,
            "policy": policy_decision.metadata(),
        }
    if policy_decision.requires_approval and not approval_granted:
        return {
            "status": "error",
            "message": "MCP tool requires user approval before execution.",
            "error_code": "approval_required",
            "is_error": True,
            "policy": policy_decision.metadata(),
        }
    try:
        Draft202012Validator.check_schema(catalog_tool.get("inputSchema") or {})
        Draft202012Validator(catalog_tool.get("inputSchema") or {}).validate(arguments)
    except (SchemaError, ValidationError):
        return {
            "status": "error",
            "message": "MCP tool arguments do not match the current catalog schema",
            "error_code": "invalid_arguments",
            "is_error": True,
        }
    events.append(
        tenant_id=server.tenant_id,
        user_id=server.user_id,
        server_id=server.id,
        event_type="tool_call_started",
        payload={
            "tool": tool_name,
            "argument_keys": sorted(str(key) for key in arguments),
        },
    )
    runtime = build_mcp_server_runtime(db=db, settings=settings, server=server)
    if runtime is None:
        events.append(
            tenant_id=server.tenant_id,
            user_id=server.user_id,
            server_id=server.id,
            event_type="tool_call_failed",
            payload={"tool": tool_name, "error_code": "not_authenticated"},
        )
        db.commit()
        return {
            "status": "error",
            "message": "MCP server is not authenticated",
            "is_error": True,
        }
    try:
        # A read-only request can safely be retried after a fresh OAuth/session
        # setup.  Never retry writes, deletes, or outbound messages because a
        # remote server may have applied the side effect before the connection
        # failed.
        result = await runtime.call_tool(
            tool_name,
            arguments,
            allow_retry=policy_decision.risk_level == "read",
        )
        payload = serialize_mcp_result(result)
        if payload.get("is_error"):
            provider_detail = _safe_remote_detail(payload.get("rendered_text"))
            message = "The MCP provider returned a tool error."
            if provider_detail:
                message = f"{message} {provider_detail}"
            if (
                server.provider_slug
                and server.provider_slug.startswith("google-")
                and "caller does not have permission" in provider_detail.casefold()
            ):
                message = (
                    f"{message} Verify that the matching Google MCP API is enabled in the Google Cloud "
                    "project that owns this OAuth client, then reconnect the provider."
                )
            events.append(
                tenant_id=server.tenant_id,
                user_id=server.user_id,
                server_id=server.id,
                event_type="tool_call_failed",
                payload={
                    "tool": tool_name,
                    "error_code": "mcp_provider_tool_error",
                    "error_category": "remote",
                    "requires_reconnect": False,
                },
            )
            db.commit()
            return {
                "status": "error",
                "message": message,
                "error_code": "mcp_provider_tool_error",
                "error_category": "remote",
                "requires_reconnect": False,
                "is_error": True,
            }
        events.append(
            tenant_id=server.tenant_id,
            user_id=server.user_id,
            server_id=server.id,
            event_type="tool_call_completed",
            payload={"tool": tool_name, "result": summarize_mcp_result(result)},
        )
        db.commit()
        return payload
    except Exception as exc:  # noqa: BLE001
        failure = classify_mcp_error(exc)
        events.append(
            tenant_id=server.tenant_id,
            user_id=server.user_id,
            server_id=server.id,
            event_type="tool_call_failed",
            payload={
                "tool": tool_name,
                "error_code": failure["error_code"],
                "error_category": failure["error_category"],
                "http_status": failure.get("http_status"),
                "requires_reconnect": failure["requires_reconnect"],
            },
        )
        try:
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
            logger.exception("Unable to persist MCP tool failure event")
        return {
            "status": "error",
            "message": failure["message"],
            "error_code": failure["error_code"],
            "error_category": failure["error_category"],
            "requires_reconnect": failure["requires_reconnect"],
            "is_error": True,
        }


def render_mcp_result_text(result: Any) -> str:
    if not MCP_SDK_AVAILABLE:
        return ""
    from .runtime import MCPConnectorRuntime

    return MCPConnectorRuntime._result_content_to_text(result)


def serialize_mcp_result(result: Any) -> dict[str, Any]:
    payload: dict[str, Any]
    model_dump = getattr(result, "model_dump", None)
    if callable(model_dump):
        dumped = model_dump(mode="json", exclude_none=True)
        payload = dumped if isinstance(dumped, dict) else {"result": dumped}
    elif hasattr(result, "__dict__"):
        payload = {key: value for key, value in vars(result).items() if not key.startswith("_")}
    else:
        payload = {"result": result}
    payload["rendered_text"] = render_mcp_result_text(result)
    payload["is_error"] = bool(getattr(result, "isError", False))
    return payload


def summarize_mcp_result(result: Any) -> dict[str, Any]:
    """Return only non-content metadata suitable for durable event storage."""
    content = getattr(result, "content", None)
    content_types: set[str] = set()
    for item in content or []:
        if isinstance(item, dict):
            item_type = item.get("type")
        else:
            item_type = getattr(item, "type", None)
        if item_type:
            content_types.add(str(item_type))
    rendered_length = len(render_mcp_result_text(result))
    structured = getattr(result, "structuredContent", None)
    if structured is None:
        structured = getattr(result, "structured_content", None)
    return {
        "content_item_count": len(content or []),
        "content_types": sorted(content_types),
        "has_structured_content": structured is not None,
        "rendered_length": rendered_length,
        "is_error": bool(getattr(result, "isError", False)),
    }


def mcp_catalog_is_fresh(server: MCPServer, *, max_age_seconds: int) -> bool:
    if not server.enabled or server.status != "connected":
        return False
    config = server.config if isinstance(server.config, dict) else {}
    raw_timestamp = config.get("mcp_catalog_last_sync_at")
    if not raw_timestamp:
        return False
    try:
        timestamp = datetime.fromisoformat(str(raw_timestamp).replace("Z", "+00:00"))
    except ValueError:
        return False
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    age = (datetime.now(UTC) - timestamp).total_seconds()
    return 0 <= age <= max_age_seconds


async def validate_mcp_runtime(
    runtime: MCPConnectorRuntime,
    *,
    provider: str,
    expected_tools: Iterable[str],
) -> dict[str, Any]:
    try:
        return await runtime.validate_tools(provider=provider, expected_tools=expected_tools)
    except Exception as exc:  # noqa: BLE001
        status, error_code = classify_health_status(exception=exc, message=str(exc))
        return build_health_report(
            status=status,
            healthy=False,
            message=str(exc),
            error_code=error_code,
            metadata={
                "provider": provider,
                "mcp_server_url": runtime.server_url,
            },
        )


async def sync_google_drive(runtime: MCPConnectorRuntime, config: dict[str, Any]) -> dict[str, Any]:
    folder_id = str(resolve_config_value(config, "folder_id") or "").strip() or None
    page_size = max(1, min(int(resolve_config_value(config, "page_size") or 50), 100))
    max_files = max(1, min(int(resolve_config_value(config, "max_files") or page_size * 4), 250))
    arguments: dict[str, Any] = {
        "page_size": page_size,
        "max_results": max_files,
    }
    if folder_id:
        arguments["folder_id"] = folder_id
        arguments["query"] = folder_id

    scope_label = f"folder {folder_id}" if folder_id else "entire Drive"
    scope_key = folder_id or "full_drive"
    result = await runtime.snapshot_from_tool_call(
        provider="google-drive",
        tool_name="search_files",
        arguments=arguments,
        title="Google Drive MCP Sync",
        scope_label=scope_label,
        filename=f"google_drive_{scope_key.replace('/', '_')[:40]}.md",
        metadata={
            "folder_id": folder_id,
            "page_size": page_size,
            "max_files": max_files,
        },
    )
    if result.get("status") != "success":
        return result
    result["message"] = f"Successfully ingested MCP snapshot from Google Drive ({scope_label})."
    return result


async def sync_gmail(runtime: MCPConnectorRuntime, config: dict[str, Any]) -> dict[str, Any]:
    query = str(resolve_config_value(config, "query") or "newer_than:30d").strip()
    max_results = max(1, min(int(resolve_config_value(config, "max_results") or 25), 50))
    result = await runtime.snapshot_from_tool_call(
        provider="gmail",
        tool_name="search_threads",
        arguments={"query": query, "max_results": max_results},
        title="Gmail MCP Sync",
        scope_label=f"query {query}",
        filename=f"gmail_{hashlib.sha256(query.encode('utf-8')).hexdigest()[:12]}.md",
        metadata={"query": query, "max_results": max_results},
    )
    if result.get("status") != "success":
        return result
    result["message"] = f"Successfully ingested MCP snapshot from Gmail ({query})."
    return result


async def sync_google_calendar(
    runtime: MCPConnectorRuntime,
    config: dict[str, Any],
) -> dict[str, Any]:
    time_min = str(resolve_config_value(config, "time_min") or "").strip() or None
    max_results = max(1, min(int(resolve_config_value(config, "max_results") or 20), 50))
    result = await runtime.snapshot_from_tool_call(
        provider="google-calendar",
        tool_name="list_events",
        arguments={"time_min": time_min, "max_results": max_results},
        title="Google Calendar MCP Sync",
        scope_label=time_min or "upcoming window",
        filename="google_calendar_upcoming_events.md",
        metadata={"time_min": time_min, "max_results": max_results},
    )
    if result.get("status") != "success":
        return result
    result["message"] = (
        f"Successfully ingested MCP snapshot from Google Calendar ({time_min or 'upcoming window'})."
    )
    return result


async def sync_github(runtime: MCPConnectorRuntime, config: dict[str, Any]) -> dict[str, Any]:
    repo_owner = str(resolve_config_value(config, "repo_owner") or "").strip()
    repo_name = str(resolve_config_value(config, "repo_name") or "").strip()
    repo_url = str(resolve_config_value(config, "repo_url") or "").strip()
    branch = str(resolve_config_value(config, "branch") or "main").strip() or "main"
    path = str(resolve_config_value(config, "path") or "").strip().strip("/")
    query = str(resolve_config_value(config, "query") or "").strip()
    if not repo_owner or not repo_name:
        if repo_url:
            try:
                from urllib.parse import urlparse

                parsed = urlparse(repo_url)
                parts = [part for part in parsed.path.strip("/").split("/") if part]
                if len(parts) >= 2:
                    repo_owner = repo_owner or parts[0]
                    repo_name = repo_name or parts[1].removesuffix(".git")
            except Exception:  # noqa: BLE001, B110 - malformed optional repository URL is ignored
                logger.debug("Unable to parse optional repository URL", exc_info=True)
    from .catalog import MCPRuntimeError

    if not repo_owner or not repo_name:
        raise MCPRuntimeError("GitHub repository owner and name are required.")

    search_terms = " ".join(
        part
        for part in (
            f"repo:{repo_owner}/{repo_name}",
            f"branch:{branch}",
            f"path:{path}" if path else "",
            query,
        )
        if part
    ).strip()
    result = await runtime.snapshot_from_tool_call(
        provider="github",
        tool_name="search",
        arguments={"query": search_terms, "max_results": 20},
        title="GitHub MCP Sync",
        scope_label=f"{repo_owner}/{repo_name}@{branch}" + (f" path {path}" if path else ""),
        filename=f"github_{repo_name}_{branch}.md",
        metadata={
            "repo_owner": repo_owner,
            "repo_name": repo_name,
            "branch": branch,
            "path": path,
            "query": query,
        },
    )
    if result.get("status") != "success":
        return result
    result["message"] = (
        f"Successfully ingested MCP snapshot from GitHub ({repo_owner}/{repo_name})."
    )
    return result


async def sync_slack(runtime: MCPConnectorRuntime, config: dict[str, Any]) -> dict[str, Any]:
    channel_id = str(resolve_config_value(config, "channel_id") or "").strip()
    limit = max(1, min(int(resolve_config_value(config, "limit") or 100), 200))
    from .catalog import MCPRuntimeError

    if not channel_id:
        raise MCPRuntimeError("Slack channel_id is required.")

    result = await runtime.snapshot_from_tool_call(
        provider="slack",
        tool_name="slack_read_channel",
        arguments={"channel_id": channel_id, "limit": limit},
        title="Slack MCP Sync",
        scope_label=f"channel {channel_id}",
        filename=f"slack_{channel_id}_history.md",
        metadata={"channel_id": channel_id, "limit": limit},
    )
    if result.get("status") != "success":
        return result
    result["message"] = f"Successfully ingested MCP snapshot from Slack channel {channel_id}."
    return result


async def sync_notion(runtime: MCPConnectorRuntime, config: dict[str, Any]) -> dict[str, Any]:
    page_id = str(resolve_config_value(config, "page_id", "workspace_id") or "").strip()
    from .catalog import MCPRuntimeError

    if not page_id:
        raise MCPRuntimeError("Notion page_id is required.")

    clean_page_id = page_id.replace("-", "")
    result = await runtime.snapshot_from_tool_call(
        provider="notion",
        tool_name="fetch",
        arguments={"page_id": clean_page_id},
        title="Notion MCP Sync",
        scope_label=f"page {clean_page_id}",
        filename=f"notion_{clean_page_id}.md",
        metadata={"page_id": clean_page_id},
    )
    if result.get("status") != "success":
        return result
    result["message"] = f"Successfully ingested MCP snapshot from Notion page {clean_page_id}."
    return result


async def execute_mcp_tool(
    *,
    db: Session,
    settings: Settings,
    connector: Connector,
    tool_name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """
    Universal entry point for executing any MCP tool.
    Handles credential decryption, runtime initialization, and tool execution.
    """
    # 1. Load credentials
    crypto = ConnectorSecretCrypto(settings)
    from sqlalchemy import select

    stmt = select(ConnectorSecret).where(
        ConnectorSecret.connector_id == connector.id,
        ConnectorSecret.secret_type == "credentials",  # Storage record type; nosec B105
    )
    secret = db.execute(stmt).scalars().first()
    if not secret:
        return {
            "status": "error",
            "message": f"No credentials found for connector {connector.id}",
        }

    decrypted = crypto.decrypt(
        ciphertext=secret.secret_ciphertext,
        nonce=secret.secret_nonce,
        kid=secret.secret_kid,
        aad=str(connector.tenant_id).encode(),
    )
    credentials = json.loads(decrypted.decode("utf-8"))

    async def _persist_refreshed_tokens(tokens: Any) -> None:
        """Persist SDK refreshes through the existing encrypted secret record."""
        token_payload = (
            tokens.model_dump(mode="json", exclude_none=True)
            if hasattr(tokens, "model_dump")
            else dict(vars(tokens))
        )
        credentials.update(token_payload)
        encrypted = crypto.encrypt(
            json.dumps(credentials, separators=(",", ":")),
            aad=str(connector.tenant_id).encode(),
        )
        secret.secret_ciphertext = encrypted.ciphertext
        secret.secret_nonce = encrypted.nonce
        secret.secret_kid = encrypted.kid
        try:
            db.add(secret)
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
            logger.exception("Unable to persist refreshed connector OAuth token")

    # 2. Build runtime config
    config = {
        "auth_mode": "mcp",
        "credentials": credentials,
        "mcp_server_url": (connector.config.get("mcp_server_url") if connector.config else None),
    }

    # 3. Build runtime
    runtime = build_mcp_runtime(config, on_tokens_updated=_persist_refreshed_tokens)
    if not runtime:
        return {
            "status": "error",
            "message": "Failed to initialize MCP runtime.",
        }

    # 4. Call tool
    try:
        result = await runtime.call_tool(tool_name, arguments)
        return serialize_mcp_result(result)
    except Exception as exc:
        logger.exception("MCP tool execution failed: %s", exc)
        failure = classify_mcp_error(exc)
        return {
            "status": "error",
            "message": failure["message"],
            "error_code": failure["error_code"],
            "error_category": failure["error_category"],
            "requires_reconnect": failure["requires_reconnect"],
            "is_error": True,
        }


__all__ = [
    "Any",
    "AsyncIterator",
    "ClientSession",
    "ComposioConfigurationError",
    "ComposioService",
    "Connector",
    "ConnectorSecret",
    "ConnectorSecretCrypto",
    "ConnectorService",
    "Draft202012Validator",
    "Iterable",
    "Literal",
    "MCPConnectionPolicy",
    "MCPOAuthToken",
    "MCPPolicyMode",
    "MCPRegistryEntry",
    "MCPRiskLevel",
    "MCPServer",
    "MCP_SDK_AVAILABLE",
    "OAuthClientInformationFull",
    "OAuthClientMetadata",
    "OAuthClientProvider",
    "OAuthMetadata",
    "OAuthToken",
    "ProtectedResourceMetadata",
    "SchemaError",
    "Session",
    "Settings",
    "TYPE_CHECKING",
    "UTC",
    "ValidationError",
    "_MCP_COMMAND_EXECUTION_WORDS",
    "_MCP_DELETE_WORDS",
    "_MCP_EXTERNAL_ACTIONS",
    "_MCP_HTTP_STATUS_RE",
    "_MCP_READ_WORDS",
    "_MCP_RISK_LABELS",
    "_MCP_RISK_RANK",
    "_MCP_SENSITIVE_WRITE_WORDS",
    "_MCP_WRITE_WORDS",
    "_mcp_write_needs_human_review",
    "_safe_remote_detail",
    "_scope_is_owned",
    "anyio",
    "asynccontextmanager",
    "build_health_report",
    "build_mcp_runtime",
    "build_mcp_server_runtime",
    "build_safe_async_client",
    "classify_health_status",
    "classify_mcp_error",
    "dataclass",
    "datetime",
    "evaluate_mcp_tool_policy",
    "execute_mcp_server_tool",
    "execute_mcp_tool",
    "field",
    "hashlib",
    "infer_mcp_tool_risk",
    "is_composio_server",
    "json",
    "logger",
    "logging",
    "mcp_catalog_is_fresh",
    "mcp_server_provider_available",
    "os",
    "re",
    "render_mcp_result_text",
    "resolve_config_dict",
    "resolve_config_value",
    "select",
    "serialize_mcp_result",
    "sse_client",
    "streamable_http_client",
    "summarize_mcp_result",
    "sync_github",
    "sync_gmail",
    "sync_google_calendar",
    "sync_google_drive",
    "sync_notion",
    "sync_slack",
    "uuid",
    "validate_mcp_runtime",
]
