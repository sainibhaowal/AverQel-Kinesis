"""Async RPC bridge for dispatching DeepSpace desktop OS tools to Electron."""

from __future__ import annotations

import asyncio
import inspect
import json
import time
import uuid
from typing import Any

from app.core.config import Settings, get_settings
from app.deepspace.integrations.client_proxy import client_proxy_registry
from app.deepspace.integrations.codex_proxy import (
    CODEX_MAX_PENDING_REQUESTS,
    CODEX_STREAM_TTL_SECONDS,
    codex_online_key,
    codex_request_key,
)
from app.system.services.cache_service import get_redis_client

DESKTOP_TOOL_RESPONSE_PREFIX = "averqel:desktop-tool:response:"
DESKTOP_TOOL_RESPONSE_TTL_SECONDS = 120
ALLOWED_DESKTOP_TOOLS: frozenset[str] = frozenset(
    {
        "screenshot",
        "read_clipboard",
        "write_clipboard",
        "open_app",
        "open_url",
        "list_windows",
    }
)


def desktop_tool_response_key(request_id: str) -> str:
    """Return the Redis list key holding one desktop tool RPC result."""
    return f"{DESKTOP_TOOL_RESPONSE_PREFIX}{request_id}"


class DesktopToolBridgeError(RuntimeError):
    """Raised when the desktop OS tool bridge cannot complete a request."""

    def __init__(self, message: str, *, error_code: str = "DESKTOP_TOOL_FAILED") -> None:
        super().__init__(message)
        self.error_code = error_code


async def _resolve_redis_client() -> Any:
    client: Any = get_redis_client()
    if inspect.isawaitable(client):
        return await client
    return client


async def _redis_call(client: Any, method: str, *args: Any, **kwargs: Any) -> Any:
    fn = getattr(client, method)
    if inspect.iscoroutinefunction(fn):
        return await fn(*args, **kwargs)
    result = await asyncio.to_thread(fn, *args, **kwargs)
    if inspect.isawaitable(result):
        return await result
    return result


async def is_desktop_runtime_online(
    tenant_id: str,
    user_id: str,
    settings: Settings | None = None,
) -> bool:
    """Return whether an Electron desktop runtime WebSocket is currently online."""
    del settings
    if client_proxy_registry.get_client_connection(tenant_id, user_id, channel="codex") is not None:
        return True
    try:
        redis_client = await _resolve_redis_client()
        return bool(await _redis_call(redis_client, "exists", codex_online_key(tenant_id, user_id)))
    except Exception:  # noqa: BLE001 - treat Redis lookup errors as offline
        return False


async def dispatch_desktop_tool(
    *,
    tenant_id: str,
    user_id: str,
    tool: str,
    params: dict[str, Any] | None = None,
    settings: Settings | None = None,
    timeout_seconds: float = 20.0,
) -> dict[str, Any]:
    """Dispatch a single desktop OS tool call to the user's connected Electron app."""
    if tool not in ALLOWED_DESKTOP_TOOLS:
        raise DesktopToolBridgeError(
            f"Unsupported desktop OS tool: {tool}",
            error_code="INVALID_TOOL_NAME",
        )

    resolved_settings = settings or get_settings()
    if not await is_desktop_runtime_online(tenant_id, user_id, resolved_settings):
        raise DesktopToolBridgeError(
            "AverQel Desktop is not connected. Open the desktop app to use OS tools.",
            error_code="DESKTOP_RUNTIME_OFFLINE",
        )

    redis_client = await _resolve_redis_client()
    request_key = codex_request_key(tenant_id, user_id)
    pending_count = await _redis_call(redis_client, "llen", request_key)
    if isinstance(pending_count, int) and pending_count >= CODEX_MAX_PENDING_REQUESTS:
        raise DesktopToolBridgeError(
            "The desktop runtime request queue is full. Try again shortly.",
            error_code="DESKTOP_TOOL_QUEUE_FULL",
        )

    request_id = str(uuid.uuid4())
    response_key = desktop_tool_response_key(request_id)
    packet = json.dumps(
        {
            "event": "desktop_tool_request",
            "id": request_id,
            "params": {
                "tool": tool,
                "params": params or {},
            },
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )

    await _redis_call(redis_client, "delete", response_key)
    await _redis_call(redis_client, "rpush", request_key, packet)
    await _redis_call(redis_client, "expire", request_key, CODEX_STREAM_TTL_SECONDS)

    deadline = time.monotonic() + max(1.0, float(timeout_seconds))
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise DesktopToolBridgeError(
                    f"Timed out waiting for desktop tool '{tool}' to respond.",
                    error_code="DESKTOP_TOOL_TIMEOUT",
                )
            item = await _redis_call(
                redis_client, "blpop", response_key, timeout=min(1, max(1, int(remaining)))
            )
            if item is None:
                await asyncio.sleep(0)
                continue
            raw_payload = item[1] if isinstance(item, tuple | list) and len(item) > 1 else item
            if isinstance(raw_payload, bytes):
                raw_payload = raw_payload.decode("utf-8", errors="replace")
            try:
                result = json.loads(str(raw_payload))
            except (json.JSONDecodeError, TypeError, ValueError) as exc:
                raise DesktopToolBridgeError(
                    "Received malformed response from desktop runtime.",
                    error_code="DESKTOP_TOOL_FAILED",
                ) from exc
            if not isinstance(result, dict):
                raise DesktopToolBridgeError(
                    "Received invalid response payload from desktop runtime.",
                    error_code="DESKTOP_TOOL_FAILED",
                )
            if not result.get("ok"):
                error_msg = str(result.get("error") or f"Desktop tool '{tool}' failed.")
                if error_msg == "permission_denied:screen":
                    raise DesktopToolBridgeError(
                        "Screen Recording permission is required in system privacy settings.",
                        error_code="SCREEN_PERMISSION_DENIED",
                    )
                if error_msg == "permission_denied:automation":
                    raise DesktopToolBridgeError(
                        "Automation permission (System Events) is required to list open windows.",
                        error_code="AUTOMATION_PERMISSION_DENIED",
                    )
                raise DesktopToolBridgeError(error_msg, error_code="DESKTOP_TOOL_FAILED")
            data = result.get("data")
            return data if isinstance(data, dict) else {}
    finally:
        try:
            await _redis_call(redis_client, "delete", response_key)
        except Exception:  # noqa: BLE001 - best-effort cleanup
            pass
