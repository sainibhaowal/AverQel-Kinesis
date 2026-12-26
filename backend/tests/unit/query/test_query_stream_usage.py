from __future__ import annotations

import uuid

import pytest

from app.auth.dependencies import AuthContext
from app.query.services.agent.query_service import QueryService
from app.query.services.synthesis.answer_service import StreamEvent


class FakeAnswerService:
    async def stream_synthesize_events_async(self, **_kwargs):
        yield StreamEvent(event="thinking", data={"text": "Checking the evidence."})
        yield StreamEvent(event="delta", data={"text": "The answer."})
        yield StreamEvent(
            event="usage",
            data={"prompt_tokens": 321, "completion_tokens": 7},
        )


@pytest.mark.unit_no_db
@pytest.mark.asyncio
async def test_query_stream_captures_usage_without_exposing_provider_thinking() -> None:
    service = object.__new__(QueryService)
    service.answer = FakeAnswerService()
    usage: dict[str, int] = {}
    auth = AuthContext(
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        roles=frozenset({"user"}),
        token_id="test-token",
        permissions=frozenset(),
    )

    frames = [
        frame
        async for frame in service._stream_answer_events(
            auth=auth,
            query_text="What does the policy say?",
            query_type="factual",
            retrieved_chunks=[],
            previous_messages=[],
            citations=[],
            provider_candidates=[],
            thinking_enabled=True,
            usage_out=usage,
        )
    ]

    joined = "".join(frames)
    assert "event: thinking" not in joined
    assert "Checking the evidence." not in joined
    assert "event: delta" in joined
    assert "event: usage" not in joined
    assert usage == {"prompt_tokens": 321, "completion_tokens": 7}
