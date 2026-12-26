from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.deepspace.api.sessions.chats import _visible_conversation_schemas
from app.deepspace.schemas.chats import ConversationSchema


def test_visible_conversation_schemas_excludes_legacy_zero_uuid_row() -> None:
    timestamp = datetime.now(UTC)
    reserved_row = ConversationSchema(
        id=UUID(int=0),
        title="__user_default_preset__",
        kind="deepspace",
        created_at=timestamp,
        updated_at=timestamp,
    )
    actual_chat = ConversationSchema(
        id=uuid4(),
        title="Actual conversation",
        kind="deepspace",
        created_at=timestamp,
        updated_at=timestamp,
    )

    assert _visible_conversation_schemas([reserved_row, actual_chat]) == [actual_chat]
