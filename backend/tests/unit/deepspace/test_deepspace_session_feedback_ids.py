from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from app.deepspace.services.sessions.session_feedback import _feedback_id_from_event

pytestmark = pytest.mark.unit_no_db


def test_feedback_id_uses_valid_persisted_id() -> None:
    persisted_id = uuid4()
    event_id = uuid4()

    assert _feedback_id_from_event({"id": str(persisted_id)}, event_id) == persisted_id


@pytest.mark.parametrize("payload", [{}, {"id": None}, {"id": "not-a-uuid"}])
def test_feedback_id_falls_back_to_the_unique_event_id(payload: dict[str, object]) -> None:
    event_id = UUID("12345678-1234-5678-1234-567812345678")

    assert _feedback_id_from_event(payload, event_id) == event_id
