"""Unit tests for DeepSpace Desktop OS tools, bridge, and categorized runtime summary."""

from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.auth.dependencies import AuthContext
from app.core.config import Settings
from app.deepspace.services.permissions import desktop_tool_bridge
from app.deepspace.services.permissions.permission_presets import AutoReviewEngine
from app.deepspace.services.plugins.core import categorize_native_tool, plugin_runtime_summary
from app.deepspace.services.tools import (
    NATIVE_TOOL_HANDLERS,
    NATIVE_TOOL_MODES,
    NATIVE_TOOL_SPECS,
    dispatch_native_tool,
)
from app.deepspace.services.tools._base import ToolContext

pytestmark = pytest.mark.unit_no_db


class _FakeRedis:
    def __init__(self) -> None:
        self._kv: dict[str, str] = {}
        self._lists: dict[str, list[str]] = {}

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        del ex
        self._kv[key] = value

    async def exists(self, key: str) -> int:
        return int(key in self._kv or key in self._lists)

    async def llen(self, key: str) -> int:
        return len(self._lists.get(key, []))

    async def rpush(self, key: str, value: str) -> int:
        items = self._lists.setdefault(key, [])
        items.append(value)
        return len(items)

    async def expire(self, key: str, seconds: int) -> int:
        del key, seconds
        return 1

    async def delete(self, key: str) -> int:
        removed = int(key in self._kv or key in self._lists)
        self._kv.pop(key, None)
        self._lists.pop(key, None)
        return removed

    async def blpop(self, key: str, timeout: int = 1) -> tuple[str, str] | None:
        del timeout
        items = self._lists.get(key)
        if not items:
            return None
        return (key, items.pop(0))


def _tool_context(settings: Settings | None = None) -> ToolContext:
    return ToolContext(
        auth=AuthContext(
            user_id=uuid.UUID("00000000-0000-0000-0000-000000000002"),
            tenant_id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
            roles=frozenset({"admin"}),
            permissions=frozenset({"queries:run"}),
            token_id="test-token",
        ),
        settings=settings or Settings(),
        conversation_id=uuid.uuid4(),
        workspace_root="/tmp",
        db=None,  # type: ignore[arg-type]
        task_store=None,  # type: ignore[arg-type]
        tool_result_store=None,  # type: ignore[arg-type]
        provider_registry=None,  # type: ignore[arg-type]
    )


def test_desktop_os_tools_registered_with_expected_modes_and_safety() -> None:
    names = {spec.name for spec in NATIVE_TOOL_SPECS}
    expected = {
        "desktop_screenshot",
        "desktop_read_clipboard",
        "desktop_write_clipboard",
        "desktop_open_app",
        "desktop_open_url",
        "desktop_list_windows",
    }
    assert expected.issubset(names)
    for name in expected:
        assert name in NATIVE_TOOL_HANDLERS

    assert NATIVE_TOOL_MODES["desktop_screenshot"] == "read"
    assert NATIVE_TOOL_MODES["desktop_read_clipboard"] == "read"
    assert NATIVE_TOOL_MODES["desktop_list_windows"] == "read"
    assert NATIVE_TOOL_MODES["desktop_write_clipboard"] == "write"
    assert NATIVE_TOOL_MODES["desktop_open_app"] == "write"
    assert NATIVE_TOOL_MODES["desktop_open_url"] == "write"

    assert "desktop_screenshot" in AutoReviewEngine.SAFE_TOOLS
    assert "desktop_read_clipboard" in AutoReviewEngine.SAFE_TOOLS
    assert "desktop_list_windows" in AutoReviewEngine.SAFE_TOOLS
    assert "desktop_open_app" not in AutoReviewEngine.SAFE_TOOLS


