"""The named team of one DeepSpace conversation.

A team is a set of named teammates that work the same task as the agent that
created them.  Three durable records carry it: the members, the messages that
travel between them, and the task board they share.

Every operation is scoped to a tenant, a user, and a conversation, so a
teammate, a message, and a task of one conversation are never reachable from
another.  A message for a teammate that is not running is queued instead of
lost, and the teammate receives it when it resumes.

A teammate is a delegated child: the teammate's composition is prepared with
the delegation machinery, so a teammate is built the same way a delegated
child is: the same descriptor, the same provider and model fields, the same
tool filter.  The child run that works the teammate holds the messages that
wait for it, so the subagent worker answers them when the teammate works.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.ids import generate_uuid7_with_fallback
from app.deepspace.models.conversations.session_event import DeepSpaceSessionEvent
from app.deepspace.models.planning.agent_team import (
    TEAM_MEMBER_STATE_FINISHED,
    TEAM_MEMBER_STATE_IDLE,
    TEAM_MEMBER_STATE_RUNNING,
    TEAM_MEMBER_STATES,
    TEAM_MESSAGE_STATE_DELIVERED,
    TEAM_MESSAGE_STATE_QUEUED,
    TEAM_TASK_STATE_COMPLETED,
    TEAM_TASK_STATE_IN_PROGRESS,
    TEAM_TASK_STATE_PENDING,
    TEAM_TASK_STATES,
    TeamMember,
    TeamMessage,
    TeamTask,
)
from app.deepspace.models.planning.subagent import DeepSpaceSubagentRun
from app.deepspace.services.sessions.session_events import (
    TEAM_ENABLED,
    TEAM_MEMBER_INTERRUPTED,
    TEAM_MEMBER_SPAWNED,
    TEAM_MEMBER_STATE,
    TEAM_MESSAGE,
    TEAM_TASK,
    SessionEventStore,
)

#: The longest a teammate name may be.
MAX_MEMBER_NAME_CHARS = 64

#: The longest message body a teammate may receive.
MAX_MESSAGE_CHARS = 20_000

#: The longest persona a teammate may carry.
MAX_PERSONA_CHARS = 4_000

#: The longest task title the board may hold.
MAX_TASK_TITLE_CHARS = 200

#: The longest task body the board may hold.
MAX_TASK_BODY_CHARS = 20_000

#: The longest a waiter waits by default.
DEFAULT_WAIT_SECONDS = 30.0

#: Legacy fallback interval accepted by callers that still pass this argument.
#: Normal waits are event-driven and do not use it.
DEFAULT_POLL_INTERVAL_SECONDS = 0.25

#: The name a member address is written with.
MEMBER_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")

#: The largest number of messages a teammate may have waiting for its turn.
#:
#: The waiting messages are the teammate's own turn queue, so the cap keeps
#: one teammate's queue from growing without bound.
MAX_PENDING_MESSAGES = 20

#: The longest answer a teammate's projection shows.
MAX_RESULT_CHARS = 2_000

TEAM_EVENT_TYPES = frozenset(
    {
        TEAM_ENABLED,
        TEAM_MEMBER_INTERRUPTED,
        TEAM_MEMBER_SPAWNED,
        TEAM_MEMBER_STATE,
        TEAM_MESSAGE,
        TEAM_TASK,
    }
)


@dataclass(slots=True)
class _TeamActivity:
    """One process-local notification channel for a durable team."""

    condition: threading.Condition = field(default_factory=threading.Condition)
    generation: int = 0


_ACTIVITY_LOCK = threading.Lock()
_ACTIVITY_CHANNELS: dict[tuple[uuid.UUID, uuid.UUID, uuid.UUID], _TeamActivity] = {}
_REMOTE_REDIS_LOCK = threading.Lock()
_REMOTE_REDIS_CLIENTS: dict[str, Any] = {}


def _activity_channel_name(
    tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> str:
    """Return the Redis channel for one tenant-scoped team."""
    return f"deepspace:team:{tenant_id}:{user_id}:{conversation_id}"


def _remote_redis_client() -> Any | None:
    """Return the configured Redis client, or None for local-only mode."""
    try:
        from redis import Redis

        from app.core.config import get_settings

        url = str(get_settings().redis_url or "").strip()
        if not url or url.startswith("memory://"):
            return None
        with _REMOTE_REDIS_LOCK:
            client = _REMOTE_REDIS_CLIENTS.get(url)
            if client is None:
                client = Redis.from_url(
                    url,
                    decode_responses=True,
                    socket_connect_timeout=0.2,
                    socket_timeout=0.2,
                )
                _REMOTE_REDIS_CLIENTS[url] = client
            return client
    except Exception:  # noqa: BLE001
        return None


def _remote_team_subscription(
    tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> Any | None:
    """Subscribe to one team's cross-process wake-up channel."""
    client = _remote_redis_client()
    if client is None:
        return None
    try:
        subscription = client.pubsub()
        subscription.subscribe(_activity_channel_name(tenant_id, user_id, conversation_id))
        return subscription
    except Exception:  # noqa: BLE001
        return None


