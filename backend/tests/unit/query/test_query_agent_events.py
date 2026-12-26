from __future__ import annotations

from app.query.services.agent.agent_events import (
    MAX_TOOL_INPUT_CHARS,
    MAX_TOOL_OUTPUT_CHARS,
    QueryAgentEventLog,
)


def test_agent_event_log_upserts_by_id_and_keeps_sequence_order() -> None:
    log = QueryAgentEventLog()
    thinking = log.add(
        kind="thinking",
        title="Thinking · Step 1",
        detail="Initial thought.",
    )
    tool = log.add(
        kind="tool_call",
        title="Preparing search_documents",
        tool_name="search_documents",
        tool_input='{"query":"refund"}',
        tool_call_id="call_1",
    )

    log.append_thinking(thinking.id, " More reasoning.")
    log.update(
        tool.id,
        status="completed",
        title="Searched documents",
        tool_output="Found 4 scoped evidence chunks",
        completed=True,
        duration_ms=120.4,
    )
    later = log.add(kind="answer", title="Answer ready", status="completed")

    events = log.to_list()
    assert [event["sequence"] for event in events] == [1, 2, 3]
    assert events[1]["id"] == tool.id
    assert events[1]["status"] == "completed"
    assert events[1]["title"] == "Searched documents"
    assert events[1]["tool_output"] == "Found 4 scoped evidence chunks"
    assert events[1]["duration_ms"] == 120.4
    assert events[1]["completed_at"] is not None
    assert "Initial thought. More reasoning." in events[0]["detail"]
    assert events[2]["id"] == later.id
    assert events[2]["completed_at"] is not None


def test_agent_event_log_round_trips_persisted_payloads() -> None:
    log = QueryAgentEventLog()
    log.add(
        kind="tool_call",
        title="Read document pages",
        tool_name="read_document_pages",
        tool_input={"document_id": "doc_1", "page_start": 2},
        tool_call_id="call_2",
        agent_id="child_1",
        parent_tool_call_id="call_1",
    )

    restored = QueryAgentEventLog.from_list(log.to_list())

    assert len(restored) == 1
    payload = restored.to_list()[0]
    assert payload["kind"] == "tool_call"
    assert payload["agent_id"] == "child_1"
    assert payload["parent_tool_call_id"] == "call_1"
    assert "page_start" in payload["tool_input"]


def test_agent_event_log_bounds_large_tool_payloads() -> None:
    log = QueryAgentEventLog()
    event = log.add(
        kind="tool_call",
        title="Large payload",
        tool_input="x" * (MAX_TOOL_INPUT_CHARS * 2),
        tool_output="y" * (MAX_TOOL_OUTPUT_CHARS * 2),
    )

    payload = event.to_dict()
    assert len(payload["tool_input"]) <= MAX_TOOL_INPUT_CHARS
    assert len(payload["tool_output"]) <= MAX_TOOL_OUTPUT_CHARS
    assert payload["tool_input"].endswith("[truncated]")
    assert payload["tool_output"].endswith("[truncated]")


def test_agent_event_log_closes_abandoned_running_events() -> None:
    log = QueryAgentEventLog()
    running = log.add(kind="thinking", title="Thinking · Step 2")

    completed = log.complete_running()

    assert [event.id for event in completed] == [running.id]
    assert log.get(running.id).status == "completed"  # type: ignore[union-attr]
    assert log.get(running.id).completed_at is not None  # type: ignore[union-attr]