def test_plugin_runtime_summary_exposes_categorized_native_tools_and_counts() -> None:
    assert categorize_native_tool("desktop_screenshot") == ("desktop_os", "Desktop OS")
    assert categorize_native_tool("read") == ("files_search", "Files & Search")
    assert categorize_native_tool("bash") == ("terminal_shell", "Terminal & Shell")

    summary = plugin_runtime_summary(Settings())
    counts = summary["counts"]
    assert counts["all_native_tools"] == len(NATIVE_TOOL_SPECS)
    assert counts["all_native_tools"] >= 6

    catalogue_names = {entry["name"] for entry in summary["native_tools_catalogue"]}
    assert "desktop_screenshot" in catalogue_names
    assert "desktop_list_windows" in catalogue_names

    categories = {cat["id"]: cat for cat in summary["native_tool_categories"]}
    assert "desktop_os" in categories
    assert categories["desktop_os"]["count"] == 6
    assert any(item["id"] == "desktop-os" for item in summary["core_runtime"])


@pytest.mark.asyncio
async def test_desktop_tool_bridge_roundtrip_and_error_mapping() -> None:
    fake_redis = _FakeRedis()
    tenant_id = "00000000-0000-0000-0000-000000000001"
    user_id = "00000000-0000-0000-0000-000000000002"
    online_key = desktop_tool_bridge.codex_online_key(tenant_id, user_id)
    request_key = desktop_tool_bridge.codex_request_key(tenant_id, user_id)

    with (
        patch.object(desktop_tool_bridge, "get_redis_client", AsyncMock(return_value=fake_redis)),
        patch.object(
            desktop_tool_bridge.client_proxy_registry,
            "get_client_connection",
            return_value=None,
        ),
    ):
        with pytest.raises(desktop_tool_bridge.DesktopToolBridgeError) as offline_exc:
            await desktop_tool_bridge.dispatch_desktop_tool(
                tenant_id=tenant_id,
                user_id=user_id,
                tool="read_clipboard",
            )
        assert offline_exc.value.error_code == "DESKTOP_RUNTIME_OFFLINE"

        await fake_redis.set(online_key, "conn-1", ex=30)

        async def _simulate_electron_worker() -> None:
            for _ in range(50):
                item = await fake_redis.blpop(request_key, timeout=1)
                if item is not None:
                    raw = item[1] if isinstance(item, tuple | list) else item
                    packet = json.loads(raw)
                    resp_key = desktop_tool_bridge.desktop_tool_response_key(packet["id"])
                    await fake_redis.rpush(
                        resp_key,
                        json.dumps({"ok": True, "data": {"text": "copied text"}, "error": None}),
                    )
                    return
                await asyncio.sleep(0.01)

        worker = asyncio.create_task(_simulate_electron_worker())
        data = await desktop_tool_bridge.dispatch_desktop_tool(
            tenant_id=tenant_id,
            user_id=user_id,
            tool="read_clipboard",
            timeout_seconds=5.0,
        )
        await worker
        assert data == {"text": "copied text"}


@pytest.mark.asyncio
async def test_dispatch_desktop_screenshot_normalizes_image_base64() -> None:
    ctx = _tool_context()
    with patch(
        "app.deepspace.services.tools.web_os.desktop_os.dispatch_desktop_tool",
        AsyncMock(
            return_value={
                "image_b64": "ZmFrZS1wbmc=",
                "thumbnail_b64": "ZmFrZS1qcGc=",
                "width": 1280,
                "height": 720,
                "source_width": 2560,
                "source_height": 1440,
                "display_id": "22",
            }
        ),
    ):
        result = await dispatch_native_tool("desktop_screenshot", {}, ctx)

    assert result is not None
    assert result["status"] == "ok"
    assert result["image_base64"] == "ZmFrZS1wbmc="
    assert "image_b64" not in result
    assert result["content_type"] == "image/png"
    assert result["thumbnail_b64"] == "ZmFrZS1qcGc="
    assert result["display_id"] == "22"


@pytest.mark.asyncio
async def test_dispatch_desktop_tool_respects_feature_flag() -> None:
    settings = Settings(deepspace_desktop_tools_enabled=False) if hasattr(Settings(), "deepspace_desktop_tools_enabled") else SimpleNamespace(deepspace_desktop_tools_enabled=False)  # type: ignore[arg-type]
    ctx = _tool_context(settings)
    result = await dispatch_native_tool("desktop_read_clipboard", {}, ctx)
    assert result is not None
    assert result["status"] == "unavailable"
    assert result["error_code"] == "FEATURE_DISABLED"
