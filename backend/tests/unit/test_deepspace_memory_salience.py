from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.deepspace.memory.memory_service import MemoryService

pytestmark = pytest.mark.unit_no_db


def test_salience_pre_gate_ignores_code_dumps_and_routine_chatter() -> None:
    code_heavy = (
        "Fix this please:\n```python\n" + "\n".join(f"x_{i} = {i}" for i in range(25)) + "\n```"
    )
    trigger, explicit, _ = MemoryService._salience_pre_gate(code_heavy)
    assert trigger is False
    assert explicit is False

    for msg in ("ok", "yes, continue", "we need to fix this bug in the code"):
        trig, exp, _ = MemoryService._salience_pre_gate(msg)
        assert trig is False
        assert exp is False


def test_salience_pre_gate_triggers_on_rare_insight_and_explicit_intent() -> None:
    trig_idea, exp_idea, _ = MemoryService._salience_pre_gate(
        "My rule for debugging async SQLite locks: always release the write lock before fanning out events."
    )
    assert trig_idea is True
    assert exp_idea is False

    trig_exp, exp_exp, _ = MemoryService._salience_pre_gate(
        "Please remember that I prefer pnpm over npm in this monorepo."
    )
    assert trig_exp is True
    assert exp_exp is True


def test_parse_salience_judge_enforces_threshold_and_safety() -> None:
    raw = """```json
    {"memories": [
      {"key": "low_signal", "value": "User fixed a typo today", "memory_type": "personal_knowledge", "salience": 0.45},
      {"key": "secret_leak", "value": "My API key is sk-1234567890abcdef1234567890", "memory_type": "personal_knowledge", "salience": 0.99},
      {"key": "sqlite_rule", "value": "Release SQLite write locks before event fanout to avoid deadlocks.", "memory_type": "critical_thinking", "tags": ["sqlite", "architecture"], "salience": 0.92}
    ]}
    ```"""
    parsed = MemoryService.parse_salience_judge_response(raw, explicit=False)
    assert parsed is not None
    assert len(parsed) == 1
    assert parsed[0]["key"] == "critical_thinking_sqlite_rule"
    assert parsed[0]["metadata"]["memory_type"] == "critical_thinking"
    assert "sqlite" in parsed[0]["tags"]


def test_consolidate_turn_reinforces_semantic_duplicates() -> None:
    db = MagicMock()
    svc = MemoryService(db)
    svc._embed_text = MagicMock(return_value=[1.0, 0.0, 0.0])  # type: ignore[method-assign]
    existing_mem = SimpleNamespace(
        id="mem-1",
        key="critical_thinking_sqlite_rule",
        value="Release SQLite write locks before event fanout to avoid deadlocks.",
        embedding=[1.0, 0.0, 0.0],
        importance_score=0.80,
        updated_at=datetime.now(UTC),
        metadata_json={},
    )
    db.execute.return_value.scalars.return_value.all.return_value = [existing_mem]

    svc.get_preferences = AsyncMock(  # type: ignore[method-assign]
        return_value={
            "automatic_capture_enabled": True,
            "review_inferred_memories": True,
            "memory_retrieval_enabled": True,
        }
    )
    svc.store_fact = AsyncMock()  # type: ignore[method-assign]

    async def _judge(_msgs):
        return (
            '{"memories": [{"key": "sqlite_lock_rule", '
            '"value": "Release SQLite write locks before event fanout to avoid deadlocks.", '
            '"memory_type": "critical_thinking", "salience": 0.93}]}'
        )

    result = asyncio.run(
        svc.consolidate_turn(
            tenant_id="00000000-0000-0000-0000-000000000001",
            user_id="00000000-0000-0000-0000-000000000002",
            conversation_id="conv-1",
            prompt="Insight: release SQLite write locks before event fanout to avoid deadlocks.",
            llm_judge=_judge,
        )
    )
    assert result is not None
    assert result["status"] == "reinforced"
    assert existing_mem.importance_score == pytest.approx(0.85)
    svc.store_fact.assert_not_awaited()