def _activity_channel(
    tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> _TeamActivity:
    """Return the notification channel for one tenant-scoped team."""
    key = (tenant_id, user_id, conversation_id)
    with _ACTIVITY_LOCK:
        channel = _ACTIVITY_CHANNELS.get(key)
        if channel is None:
            channel = _TeamActivity()
            _ACTIVITY_CHANNELS[key] = channel
        return channel


def notify_team_change(
    *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> None:
    """Wake local waiters after a committed team change.

    The database event log remains authoritative. This notification is only a
    low-latency wake-up and is deliberately emitted after commit, so a waiter
    can never observe an uncommitted team state as a successful change.
    """
    channel = _activity_channel(tenant_id, user_id, conversation_id)
    client = _remote_redis_client()
    if client is not None:
        try:
            client.publish(
                _activity_channel_name(tenant_id, user_id, conversation_id),
                "committed",
            )
        except Exception:  # noqa: BLE001
            # The database commit is authoritative. A Redis outage only
            # removes the low-latency cross-process wake-up.
            pass
    with channel.condition:
        channel.generation += 1
        channel.condition.notify_all()


class AgentTeamError(ValueError):
    """A team operation was refused."""


class StaleTaskRevisionError(AgentTeamError):
    """A task update named a revision that is no longer the current one."""


@dataclass(frozen=True, slots=True)
class TeamMemberRecord:
    """One teammate and the composition it runs under."""

    id: uuid.UUID
    name: str
    provider: str | None
    model: str | None
    persona: str | None
    tool_filter: dict[str, list[str]]
    descriptor: dict[str, Any]
    state: str
    child_id: uuid.UUID | None
    created_at: datetime | None
    #: The teammate's last answer, when it has worked.
    result: str | None = None
    #: Whether this record was returned from an idempotent replay.
    replayed: bool = False
    #: The last turn outcome, separate from the current lifecycle state.
    outcome: str = "pending"

    def as_dict(self) -> dict[str, Any]:
        """Return the JSON-serializable projection of this teammate."""
        lifecycle = {
            TEAM_MEMBER_STATE_RUNNING: "running",
            TEAM_MEMBER_STATE_IDLE: "waiting",
            TEAM_MEMBER_STATE_FINISHED: "stopped",
        }.get(self.state, "unknown")
        return {
            "id": str(self.id),
            "name": self.name,
            "provider": self.provider,
            "model": self.model,
            "persona": self.persona,
            "tool_filter": list(self.tool_filter.get("allow", [])),
            "state": self.state,
            "lifecycle": lifecycle,
            "outcome": self.outcome,
            "child_id": str(self.child_id) if self.child_id else None,
            "result": self.result,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "replayed": self.replayed,
        }

    def roster_dict(self) -> dict[str, Any]:
        """Return the compact status projection used for coordination reads."""
        return {
            "id": str(self.id),
            "name": self.name,
            "state": self.state,
            "lifecycle": {
                TEAM_MEMBER_STATE_RUNNING: "running",
                TEAM_MEMBER_STATE_IDLE: "waiting",
                TEAM_MEMBER_STATE_FINISHED: "stopped",
            }.get(self.state, "unknown"),
            "outcome": self.outcome,
            "child_id": str(self.child_id) if self.child_id else None,
        }


@dataclass(frozen=True, slots=True)
class TeamMessageRecord:
    """One message between two members."""

    id: uuid.UUID
    sender: str
    recipient: str
    body: str
    state: str
    created_at: datetime | None
    #: Whether this record was returned from an idempotent replay.
    replayed: bool = False

    def as_dict(self) -> dict[str, Any]:
        """Return the JSON-serializable projection of this message."""
        return {
            "id": str(self.id),
            "from": self.sender,
            "to": self.recipient,
            "body": self.body,
            "state": self.state,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "replayed": self.replayed,
        }


@dataclass(frozen=True, slots=True)
class TeamTaskRecord:
    """One task on the shared board."""

    id: uuid.UUID
    title: str
    body: str
    state: str
    owner: str | None
    revision: int
    depends_on: list[str]
    created_at: datetime | None
    updated_at: datetime | None
    write_scopes: list[str] = field(default_factory=list)
    ready: bool = True
    blocked_by: list[str] = field(default_factory=list)
    write_scope_warnings: list[str] = field(default_factory=list)
    #: Whether this record was returned from an idempotent replay.
    replayed: bool = False

    def as_dict(self) -> dict[str, Any]:
        """Return the JSON-serializable projection of this task."""
        return {
            "id": str(self.id),
            "title": self.title,
            "body": self.body,
            "status": self.state,
            "owner": self.owner,
            "revision": self.revision,
            "depends_on": list(self.depends_on),
            "write_scopes": list(self.write_scopes),
            "ready": self.ready,
            "blocked_by": list(self.blocked_by),
            "write_scope_warnings": list(self.write_scope_warnings),
            "replayed": self.replayed,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


@dataclass(frozen=True, slots=True)
class TeamChange:
    """What changed in a team while a caller waited for it."""

    #: The member, message, and task changes, in the order they were seen.
    changed: list[dict[str, Any]] = field(default_factory=list)
    #: The team's members as they stand after the wait.
    members: list[TeamMemberRecord] = field(default_factory=list)
    #: Whether the wait ran out before anything changed.
    timed_out: bool = False
    #: True when no new committed team revision can produce progress.
    no_progress: bool = False
    #: The latest durable team event sequence observed by the waiter.
    revision: int = 0

    def as_dict(self) -> dict[str, Any]:
        """Return the JSON-serializable projection of this change."""
        return {
            "changed": list(self.changed),
            "members": [member.as_dict() for member in self.members],
            "timed_out": self.timed_out,
            "no_progress": self.no_progress,
            "revision": self.revision,
        }


@dataclass(frozen=True, slots=True)
class _Snapshot:
    """The state of a team at one moment."""

    members: dict[str, tuple[str, str]]
    messages: dict[str, tuple[str, str]]
    tasks: dict[str, tuple[str, str | None, int]]
    member_rows: list[TeamMember] = field(default_factory=list)


def _name_list(value: object) -> list[str]:
    """Read a list of tool names out of a stored filter.

    Args:
        value: The stored value, which may be absent or malformed.

    Returns:
        The names, or an empty list when the value is not a list.
    """
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str) and str(item)]


def _id_list(value: object) -> list[str]:
    """Read a list of task ids out of a stored value.

    Args:
        value: The stored value, which may be absent or malformed.

    Returns:
        The ids, or an empty list when the value is not a list.
    """
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str) and str(item)]


