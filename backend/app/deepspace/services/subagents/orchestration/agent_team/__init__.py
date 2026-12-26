"""AgentTeamService package (façade preserving exact class & import parity)."""

from __future__ import annotations

from .execution import AgentTeamServiceExecutionMixin
from .members_and_messages import AgentTeamServiceMembersAndMessagesMixin
from .shared import (
    _ACTIVITY_CHANNELS,
    _ACTIVITY_LOCK,
    _REMOTE_REDIS_CLIENTS,
    _REMOTE_REDIS_LOCK,
    DEFAULT_POLL_INTERVAL_SECONDS,
    DEFAULT_WAIT_SECONDS,
    MAX_MEMBER_NAME_CHARS,
    MAX_MESSAGE_CHARS,
    MAX_PENDING_MESSAGES,
    MAX_PERSONA_CHARS,
    MAX_RESULT_CHARS,
    MAX_TASK_BODY_CHARS,
    MAX_TASK_TITLE_CHARS,
    MEMBER_NAME_PATTERN,
    TEAM_ENABLED,
    TEAM_EVENT_TYPES,
    TEAM_MEMBER_INTERRUPTED,
    TEAM_MEMBER_SPAWNED,
    TEAM_MEMBER_STATE,
    TEAM_MEMBER_STATE_FINISHED,
    TEAM_MEMBER_STATE_IDLE,
    TEAM_MEMBER_STATE_RUNNING,
    TEAM_MEMBER_STATES,
    TEAM_MESSAGE,
    TEAM_MESSAGE_STATE_DELIVERED,
    TEAM_MESSAGE_STATE_QUEUED,
    TEAM_TASK,
    TEAM_TASK_STATE_COMPLETED,
    TEAM_TASK_STATE_IN_PROGRESS,
    TEAM_TASK_STATE_PENDING,
    TEAM_TASK_STATES,
    UTC,
    AgentTeamError,
    Any,
    DeepSpaceSessionEvent,
    DeepSpaceSubagentRun,
    Sequence,
    Session,
    SessionEventStore,
    StaleTaskRevisionError,
    TeamChange,
    TeamMember,
    TeamMemberRecord,
    TeamMessage,
    TeamMessageRecord,
    TeamTask,
    TeamTaskRecord,
    _activity_channel,
    _activity_channel_name,
    _diff,
    _id_list,
    _member_record,
    _message_record,
    _name_list,
    _normalize_member_name,
    _parse_task_id,
    _remote_redis_client,
    _remote_team_subscription,
    _Snapshot,
    _task_record,
    _TeamActivity,
    _tool_filter,
    dataclass,
    datetime,
    field,
    func,
    generate_uuid7_with_fallback,
    notify_team_change,
    re,
    scopes_overlap,
    select,
    threading,
    time,
    timedelta,
    update,
    uuid,
)  # noqa: F401  # noqa: F401  # noqa: F401
from .tasks import AgentTeamServiceTasksMixin


class AgentTeamService(
    AgentTeamServiceMembersAndMessagesMixin,
    AgentTeamServiceTasksMixin,
    AgentTeamServiceExecutionMixin,
):
    """The named teammates, their messages, and their shared task board.

    The reads refresh the rows they return, because a teammate, a message, and
    a task may change while the caller's session is open, and a stale row
    would report a teammate that has already moved on.
    """

    def __init__(self, db: Session) -> None:
        """Create the service.

        Args:
            db: The database session.
        """
        self.db = db
        self.events = SessionEventStore(db)


__all__ = [
    "notify_team_change",
    "DEFAULT_POLL_INTERVAL_SECONDS",
    "DEFAULT_WAIT_SECONDS",
    "MAX_MEMBER_NAME_CHARS",
    "MAX_MESSAGE_CHARS",
    "MAX_PERSONA_CHARS",
    "MAX_TASK_BODY_CHARS",
    "MAX_TASK_TITLE_CHARS",
    "AgentTeamError",
    "AgentTeamService",
    "StaleTaskRevisionError",
    "TeamChange",
    "TeamMemberRecord",
    "TeamMessageRecord",
    "TeamTaskRecord",
]
