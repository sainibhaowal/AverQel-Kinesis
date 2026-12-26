from __future__ import annotations

from .shared import (
    MAX_PENDING_MESSAGES,
    Any,
    DeepSpaceSubagentRun,
    DeepSpaceWorkspaceFile,
    ToolContext,
    _dispatch_child_turn,
    _load_child,
    require_db,
    select,
    update,
    uuid,
)  # noqa: F401  # noqa: F401


def _pending_messages(context: ToolContext, child: DeepSpaceSubagentRun) -> list[dict[str, Any]]:
    """Read the messages that wait for one child's turn.

    The row is read under a lock, so a message that is queued while the
    child's turn claims the queue is neither lost nor answered twice.

    Args:
        context: The calling request's tool context.
        child: The child to read the queue of.

    Returns:
        The queued messages, oldest first.
    """
    raw = (
        require_db(context)
        .execute(
            select(DeepSpaceSubagentRun.pending_messages)
            .where(
                DeepSpaceSubagentRun.id == child.id,
                DeepSpaceSubagentRun.tenant_id == context.auth.tenant_id,
                DeepSpaceSubagentRun.user_id == context.auth.user_id,
                DeepSpaceSubagentRun.conversation_id == context.conversation_id,
            )
            .with_for_update()
        )
        .scalar()
    )
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _store_pending_messages(
    context: ToolContext,
    child: DeepSpaceSubagentRun,
    pending: list[dict[str, Any]],
) -> None:
    """Write the messages that wait for one child's turn.

    Args:
        context: The calling request's tool context.
        child: The child whose queue is written.
        pending: The queued messages.
    """
    require_db(context).execute(
        update(DeepSpaceSubagentRun)
        .where(
            DeepSpaceSubagentRun.id == child.id,
            DeepSpaceSubagentRun.tenant_id == context.auth.tenant_id,
            DeepSpaceSubagentRun.user_id == context.auth.user_id,
            DeepSpaceSubagentRun.conversation_id == context.conversation_id,
        )
        .values(pending_messages=pending)
    )


async def _send_message(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """Deliver a message to a continuable child agent."""
    child = _load_child(context, str(arguments["agent_id"]))
    if child.mode != "continuable":
        return {
            "status": "rejected",
            "agent_id": str(child.id),
            "message": "This child is one-shot; start a continuable child to send it messages.",
        }
    try:
        attachment_ids = list(
            dict.fromkeys(
                uuid.UUID(str(value)) for value in (arguments.get("attachment_file_ids") or [])
            )
        )
    except (TypeError, ValueError, AttributeError):
        return {
            "status": "rejected",
            "agent_id": str(child.id),
            "message": "One or more image attachment references are invalid.",
        }
    if attachment_ids:
        from app.deepspace.services.chat_service import ATTACHMENT_VISION_MIME_TYPES

        files = (
            require_db(context)
            .execute(
                select(DeepSpaceWorkspaceFile).where(
                    DeepSpaceWorkspaceFile.id.in_(attachment_ids),
                    DeepSpaceWorkspaceFile.tenant_id == context.auth.tenant_id,
                    DeepSpaceWorkspaceFile.user_id == context.auth.user_id,
                    DeepSpaceWorkspaceFile.conversation_id == context.conversation_id,
                )
            )
            .scalars()
            .all()
        )
        by_id = {file.id: file for file in files}
        if len(by_id) != len(attachment_ids):
            return {
                "status": "rejected",
                "agent_id": str(child.id),
                "message": "One or more image attachments are unavailable in this conversation.",
            }
        if any(
            str(file.content_type or "").casefold() not in ATTACHMENT_VISION_MIME_TYPES
            for file in files
        ):
            return {
                "status": "rejected",
                "agent_id": str(child.id),
                "message": "Child-message attachments must be supported image files.",
            }
    pending = _pending_messages(context, child)
    if len(pending) >= MAX_PENDING_MESSAGES:
        return {
            "status": "rejected",
            "agent_id": str(child.id),
            "message": f"This child already has {len(pending)} queued messages.",
        }
    message_id = str(uuid.uuid4())
    pending.append(
        {
            "id": message_id,
            "message": str(arguments["message"]),
            "attachment_file_ids": [str(file_id) for file_id in attachment_ids],
        }
    )
    _store_pending_messages(context, child, pending)
    require_db(context).commit()
    dispatched = _dispatch_child_turn(
        context,
        child=child,
    )
    return {
        "status": "delivered",
        "agent_id": str(child.id),
        "message_id": message_id,
        "queued_messages": len(pending),
        "dispatched": dispatched,
        "message": (
            "The message was delivered to the child. If its current model round is still active, "
            "the child can pick it up before a later round; otherwise it runs on the next turn. "
            "Read the answer with get_agent."
        ),
    }
