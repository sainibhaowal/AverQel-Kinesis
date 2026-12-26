import pytest

from app.deepspace.services.chat_service import NATIVE_TOOL_REGISTRY, DeepSpaceChatService
from app.deepspace.services.permissions.native_tool_broker import NativeToolBroker
from app.deepspace.services.plugins.presets import PRESET_IDS, resolve_preset

pytestmark = pytest.mark.unit_no_db


def _names(items: list[dict]) -> set[str]:
    return {str(item["name"]) for item in items}


def test_native_tool_schemas_are_supplied_directly_without_discovery() -> None:
    tools = DeepSpaceChatService._direct_native_tool_definitions(
        {"fs_read", "fs_write", "discover_tools"},
        policy_version="test:standard:workspace-write",
    )

    assert {item["function"]["name"] for item in tools} == {"fs_read", "fs_write"}
    assert "discover_tools" not in {item["function"]["name"] for item in tools}

    # Cached definitions are decoded into fresh copies for provider-specific
    # lifecycle narrowing and cannot mutate the canonical cached schema.
    tools[0]["function"]["description"] = "mutated"
    again = DeepSpaceChatService._direct_native_tool_definitions(
        {"fs_read", "fs_write", "discover_tools"},
        policy_version="test:standard:workspace-write",
    )
    assert all(item["function"]["description"] != "mutated" for item in again)


@pytest.mark.parametrize("preset_id", PRESET_IDS)
def test_direct_native_schemas_match_each_effective_preset(preset_id: str) -> None:
    resolution = resolve_preset(preset_id)
    expected = set(NATIVE_TOOL_REGISTRY.names()) - {"discover_tools"}
    if resolution.tool_allowlist is not None:
        expected &= set(resolution.tool_allowlist)
    if not resolution.ptc_enabled:
        expected.discard("run_code")

    tools = DeepSpaceChatService._direct_native_tool_definitions(
        expected,
        policy_version=f"test:{preset_id}",
    )

    assert {item["function"]["name"] for item in tools} == expected


def test_native_discovery_lists_compact_request_authorized_catalog() -> None:
    broker = NativeToolBroker()

    result = broker.discover(
        query="Search current web sources and read the official pages",
        registry=NATIVE_TOOL_REGISTRY,
        allowed_names={"web_search", "url_read", "write", "delete"},
    )

    assert result["status"] == "catalog"
    assert {item["name"] for item in result["available_tools"]} == {
        "web_search",
        "url_read",
        "write",
        "delete",
    }
    assert result["catalog_truncated"] is False
    assert (
        result["requested_capability"] == "Search current web sources and read the official pages"
    )


def test_native_discovery_loads_only_exact_selected_request_authorized_schemas() -> None:
    broker = NativeToolBroker()

    result = broker.discover(
        query="Delete a Library document",
        registry=NATIVE_TOOL_REGISTRY,
        allowed_names={"read", "find"},
        tool_names=["read"],
    )

    assert result["status"] == "loaded"
    assert _names(result["loaded_tools"]) == {"read"}


def test_native_discovery_rejects_a_name_outside_the_authorized_catalog() -> None:
    broker = NativeToolBroker()

    result = broker.discover(
        query="Delete a Library document",
        registry=NATIVE_TOOL_REGISTRY,
        allowed_names={"read", "find"},
        tool_names=["delete"],
    )

    assert result["status"] == "invalid_selection"
    assert result["loaded_tools"] == []
    assert result["invalid_names"] == ["delete"]


def test_native_catalog_does_not_depend_on_keyword_matching_and_is_deterministic() -> None:
    broker = NativeToolBroker()
    allowlist = {"web_search", "url_read", "read", "analyze"}

    first = broker.discover(
        query="florbulate zaa", registry=NATIVE_TOOL_REGISTRY, allowed_names=allowlist
    )
    second = broker.discover(
        query="a completely different intent",
        registry=NATIVE_TOOL_REGISTRY,
        allowed_names=allowlist,
    )

    assert first["status"] == "catalog"
    assert _names(first["available_tools"]) == allowlist
    assert first["available_tools"] == second["available_tools"]