def _tool_filter(raw: object) -> dict[str, list[str]]:
    """Read the tool filter of a teammate.

    Args:
        raw: The stored filter, which may be absent or malformed.

    Returns:
        The ``allow`` and ``deny`` name lists, each possibly empty.
    """
    if not isinstance(raw, dict):
        return {"allow": [], "deny": []}
    return {"allow": _name_list(raw.get("allow")), "deny": _name_list(raw.get("deny"))}


def _member_record(
    member: TeamMember,
    *,
    result: str | None = None,
    replayed: bool = False,
    outcome: str | None = None,
) -> TeamMemberRecord:
    """Project one teammate row.

    Args:
        member: The teammate row.
        result: The teammate's last answer, when it has worked.

    Returns:
        The projected teammate.
    """
    descriptor = member.descriptor if isinstance(member.descriptor, dict) else {}
    return TeamMemberRecord(
        id=member.id,
        name=member.name,
        provider=member.provider,
        model=member.model,
        persona=member.persona,
        tool_filter=_tool_filter(member.tool_filter),
        descriptor=dict(descriptor),
        state=member.state,
        child_id=member.child_id,
        created_at=member.created_at,
        result=result,
        replayed=replayed,
        outcome=outcome
        or ("succeeded" if member.state == TEAM_MEMBER_STATE_FINISHED else "pending"),
    )


