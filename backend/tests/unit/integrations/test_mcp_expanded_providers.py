from __future__ import annotations

from pathlib import Path

import pytest

from app.integrations.catalog import mcp_expanded_providers as catalog
from app.integrations.services.connectors.composio_service import (
    COMPOSIO_TOOLKIT_SLUG_PATTERN,
    is_composio_host,
)


def _sdk_toolkit_metadata_available() -> bool:
    """Report whether the installed Composio package ships toolkit metadata.

    The offline bundle is built from the toolkit metadata that the
    Composio package ships. A package without that metadata leaves the
    bundle with the reviewed local apps only, and the Composio apps are
    discovered from the live catalog instead.
    """
    try:
        import composio
    except ImportError:
        return False
    enums = Path(composio.__file__).parent / "client" / "enums"
    return (enums / "app.pyi").exists()


def _composio_entries() -> tuple[catalog.ExpandedMCPProvider, ...]:
    return tuple(
        provider for provider in catalog.EXPANDED_MCP_PROVIDERS if provider.transport != "stdio"
    )


def _provider(**overrides: object) -> catalog.ExpandedMCPProvider:
    values: dict[str, object] = {
        "provider_slug": "gmail",
        "display_name": "Gmail",
        "publisher": "Composio",
        "description": "Email",
        "transport": "streamable_http",
        "remote_url": catalog.COMPOSIO_MCP_GATEWAY_URL,
        "documentation_url": "https://docs.composio.dev/tools/gmail",
        "author_website_url": "https://composio.dev",
        "support_url": "https://composio.dev/support",
        "privacy_policy_url": "https://composio.dev/privacy",
        "categories": ("Email",),
        "supported_products": ("Gmail",),
        "requested_scopes": ("api",),
        "tool_preview": (),
        "availability": "general",
        "popularity_rank": 30,
        "trusted_logo_key": "gmail",
        "composio_toolkit": "gmail",
    }
    values.update(overrides)
    return catalog.ExpandedMCPProvider(**values)


@pytest.mark.unit_no_db
def test_bundled_catalog_remote_entries_are_all_composio_brokered() -> None:
    remote = _composio_entries()

    if not remote and not _sdk_toolkit_metadata_available():
        # The SDK release is allowed to omit its generated toolkit stubs. In
        # that case the offline catalogue must omit remote Composio entries
        # instead of inventing app metadata; users can still use the live
        # catalogue when their Composio connection is configured.
        assert not any(provider.transport != "stdio" for provider in catalog.EXPANDED_MCP_PROVIDERS)
        return
    assert remote, "the bundled catalog should still offer Composio apps offline"
    for provider in remote:
        assert provider.composio_toolkit == provider.provider_slug
        assert provider.remote_url == catalog.COMPOSIO_MCP_GATEWAY_URL
        assert is_composio_host(catalog.COMPOSIO_MCP_GATEWAY_URL.split("//")[-1].split("/")[0])
        assert provider.auth_type in {"oauth", "anonymous"}


@pytest.mark.unit_no_db
def test_bundled_catalog_slugs_are_valid_composio_toolkit_ids() -> None:
    for provider in _composio_entries():
        assert COMPOSIO_TOOLKIT_SLUG_PATTERN.fullmatch(
            provider.provider_slug
        ), provider.provider_slug


@pytest.mark.unit_no_db
def test_bundled_catalog_never_advertises_the_retired_composio_host() -> None:
    assert all(
        "api.composio.dev" not in str(provider.remote_url)
        for provider in catalog.EXPANDED_MCP_PROVIDERS
    )


