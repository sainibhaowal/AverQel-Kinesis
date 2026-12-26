"""Shared ephemeral ``/btw`` side-question service for DeepSpace and Query.

Answers quick user side questions using the active conversation's recent
messages (and optional selected snippet / ephemeral follow-up history) in
read-only mode without persisting anything to the main conversation database.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import uuid
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.providers.services.core.registry import ProviderRegistry
from app.providers.services.core.selection_service import ProviderSelectionService
from app.providers.services.core.types import ChatGenerateRequest

__all__ = [
    "BtwHistoryTurn",
    "BtwRequestPayload",
    "MAX_CONTEXT_MESSAGES",
    "MAX_MESSAGE_CHARS",
    "run_ephemeral_btw",
]

MAX_CONTEXT_MESSAGES = 16
MAX_MESSAGE_CHARS = 3_000
MAX_HISTORY_TURNS = 12


class BtwHistoryTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=12_000)


class BtwRequestPayload(BaseModel):
    question: str = Field(min_length=1, max_length=8_000)
    selected_text: str | None = Field(default=None, max_length=12_000)
    history: list[BtwHistoryTurn] = Field(default_factory=list, max_length=MAX_HISTORY_TURNS)


def _format_context_messages(
    context_messages: list[dict[str, Any]],
    *,
    selected_text: str | None,
    surface: str,
) -> str:
    lines: list[str] = [
        f"You are answering an ephemeral /btw side question inside AverQel {surface}.",
        "Answer concisely, accurately, and directly using the conversation context below.",
        "This side exchange is temporary and does not modify the main conversation or workspace.",
    ]
    if context_messages:
        lines.append("\n--- Active Conversation Context ---")
        for msg in context_messages[-MAX_CONTEXT_MESSAGES:]:
            role = str(msg.get("role") or "user").upper()
            content = str(msg.get("content") or "").strip()
            if not content:
                continue
            if len(content) > MAX_MESSAGE_CHARS:
                content = content[:MAX_MESSAGE_CHARS] + "..."
            lines.append(f"[{role}]: {content}")
    if selected_text and selected_text.strip():
        lines.append(f"\n--- Highlighted Snippet ---\n{selected_text.strip()}")
    return "\n".join(lines)


async def run_ephemeral_btw(
    *,
    db: Session,
    settings: Settings,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    question: str,
    context_messages: list[dict[str, Any]],
    selected_text: str | None = None,
    history: list[BtwHistoryTurn] | None = None,
    workspace_id: uuid.UUID | None = None,
    surface: str = "DeepSpace",
) -> dict[str, Any]:
    """Run one ephemeral side question against the active chat provider."""
    cleaned_question = question.strip()
    if not cleaned_question:
        raise HTTPException(status_code=400, detail="Side question must not be empty.")

    selection = ProviderSelectionService(db, settings).resolve_chat(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        actor_user_id=user_id,
        record_audit=False,
    )
    candidates = getattr(selection, "candidates", None) or []
    if not candidates:
        raise HTTPException(
            status_code=503,
            detail="No active chat provider is configured for side questions.",
        )

    candidate = candidates[0]
    provider = ProviderRegistry(settings).get_chat_provider_from_selection(candidate)
    if provider is None:
        raise HTTPException(
            status_code=503,
            detail=f"Chat provider '{candidate.provider_type}' is unavailable.",
        )

    system_prompt = _format_context_messages(
        context_messages,
        selected_text=selected_text,
        surface=surface,
    )
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for turn in (history or [])[-MAX_HISTORY_TURNS:]:
        messages.append({"role": turn.role, "content": turn.content})
    messages.append({"role": "user", "content": cleaned_question})

    request = ChatGenerateRequest(
        model=candidate.model,
        messages=messages,
        temperature=0.2,
        max_tokens=1_500,
        base_url=candidate.base_url or getattr(settings, "llm_api_base_url", ""),
        api_key=candidate.api_key or getattr(settings, "llm_api_key", None),
        metadata={
            "timeout_seconds": float(getattr(settings, "provider_timeout_seconds", 60.0)),
            "httpx_module": importlib.import_module("httpx"),
            "provider_type": candidate.provider_type,
            "ephemeral_btw": True,
        },
    )

    try:
        raw_result = provider.generate(request)
        result = (
            await raw_result
            if inspect.isawaitable(raw_result)
            else await asyncio.to_thread(lambda: raw_result)
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Side question failed: {exc}") from exc

    answer = str(getattr(result, "content", "") or "").strip()
    return {
        "answer": answer,
        "model": candidate.model,
        "provider": candidate.provider_type,
        "ephemeral": True,
    }
