"""Tests for the DeepSpace per-conversation loop guard.

The checks cover the four limits a turn runs under, the canonical form of a
call's arguments, the turn reset, the registry, and the refusal result the
tool pipeline reports.
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

from app.deepspace.services.context.guards.loop_guard import (
    LOOP_GUARD_CODE,
    LoopGuard,
    LoopGuardLimits,
    LoopGuardRegistry,
    LoopGuardTrip,
    guard_result,
    loop_guard_registry,
    turn_budget_exhausted,
)

pytestmark = pytest.mark.unit_no_db


def _guard(limits: LoopGuardLimits | None = None, now: Any = None) -> LoopGuard:
    """Build a guard for one conversation.

    Args:
        limits: The limits the guard applies.
        now: The clock the turn budget is measured against.

    Returns:
        The guard.
    """
    if now is None:
        return LoopGuard(conversation_id=uuid.uuid4(), limits=limits)
    return LoopGuard(conversation_id=uuid.uuid4(), limits=limits, now=now)


def _checkpoint(**overrides: Any) -> dict[str, Any]:
    value: dict[str, Any] = {
        "version": 1,
        "tool_calls": 0,
        "elapsed_seconds": 0.0,
        "filesystem_search_calls": 0,
        "identical_calls": [],
        "argument_calls": {},
    }
    value.update(overrides)
    return value


def test_a_call_under_the_limits_is_allowed_and_recorded() -> None:
    guard = _guard(LoopGuardLimits(max_tool_calls=64, max_identical_calls=4))
    guard.start_turn()

    assert guard.check("bash", {"command": "ls"}) is None
    guard.record("bash", {"command": "ls"})

    assert guard.trip() is None
    assert guard.stats()["tool_calls"] == 1
    assert guard.stats()["distinct_calls"] == 1


def test_the_identical_call_limit_trips_after_the_repeats() -> None:
    guard = _guard(
        LoopGuardLimits(max_tool_calls=64, max_identical_calls=3, max_repeated_arguments=10)
    )
    guard.start_turn()

    for _ in range(3):
        assert guard.check("bash", {"command": "ls"}) is None
        guard.record("bash", {"command": "ls"})

    trip = guard.check("bash", {"command": "ls"})

    assert trip is not None
    assert trip.code == "LOOP_GUARD_TRIPPED"
    assert trip.code == LOOP_GUARD_CODE
    assert trip.tool_name == "bash"
    assert trip.limit == "identical_calls"
    assert guard.trip() == trip


def test_the_repeated_arguments_limit_trips_across_tool_names() -> None:
    guard = _guard(
        LoopGuardLimits(max_tool_calls=64, max_identical_calls=10, max_repeated_arguments=3)
    )
    guard.start_turn()

    for index in range(3):
        tool_name = f"tool_{index}"
        assert guard.check(tool_name, {"path": "a.md"}) is None
        guard.record(tool_name, {"path": "a.md"})

    trip = guard.check("tool_3", {"path": "a.md"})

    assert trip is not None
    assert trip.limit == "repeated_arguments"
    assert trip.tool_name == "tool_3"


def test_a_repetition_refusal_does_not_poison_an_unrelated_tool() -> None:
    guard = _guard(
        LoopGuardLimits(max_tool_calls=64, max_identical_calls=2, max_repeated_arguments=10)
    )
    guard.start_turn()

    for _ in range(2):
        assert guard.check("list_teammates", {}) is None
        guard.record("list_teammates", {})

    refusal = guard.check("list_teammates", {})

    assert refusal is not None
    assert refusal.limit == "identical_calls"
    assert guard.stats()["tool_calls"] == 3
    assert guard.check("wait_agent", {"timeout_seconds": 45}) is None


def test_bounded_coordination_reads_can_repeat_without_disabling_global_limits() -> None:
    guard = _guard(
        LoopGuardLimits(max_tool_calls=3, max_identical_calls=1, max_repeated_arguments=1)
    )
    guard.start_turn()

    for _ in range(3):
        assert guard.check("list_teammates", {}, enforce_repetition_limits=False) is None
        guard.record("list_teammates", {}, enforce_repetition_limits=False)

    refusal = guard.check("list_teammates", {}, enforce_repetition_limits=False)

    assert refusal is not None
    assert refusal.limit == "tool_calls"


def test_repeatable_reads_do_not_count_against_write_repetition_limits() -> None:
    guard = _guard(
        LoopGuardLimits(max_tool_calls=64, max_identical_calls=1, max_repeated_arguments=1)
    )
    guard.start_turn()

    for _ in range(4):
        assert guard.check("list_teammates", {}, enforce_repetition_limits=False) is None
        guard.record("list_teammates", {}, enforce_repetition_limits=False)

    assert guard.check("team_task_update", {}) is None


def test_native_tool_discovery_is_not_exempt_from_duplicate_limits() -> None:
    guard = _guard(
        LoopGuardLimits(max_tool_calls=64, max_identical_calls=1, max_repeated_arguments=4)
    )
    guard.start_turn()

    assert guard.check("discover_tools", {"query": "workspace files"}) is None
    guard.record("discover_tools", {"query": "workspace files"})
    trip = guard.check("discover_tools", {"query": "workspace files"})

    assert trip is not None
    assert trip.limit == "identical_calls"
    assert trip.tool_name == "discover_tools"


def test_filesystem_search_count_is_unlimited_by_type_and_persists_across_resume() -> None:
    guard = _guard()
    guard.start_turn()

    for index in range(8):
        arguments = {"pattern": f"file-{index}.pdf"}
        assert guard.check("fs_glob", arguments) is None
        guard.record("fs_glob", arguments)

    checkpoint = guard.snapshot()
    resumed = _guard()
    assert resumed.restore(checkpoint)
    next_search = resumed.check("fs_grep", {"pattern": "revenue"})

    assert next_search is None
    resumed.record("fs_grep", {"pattern": "revenue"})
    assert resumed.stats()["filesystem_search_calls"] == 9


def test_filesystem_searches_still_obey_configured_overall_tool_budget() -> None:
    guard = _guard(
        LoopGuardLimits(max_tool_calls=5, max_identical_calls=10, max_repeated_arguments=10)
    )
    guard.start_turn()
    for index in range(5):
        arguments = {"pattern": f"file-{index}.pdf"}
        assert guard.check("fs_glob", arguments) is None
        guard.record("fs_glob", arguments)

    refusal = guard.check("fs_glob", {"pattern": "file-5.pdf"})

    assert refusal is not None
    assert refusal.limit == "tool_calls"
    assert guard_result(refusal)["stop_turn"] is True
    assert guard.stats()["filesystem_search_calls"] == 5


def test_the_tool_call_limit_trips_at_the_limit() -> None:
    guard = _guard(
        LoopGuardLimits(
            max_tool_calls=5,
            max_identical_calls=10,
            max_repeated_arguments=10,
        )
    )
    guard.start_turn()

    for index in range(5):
        assert guard.check("bash", {"command": f"run {index}"}) is None
        guard.record("bash", {"command": f"run {index}"})

    trip = guard.check("bash", {"command": "run 5"})

    assert trip is not None
    assert trip.limit == "tool_calls"
    assert trip.tool_name == "bash"
    assert guard.check("bash", {"command": "run 6"}) is trip


def test_the_turn_budget_trips_when_the_clock_passes_it() -> None:
    clock = {"value": 0.0}
    guard = _guard(LoopGuardLimits(max_turn_seconds=10.0), now=lambda: clock["value"])
    guard.start_turn()

    assert guard.check("bash", {"command": "ls"}) is None
    assert turn_budget_exhausted(guard) is None

    clock["value"] = 11.0

    trip = guard.check("bash", {"command": "ls"})

    assert trip is not None
    assert trip.limit == "turn_seconds"
    assert turn_budget_exhausted(guard) is not None
    assert turn_budget_exhausted(guard) == trip


def test_the_same_arguments_in_another_order_are_the_same_call() -> None:
    guard = _guard(
        LoopGuardLimits(max_tool_calls=64, max_identical_calls=1, max_repeated_arguments=10)
    )
    guard.start_turn()

    assert guard.check("fs_read", {"a": 1, "b": 2}) is None
    guard.record("fs_read", {"a": 1, "b": 2})

    trip = guard.check("fs_read", {"b": 2, "a": 1})

    assert trip is not None
    assert trip.limit == "identical_calls"


def test_start_turn_resets_the_counters_and_keeps_the_registry_entry() -> None:
    registry = LoopGuardRegistry()
    conversation_id = uuid.uuid4()
    guard = registry.get(conversation_id)
    guard.start_turn()
    guard.record("bash", {"command": "ls"})

    assert guard.stats()["tool_calls"] == 1

    guard.start_turn()

    assert guard.stats()["tool_calls"] == 0
    assert registry.get(conversation_id) is guard


def test_the_registry_keeps_one_guard_per_conversation() -> None:
    registry = LoopGuardRegistry()
    conversation_id = uuid.uuid4()

    guard = registry.get(conversation_id)

    assert registry.get(conversation_id) is guard
    assert registry.get(uuid.uuid4()) is not guard

    registry.drop(conversation_id)

    assert registry.get(conversation_id) is not guard


def test_the_process_registry_is_shared() -> None:
    registry = loop_guard_registry()
    conversation_id = uuid.uuid4()

    guard = registry.get(conversation_id)

    try:
        assert loop_guard_registry() is registry
        assert registry.get(conversation_id) is guard
    finally:
        registry.drop(conversation_id)


def test_the_refusal_result_carries_the_typed_code() -> None:
    trip = LoopGuardTrip(
        reason="The same tool call repeated 5 times.",
        tool_name="bash",
        limit="identical_calls",
    )

    result = guard_result(trip)

    assert result["status"] == "denied"
    assert result["error_code"] == "LOOP_GUARD_TRIPPED"
    assert result["message"] == trip.reason
    assert result["limit"] == "identical_calls"
    assert result["tool_name"] == "bash"
    assert json.loads(json.dumps(result)) == result


def test_turn_wide_refusal_is_marked_terminal_for_the_model_loop() -> None:
    global_trip = LoopGuardTrip(
        reason="The turn reached its tool-call limit.",
        tool_name="list_teammates",
        limit="tool_calls",
    )
    repeated_call_trip = LoopGuardTrip(
        reason="The same write call repeated.",
        tool_name="team_task_update",
        limit="identical_calls",
    )

    global_result = guard_result(global_trip)
    repeated_call_result = guard_result(repeated_call_trip)

    assert global_result["stop_turn"] is True
    assert global_result["recoverable"] is False
    assert repeated_call_result["stop_turn"] is True
    assert repeated_call_result["recoverable"] is False
    assert repeated_call_result["duplicate_guard"] is True


def test_loop_guard_state_survives_an_approval_pause_without_storing_arguments() -> None:
    limits = LoopGuardLimits(
        max_tool_calls=8,
        max_identical_calls=2,
        max_repeated_arguments=4,
        max_turn_seconds=30,
    )
    source = _guard(limits)
    source.start_turn()
    for _ in range(2):
        assert source.check("bash", {"command": "nvidia-smi"}) is None
        source.record("bash", {"command": "nvidia-smi"})

    checkpoint = source.snapshot()
    serialized = json.dumps(checkpoint)
    assert "nvidia-smi" not in serialized

    resumed = _guard(limits)
    assert resumed.restore(checkpoint)
    refusal = resumed.check("bash", {"command": "nvidia-smi"})

    assert refusal is not None
    assert refusal.limit == "identical_calls"
    assert guard_result(refusal)["stop_turn"] is True


def test_loop_guard_rejects_malformed_durable_state() -> None:
    guard = _guard()

    assert not guard.restore(
        {"version": 1, "tool_calls": 100000, "identical_calls": [], "argument_calls": {}}
    )
    invalid_search_count = {
        "version": 1,
        "tool_calls": 0,
        "filesystem_search_calls": 1,
        "identical_calls": [],
        "argument_calls": {},
    }
    assert not guard.restore(invalid_search_count)


@pytest.mark.parametrize(
    "checkpoint",
    [
        None,
        {"version": 2},
        _checkpoint(tool_calls="not-an-int"),
        _checkpoint(elapsed_seconds=object()),
        _checkpoint(identical_calls=None),
        _checkpoint(argument_calls=None),
        _checkpoint(identical_calls=[["fs_glob", "short", 1]]),
        _checkpoint(identical_calls=[["fs_glob", "0" * 64, 0]]),
        _checkpoint(identical_calls=[["fs_glob", "0" * 64, 2]]),
        _checkpoint(identical_calls=[["fs_glob", "0" * 64, object()]]),
        _checkpoint(argument_calls={"short": 1}),
        _checkpoint(argument_calls={"0" * 64: 0}),
        _checkpoint(argument_calls={"0" * 64: 2}),
        _checkpoint(argument_calls={"0" * 64: object()}),
    ],
)
def test_loop_guard_rejects_each_malformed_checkpoint_shape(checkpoint: object) -> None:
    guard = _guard(
        LoopGuardLimits(max_tool_calls=1, max_identical_calls=1, max_repeated_arguments=1)
    )

    assert not guard.restore(checkpoint)


def test_loop_guard_properties_and_registry_clear() -> None:
    conversation_id = uuid.uuid4()
    guard = LoopGuard(conversation_id=conversation_id)
    registry = LoopGuardRegistry()
    registry.get(conversation_id)

    assert guard.conversation_id == conversation_id
    assert guard.limits == LoopGuardLimits()

    registry.clear()
    assert registry.get(conversation_id) is not guard


def test_loop_guard_rejects_checkpoint_counters_over_configured_tool_budget() -> None:
    guard = _guard(
        LoopGuardLimits(max_tool_calls=1, max_identical_calls=1, max_repeated_arguments=1)
    )
    repeated_calls = _checkpoint(
        identical_calls=[["fs_glob", "0" * 64, 1], ["fs_glob", "1" * 64, 1]]
    )
    repeated_arguments = _checkpoint(argument_calls={"0" * 64: 1, "1" * 64: 1})

    assert not guard.restore(repeated_calls)
    assert not guard.restore(repeated_arguments)


def test_the_trip_serializes_to_a_mapping() -> None:
    trip = LoopGuardTrip(reason="Turn over budget.", tool_name=None, limit="turn_seconds")

    assert trip.to_dict() == {
        "code": "LOOP_GUARD_TRIPPED",
        "reason": "Turn over budget.",
        "tool_name": None,
        "limit": "turn_seconds",
    }


def test_the_limits_fall_back_to_the_defaults_without_settings() -> None:
    limits = LoopGuardLimits.from_settings(SimpleNamespace())

    assert limits == LoopGuardLimits()
    assert limits.max_tool_calls == 64
    assert limits.max_identical_calls == 4
    assert limits.max_repeated_arguments == 6
    assert limits.max_turn_seconds == 900.0


def test_the_limits_are_read_from_the_settings() -> None:
    settings = SimpleNamespace(
        deepspace_loop_guard_max_tool_calls=10,
        deepspace_loop_guard_max_identical_calls=2,
        deepspace_loop_guard_max_repeated_arguments=3,
        deepspace_loop_guard_max_turn_seconds=30.0,
    )

    limits = LoopGuardLimits.from_settings(settings)

    assert limits.max_tool_calls == 10
    assert limits.max_identical_calls == 2
    assert limits.max_repeated_arguments == 3
    assert limits.max_turn_seconds == 30.0