@pytest.mark.unit_no_db
def test_local_stdio_entries_keep_running_on_this_machine() -> None:
    local = [
        provider for provider in catalog.EXPANDED_MCP_PROVIDERS if provider.transport == "stdio"
    ]

    assert {provider.provider_slug for provider in local} == {
        "local-filesystem",
        "local-git",
        "local-sqlite",
        "local-puppeteer",
        "local-memory",
        "local-fetch",
    }
    for provider in local:
        assert provider.command
        assert provider.composio_toolkit is None
        assert provider.auth_type == "anonymous"

    from app.core.averqel_home import averqel_db_path, get_averqel_home

    by_slug = {provider.provider_slug: provider for provider in local}
    assert by_slug["local-filesystem"].args[-1] == str(get_averqel_home() / "workspaces")
    assert by_slug["local-sqlite"].args[-1] == str(averqel_db_path("knowledge.db"))


@pytest.mark.unit_no_db
def test_registry_values_mark_composio_apps_and_skip_invented_tools() -> None:
    provider = _provider(tool_count=61)

    values = provider.registry_values()

    assert values["package_metadata"]["composio_toolkit"] == "gmail"
    assert values["package_metadata"]["composio_no_auth"] is False
    assert values["package_metadata"]["auth_type"] == "oauth"
    assert values["package_metadata"]["tools"] == []
    assert values["tool_count"] == 61
    assert values["raw_metadata"]["catalog"]["connection_ready"] is True


@pytest.mark.unit_no_db
def test_anonymous_composio_apps_publish_anonymous_auth() -> None:
    provider = _provider(
        provider_slug="hackernews",
        display_name="Hacker News",
        description="News",
        categories=("News",),
        supported_products=("Hacker News",),
        trusted_logo_key="hackernews",
        composio_toolkit="hackernews",
        composio_no_auth=True,
    )

    values = provider.registry_values()

    assert provider.auth_type == "anonymous"
    assert values["package_metadata"]["auth_type"] == "anonymous"
    assert values["package_metadata"]["composio_no_auth"] is True


@pytest.mark.unit_no_db
def test_expanded_catalog_reports_when_composio_is_live(monkeypatch: pytest.MonkeyPatch) -> None:
    live = _provider()
    monkeypatch.setattr(catalog, "_load_live_composio_providers", lambda: ((live,), True))

    providers, is_live = catalog.expanded_catalog_providers()

    assert is_live is True
    assert live in providers
    assert any(provider.transport == "stdio" for provider in providers)


@pytest.mark.unit_no_db
def test_expanded_catalog_falls_back_when_composio_is_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(catalog, "_load_live_composio_providers", lambda: ((), False))

    providers, is_live = catalog.expanded_catalog_providers()

    assert is_live is False
    if not any(provider.composio_toolkit for provider in providers):
        assert not _sdk_toolkit_metadata_available()
        assert {
            provider.provider_slug for provider in providers if provider.transport == "stdio"
        } == {
            "local-filesystem",
            "local-git",
            "local-sqlite",
            "local-puppeteer",
            "local-memory",
            "local-fetch",
        }
        return
    assert any(provider.composio_toolkit for provider in providers)


@pytest.mark.unit_no_db
def test_expanded_catalog_live_composio_stamps_realtime_review_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    before = datetime.now(UTC)

    class _FakeToolkits:
        def list(self, **_kwargs: object) -> SimpleNamespace:
            return SimpleNamespace(
                items=[
                    SimpleNamespace(
                        slug="slack",
                        name="Slack",
                        no_auth=False,
                        meta={"description": "Slack workspace tools", "tools_count": 12},
                    )
                ],
                next_cursor=None,
            )

    monkeypatch.setattr(
        "app.integrations.services.connectors.composio_service.composio_client_or_none",
        lambda _settings: SimpleNamespace(toolkits=_FakeToolkits()),
    )

    providers, is_live = catalog._load_live_composio_providers()
    after = datetime.now(UTC)

    assert is_live is True
    assert len(providers) == 1
    values = providers[0].registry_values()
    cat_meta = values["raw_metadata"]["catalog"]
    reviewed_at = datetime.fromisoformat(cat_meta["reviewed_at"])
    review_due_at = datetime.fromisoformat(cat_meta["review_due_at"])
    assert before <= reviewed_at <= after
    assert review_due_at - reviewed_at == timedelta(days=90)
    assert values["verified_at"] == reviewed_at