def _message_record(message: TeamMessage, *, replayed: bool = False) -> TeamMessageRecord:
    """Project one message row."""
    return TeamMessageRecord(
        id=message.id,
        sender=message.sender,
        recipient=message.recipient,
        body=message.body,
        state=message.state,
        created_at=message.created_at,
        replayed=replayed,
    )


def scopes_overlap(left: str, right: str) -> bool:
    """Whether two normalized directory prefixes overlap on path components."""
    left_scope = left.strip().strip("/")
    right_scope = right.strip().strip("/")
    return (
        left_scope == right_scope
        or left_scope.startswith(f"{right_scope}/")
        or right_scope.startswith(f"{left_scope}/")
    )


def _task_record(
    task: TeamTask,
    *,
    ready: bool = True,
    blocked_by: list[str] | None = None,
    write_scope_warnings: list[str] | None = None,
    replayed: bool = False,
) -> TeamTaskRecord:
    """Project one task row."""
    return TeamTaskRecord(
        id=task.id,
        title=task.title,
        body=task.body,
        state=task.state,
        owner=task.owner,
        revision=int(task.revision or 0),
        depends_on=_id_list(task.depends_on),
        created_at=task.created_at,
        updated_at=task.updated_at,
        write_scopes=_name_list(getattr(task, "write_scopes", None)),
        ready=ready,
        blocked_by=list(blocked_by or []),
        write_scope_warnings=list(write_scope_warnings or []),
        replayed=replayed,
    )


def _normalize_member_name(name: str) -> str:
    """Normalize the name a member is addressed by.

    Args:
        name: The name the caller supplied.

    Returns:
        The normalized name.

    Raises:
        AgentTeamError: When the name is empty, too long, or not a plain
            identifier.
    """
    normalized = str(name or "").strip()
    if not normalized:
        raise AgentTeamError("A teammate needs a name.")
    if len(normalized) > MAX_MEMBER_NAME_CHARS:
        raise AgentTeamError(
            f"A teammate name may be at most {MAX_MEMBER_NAME_CHARS} characters long."
        )
    if not MEMBER_NAME_PATTERN.match(normalized):
        raise AgentTeamError(
            "A teammate name may hold letters, digits, '-' and '_' only, and it starts "
            "with a letter or a digit."
        )
    return normalized


def _parse_task_id(task_id: str) -> uuid.UUID | None:
    """Parse the identity of a task.

    Args:
        task_id: The identity the caller supplied.

    Returns:
        The parsed identity, or None when it is not one.
    """
    try:
        return uuid.UUID(str(task_id).strip())
    except ValueError:
        return None