def test_native_catalog_keeps_goal_controls_visible_when_the_allowlist_is_truncated() -> None:
    broker = NativeToolBroker()
    allowlist = set(NATIVE_TOOL_REGISTRY.names()) - {"discover_tools"}

    result = broker.discover(
        query="record and read a conversation goal",
        registry=NATIVE_TOOL_REGISTRY,
        allowed_names=allowlist,
    )

    assert result["status"] == "catalog"
    assert result["catalog_truncated"] is True
    assert {item["name"] for item in result["available_tools"][:2]} == {
        "goal_read",
        "goal_set",
    }


def test_native_tool_selection_is_bounded_to_eight_schemas() -> None:
    broker = NativeToolBroker()
    allowlist = set(NATIVE_TOOL_REGISTRY.names()) - {"discover_tools"}

    result = broker.discover(
        query="load the entire tool set",
        registry=NATIVE_TOOL_REGISTRY,
        allowed_names=allowlist,
        tool_names=sorted(allowlist)[:9],
    )

    assert result["status"] == "selection_too_large"
    assert result["loaded_tools"] == []


def test_rolling_history_keeps_recent_turns_and_bounded_reference_digest() -> None:
    from app.deepspace.services.chat_service import DeepSpaceChatService

    history = [
        {"role": "user" if index % 2 == 0 else "assistant", "content": f"turn {index} " * 100}
        for index in range(10)
    ]

    compacted, did_compact = DeepSpaceChatService._compact_history_for_request(history)

    assert did_compact is True
    assert compacted[0]["role"] == "system"
    assert "reference only" in compacted[0]["content"]
    assert compacted[-6:] == history[-6:]


def test_visible_token_count_excludes_system_and_request_wrappers() -> None:
    from app.deepspace.services.chat_service import DeepSpaceChatService

    assert (
        DeepSpaceChatService._estimate_visible_tokens(
            [
                {"role": "system", "content": "hidden policy " * 100},
                {"role": "user", "content": "hi"},
                {"role": "assistant", "content": "Hello there"},
            ]
        )
        == 3
    )


def test_durable_summary_is_bounded_and_explicitly_reference_only() -> None:
    from app.deepspace.services.chat_service import DeepSpaceChatService

    summary, payload = DeepSpaceChatService._structured_history_summary(
        [
            {"role": "user", "content": "Please compare inventory.csv with archive.xlsx"},
            {
                "role": "assistant",
                "content": "I will compare the supplied files after reading them.",
            },
        ]
    )

    assert "reference only" in summary.casefold()
    assert payload["authority"] == "reference_only"
    assert payload["references"] == ["inventory.csv", "archive.xlsx"]


def test_history_preserves_attachment_identities_across_turns_and_compaction() -> None:
    from types import SimpleNamespace

    from app.deepspace.services.chat_service import DeepSpaceChatService

    note = DeepSpaceChatService._format_message_attachment_note(
        {
            "attachments": [
                {
                    "id": "11111111-1111-4111-8111-111111111111",
                    "name": "trace.log",
                    "content_type": "text/plain",
                },
                {
                    "id": "22222222-2222-4222-8222-222222222222",
                    "name": "screenshot.png",
                    "content_type": "image/png",
                },
            ]
        }
    )
    assert "trace.log (id: 11111111-1111-4111-8111-111111111111, text/plain)" in note
    assert "screenshot.png (id: 22222222-2222-4222-8222-222222222222, image/png)" in note

    summary, payload = DeepSpaceChatService._structured_history_summary(
        [{"role": "user", "content": f"Check this please\n{note}"}]
    )
    assert "trace.log" in payload["references"]
    assert "screenshot.png" in payload["references"]
    assert "trace.log" in summary

    msg = SimpleNamespace(
        id="m1",
        role="user",
        content="Look at this",
        active_version=None,
        metadata_json={
            "attachments": [
                {
                    "id": "33333333-3333-4333-8333-333333333333",
                    "name": "report.json",
                    "content_type": "application/json",
                }
            ]
        },
    )
    service = SimpleNamespace(
        context_cache=SimpleNamespace(get=lambda **_: None, set=lambda *_, **__: None),
        chat=SimpleNamespace(get_messages=lambda **_: [msg]),
        _format_message_attachment_note=DeepSpaceChatService._format_message_attachment_note,
    )
    messages = DeepSpaceChatService._messages(
        service,
        auth=SimpleNamespace(tenant_id="t", user_id="u"),
        conversation_id="c",
    )
    assert len(messages) == 1
    assert (
        "report.json (id: 33333333-3333-4333-8333-333333333333, application/json)"
        in messages[0]["content"]
    )
