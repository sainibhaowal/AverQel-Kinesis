"""Identity and sequence-allocation guards for the typed session event log."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest

from app.deepspace.services.sessions.session_events import SessionEventStore

pytestmark = pytest.mark.unit_no_db


def test_event_append_rejects_a_conversation_owned_by_another_identity() -> None:
    db = MagicMock()
    db.execute.return_value.scalar_one_or_none.return_value = None
    store = SessionEventStore(db)

    with pytest.raises(ValueError, match="Conversation not found"):
        store.append(
            tenant_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            conversation_id=uuid.uuid4(),
            event_type="turn/start",
        )

    db.add.assert_not_called()


def test_event_append_locks_owned_conversation_before_allocating_sequence() -> None:
    db = MagicMock()
    db.execute.side_effect = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=uuid.uuid4())),
        MagicMock(scalar=MagicMock(return_value=None)),
    ]
    store = SessionEventStore(db)
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    conversation_id = uuid.uuid4()

    event = store.append(
        tenant_id=tenant_id,
        user_id=user_id,
        conversation_id=conversation_id,
        event_type="turn/start",
    )

    assert event.seq == 1
    lock_statement = db.execute.call_args_list[0].args[0]
    assert lock_statement._for_update_arg is not None
    assert tenant_id in lock_statement.compile().params.values()
    assert user_id in lock_statement.compile().params.values()
    assert conversation_id in lock_statement.compile().params.values()