def _diff(baseline: _Snapshot, current: _Snapshot) -> list[dict[str, Any]]:
    """Report what changed between two snapshots of a team.

    Args:
        baseline: The state the waiter started from.
        current: The state the waiter reads now.

    Returns:
        One entry per change, in the order the records are read.
    """
    changes: list[dict[str, Any]] = []
    for member_id, (name, state) in current.members.items():
        previous_member = baseline.members.get(member_id)
        if previous_member is None:
            changes.append(
                {
                    "kind": "member",
                    "id": member_id,
                    "name": name,
                    "state": state,
                    "action": "added",
                }
            )
        elif previous_member[1] != state:
            changes.append(
                {
                    "kind": "member",
                    "id": member_id,
                    "name": name,
                    "state": state,
                    "action": "state",
                }
            )
    for message_id, (recipient, state) in current.messages.items():
        previous_message = baseline.messages.get(message_id)
        if previous_message is None:
            changes.append(
                {
                    "kind": "message",
                    "id": message_id,
                    "to": recipient,
                    "state": state,
                    "action": "added",
                }
            )
        elif previous_message[1] != state:
            changes.append(
                {
                    "kind": "message",
                    "id": message_id,
                    "to": recipient,
                    "state": state,
                    "action": "state",
                }
            )
    for task_id, (state, owner, revision) in current.tasks.items():
        previous_task = baseline.tasks.get(task_id)
        if previous_task is None:
            changes.append(
                {
                    "kind": "task",
                    "id": task_id,
                    "status": state,
                    "owner": owner,
                    "revision": revision,
                    "action": "added",
                }
            )
        elif previous_task != (state, owner, revision):
            changes.append(
                {
                    "kind": "task",
                    "id": task_id,
                    "status": state,
                    "owner": owner,
                    "revision": revision,
                    "action": "updated",
                }
            )
    return changes


__all__ = [
    "AgentTeamError",
    "Any",
    "DEFAULT_POLL_INTERVAL_SECONDS",
    "DEFAULT_WAIT_SECONDS",
    "DeepSpaceSessionEvent",
    "DeepSpaceSubagentRun",
    "MAX_MEMBER_NAME_CHARS",
    "MAX_MESSAGE_CHARS",
    "MAX_PENDING_MESSAGES",
    "MAX_PERSONA_CHARS",
    "MAX_RESULT_CHARS",
    "MAX_TASK_BODY_CHARS",
    "MAX_TASK_TITLE_CHARS",
    "MEMBER_NAME_PATTERN",
    "Sequence",
    "Session",
    "SessionEventStore",
    "StaleTaskRevisionError",
    "TEAM_ENABLED",
    "TEAM_EVENT_TYPES",
    "TEAM_MEMBER_INTERRUPTED",
    "TEAM_MEMBER_SPAWNED",
    "TEAM_MEMBER_STATE",
    "TEAM_MEMBER_STATES",
    "TEAM_MEMBER_STATE_FINISHED",
    "TEAM_MEMBER_STATE_IDLE",
    "TEAM_MEMBER_STATE_RUNNING",
    "TEAM_MESSAGE",
    "TEAM_MESSAGE_STATE_DELIVERED",
    "TEAM_MESSAGE_STATE_QUEUED",
    "TEAM_TASK",
    "TEAM_TASK_STATES",
    "TEAM_TASK_STATE_COMPLETED",
    "TEAM_TASK_STATE_IN_PROGRESS",
    "TEAM_TASK_STATE_PENDING",
    "TeamChange",
    "TeamMember",
    "TeamMemberRecord",
    "TeamMessage",
    "TeamMessageRecord",
    "TeamTask",
    "TeamTaskRecord",
    "UTC",
    "_ACTIVITY_CHANNELS",
    "_ACTIVITY_LOCK",
    "_REMOTE_REDIS_CLIENTS",
    "_REMOTE_REDIS_LOCK",
    "_Snapshot",
    "_TeamActivity",
    "_activity_channel",
    "_activity_channel_name",
    "_diff",
    "_id_list",
    "_member_record",
    "_message_record",
    "_name_list",
    "_normalize_member_name",
    "_parse_task_id",
    "_remote_redis_client",
    "_remote_team_subscription",
    "_task_record",
    "_tool_filter",
    "dataclass",
    "datetime",
    "field",
    "func",
    "generate_uuid7_with_fallback",
    "notify_team_change",
    "re",
    "scopes_overlap",
    "select",
    "threading",
    "time",
    "timedelta",
    "update",
    "uuid",
]
