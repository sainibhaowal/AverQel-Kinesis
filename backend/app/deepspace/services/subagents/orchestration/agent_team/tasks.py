from __future__ import annotations

from .shared import (
    MAX_MESSAGE_CHARS,
    MAX_PENDING_MESSAGES,
    MAX_TASK_BODY_CHARS,
    MAX_TASK_TITLE_CHARS,
    TEAM_MEMBER_STATE_RUNNING,
    TEAM_MESSAGE,
    TEAM_MESSAGE_STATE_DELIVERED,
    TEAM_MESSAGE_STATE_QUEUED,
    TEAM_TASK,
    TEAM_TASK_STATE_COMPLETED,
    TEAM_TASK_STATE_IN_PROGRESS,
    TEAM_TASK_STATE_PENDING,
    UTC,
    AgentTeamError,
    Any,
    DeepSpaceSubagentRun,
    TeamMember,
    TeamMessage,
    TeamMessageRecord,
    TeamTask,
    TeamTaskRecord,
    _id_list,
    _message_record,
    _name_list,
    _normalize_member_name,
    _task_record,
    datetime,
    generate_uuid7_with_fallback,
    notify_team_change,
    scopes_overlap,
    select,
    update,
    uuid,
)  # noqa: F401  # noqa: F401  # noqa: F401


class AgentTeamServiceTasksMixin:
    """Tasks mixin for AgentTeamService."""

    def _member_by_name(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        name: str,
    ) -> TeamMember | None:
        """Read one teammate of a conversation by its name.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the teammate belongs to.
            name: The name of the teammate.

        Returns:
            The teammate row, or None when the conversation has no such
            teammate.
        """
        return self.db.execute(
            select(TeamMember)
            .execution_options(populate_existing=True)
            .where(
                TeamMember.tenant_id == tenant_id,
                TeamMember.user_id == user_id,
                TeamMember.conversation_id == conversation_id,
                TeamMember.name == name,
            )
        ).scalar_one_or_none()

    def _require_member(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        member_name: str,
    ) -> TeamMember:
        """Read one teammate of a conversation, or refuse the operation.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the teammate belongs to.
            member_name: The name of the teammate.

        Returns:
            The teammate row.

        Raises:
            AgentTeamError: When the conversation has no teammate of that name.
        """
        normalized = _normalize_member_name(member_name)
        member = self._member_by_name(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            name=normalized,
        )
        if member is None:
            raise AgentTeamError(f"No teammate named {normalized!r} is in this conversation.")
        return member

    def send_message(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        to_name: str,
        body: str,
        sender: str = "agent",
        run_id: uuid.UUID | None = None,
        idempotency_key: str | None = None,
    ) -> TeamMessageRecord:
        """Send a message to a teammate.

        A message for a teammate that is running is delivered at once.  A
        message for a teammate that is not running is queued, so it waits for
        the teammate instead of being lost.  Either way the message waits in
        the queue of the child run that works the teammate, so the teammate's
        next turn answers it.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the message belongs to.
            to_name: The name of the teammate the message is for.
            body: The message text.
            sender: The name of the sender, or ``agent`` for the agent that
                owns the team.
            run_id: The run that sent the message.
            idempotency_key: Optional stable key used to replay a retried send.

        Returns:
            The recorded message.

        Raises:
            AgentTeamError: When the message has no body, when the body is
                too long, when the teammate already has as many messages
                waiting as it may hold, or when the conversation has no
                teammate of that name.
        """
        text = str(body or "").strip()
        if not text:
            raise AgentTeamError("A message needs a body.")
        if len(text) > MAX_MESSAGE_CHARS:
            raise AgentTeamError(f"A message may be at most {MAX_MESSAGE_CHARS} characters long.")
        member = self._require_member(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            member_name=to_name,
        )
        existing_id = self._idempotent_entity_id(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            event_type=TEAM_MESSAGE,
            idempotency_key=idempotency_key,
        )
        if existing_id is not None:
            existing_message = self.db.execute(
                select(TeamMessage).where(
                    TeamMessage.id == existing_id,
                    TeamMessage.tenant_id == tenant_id,
                    TeamMessage.user_id == user_id,
                    TeamMessage.conversation_id == conversation_id,
                )
            ).scalar_one_or_none()
            if existing_message is not None:
                return _message_record(existing_message, replayed=True)
        pending = self._pending_for_child(member)
        if len(pending) >= MAX_PENDING_MESSAGES:
            raise AgentTeamError(
                f"{member.name} already has {len(pending)} messages waiting for its turn."
            )
        delivered = member.state == TEAM_MEMBER_STATE_RUNNING
        message = TeamMessage(
            id=generate_uuid7_with_fallback(),
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            sender=str(sender or "agent"),
            recipient=member.name,
            body=text,
            state=TEAM_MESSAGE_STATE_DELIVERED if delivered else TEAM_MESSAGE_STATE_QUEUED,
            delivered_at=datetime.now(UTC) if delivered else None,
        )
        self.db.add(message)
        # The teammate's own turn queue is where the message waits, so a
        # message that reaches a teammate that is away is answered when the
        # teammate works rather than being lost.
        self._queue_for_child(member, message)
        self._append_message_event(message, run_id=run_id, idempotency_key=idempotency_key)
        try:
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        notify_team_change(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id)
        return _message_record(message)

    def _pending_for_child(self, member: TeamMember) -> list[dict[str, Any]]:
        """Read the messages that wait for one teammate's turn.

        The child row is read under a row lock, so a message that is queued
        while the teammate's turn claims the queue is not lost.

        Args:
            member: The teammate to read the queue of.

        Returns:
            The queued messages, oldest first.
        """
        if member.child_id is None:
            return []
        raw = self.db.execute(
            select(DeepSpaceSubagentRun.pending_messages)
            .where(
                DeepSpaceSubagentRun.id == member.child_id,
                DeepSpaceSubagentRun.tenant_id == member.tenant_id,
                DeepSpaceSubagentRun.user_id == member.user_id,
                DeepSpaceSubagentRun.conversation_id == member.conversation_id,
            )
            .with_for_update()
        ).scalar()
        if not isinstance(raw, list):
            return []
        return [item for item in raw if isinstance(item, dict)]

    def _queue_for_child(self, member: TeamMember, message: TeamMessage) -> None:
        """Put one message in the queue of the teammate that works a child run.

        Args:
            member: The teammate the message is for.
            message: The message that waits for the teammate.
        """
        if member.child_id is None:
            return
        pending = self._pending_for_child(member)
        pending.append({"id": str(message.id), "message": message.body})
        self.db.execute(
            update(DeepSpaceSubagentRun)
            .where(
                DeepSpaceSubagentRun.id == member.child_id,
                DeepSpaceSubagentRun.tenant_id == member.tenant_id,
            )
            .values(pending_messages=pending)
        )

    def pending_messages(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        member_name: str,
    ) -> list[TeamMessageRecord]:
        """List the messages that wait for a teammate.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the messages belong to.
            member_name: The name of the teammate.

        Returns:
            The queued messages, oldest first.
        """
        return [
            _message_record(message)
            for message in self._queued_rows(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                member_name=member_name,
            )
        ]

    def list_messages(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        limit: int = 100,
    ) -> list[TeamMessageRecord]:
        """List the most recent messages shared by a conversation's team.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation to read.
            limit: The maximum number of recent messages to return.

        Returns:
            Recent messages in chronological order.
        """
        bounded_limit = max(1, min(int(limit), 200))
        rows = (
            self.db.execute(
                select(TeamMessage)
                .execution_options(populate_existing=True)
                .where(
                    TeamMessage.tenant_id == tenant_id,
                    TeamMessage.user_id == user_id,
                    TeamMessage.conversation_id == conversation_id,
                )
                .order_by(TeamMessage.created_at.desc())
                .limit(bounded_limit)
            )
            .scalars()
            .all()
        )
        return [_message_record(message) for message in reversed(rows)]

    def _queued_rows(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        member_name: str,
    ) -> list[TeamMessage]:
        """Read the messages that wait for a teammate.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the messages belong to.
            member_name: The name of the teammate.

        Returns:
            The queued message rows, oldest first.
        """
        normalized = str(member_name or "").strip()
        return list(
            self.db.execute(
                select(TeamMessage)
                .execution_options(populate_existing=True)
                .where(
                    TeamMessage.tenant_id == tenant_id,
                    TeamMessage.user_id == user_id,
                    TeamMessage.conversation_id == conversation_id,
                    TeamMessage.recipient == normalized,
                    TeamMessage.state == TEAM_MESSAGE_STATE_QUEUED,
                )
                .order_by(TeamMessage.created_at.asc())
            )
            .scalars()
            .all()
        )

    def deliver_pending(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        member_name: str,
        run_id: uuid.UUID | None = None,
    ) -> list[TeamMessageRecord]:
        """Deliver the messages that waited for a teammate.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the messages belong to.
            member_name: The name of the teammate.
            run_id: The run that delivered the messages.

        Returns:
            The delivered messages, oldest first.
        """
        rows = self._queued_rows(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            member_name=member_name,
        )
        if not rows:
            return []
        now = datetime.now(UTC)
        for message in rows:
            message.state = TEAM_MESSAGE_STATE_DELIVERED
            message.delivered_at = now
        events: list[tuple[str, dict[str, Any], str | None]] = [
            (
                TEAM_MESSAGE,
                {
                    "entity_id": str(message.id),
                    "message_id": str(message.id),
                    "from": message.sender,
                    "to": message.recipient,
                    "state": message.state,
                },
                "team_send_message",
            )
            for message in rows
        ]
        self._commit_events(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            events=events,
            run_id=run_id,
        )
        return [_message_record(message) for message in rows]

    def _append_message_event(
        self,
        message: TeamMessage,
        *,
        run_id: uuid.UUID | None,
        idempotency_key: str | None = None,
    ) -> None:
        """Record one message in the conversation's typed log.

        Args:
            message: The message that was recorded.
            run_id: The run that sent the message.
        """
        self.events.append(
            tenant_id=message.tenant_id,
            user_id=message.user_id,
            conversation_id=message.conversation_id,
            event_type=TEAM_MESSAGE,
            payload={
                "entity_id": str(message.id),
                "message_id": str(message.id),
                "from": message.sender,
                "to": message.recipient,
                "state": message.state,
                "idempotency_key": str(idempotency_key or "").strip() or None,
            },
            run_id=run_id,
            tool_name="team_send_message",
        )

    def _project_tasks(self, tasks: list[TeamTask]) -> list[TeamTaskRecord]:
        """Enrich a list of tasks with DAG readiness and write scope warnings."""
        tasks_by_id = {str(task.id): task for task in tasks}
        records: list[TeamTaskRecord] = []
        for task in tasks:
            deps = _id_list(task.depends_on)
            uncompleted_deps = [
                dep_id
                for dep_id in deps
                if dep_id in tasks_by_id and tasks_by_id[dep_id].state != TEAM_TASK_STATE_COMPLETED
            ]
            ready = (task.state == TEAM_TASK_STATE_PENDING) and (len(uncompleted_deps) == 0)

            task_scopes = _name_list(getattr(task, "write_scopes", None))
            warnings: list[str] = []
            if task_scopes:
                for other in tasks:
                    if other.id == task.id or other.state != TEAM_TASK_STATE_IN_PROGRESS:
                        continue
                    other_scopes = _name_list(getattr(other, "write_scopes", None))
                    if any(scopes_overlap(s1, s2) for s1 in task_scopes for s2 in other_scopes):
                        warnings.append(f"write scopes overlap with {other.title or str(other.id)}")
            records.append(
                _task_record(
                    task,
                    ready=ready,
                    blocked_by=uncompleted_deps,
                    write_scope_warnings=warnings,
                )
            )
        return records

    def create_task(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        title: str,
        body: str | None = None,
        owner: str | None = None,
        depends_on: list[str] | None = None,
        write_scopes: list[str] | None = None,
        run_id: uuid.UUID | None = None,
        idempotency_key: str | None = None,
    ) -> TeamTaskRecord:
        """Create a task on the shared board.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the task belongs to.
            title: The short title of the task.
            body: What the task is.
            owner: The name of the teammate that owns the task.
            depends_on: The ids of the tasks this one waits for.
            write_scopes: The advisory directory prefixes this task writes to.
            run_id: The run that created the task.

        Returns:
            The created task.

        Raises:
            AgentTeamError: When the title is missing, when the title or the
                body is too long, when the owner is not a teammate of the
                conversation, or when a dependency is not a task of the same
                conversation.
        """
        normalized_title = str(title or "").strip()
        if not normalized_title:
            raise AgentTeamError("A task needs a title.")
        if len(normalized_title) > MAX_TASK_TITLE_CHARS:
            raise AgentTeamError(
                f"A task title may be at most {MAX_TASK_TITLE_CHARS} characters long."
            )
        text = str(body or "").strip()
        if len(text) > MAX_TASK_BODY_CHARS:
            raise AgentTeamError(
                f"A task body may be at most {MAX_TASK_BODY_CHARS} characters long."
            )
        owner_name = str(owner or "").strip() or None
        if owner_name is not None:
            self._require_member(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                member_name=owner_name,
            )
        dependencies = [str(item).strip() for item in (depends_on or []) if str(item).strip()]
        for dependency in dependencies:
            if (
                self._task(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    task_id=dependency,
                )
                is None
            ):
                raise AgentTeamError(f"The task {dependency!r} is not a task of this conversation.")
        scopes = _name_list(write_scopes)
        existing_id = self._idempotent_entity_id(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            event_type=TEAM_TASK,
            idempotency_key=idempotency_key,
        )
        if existing_id is not None:
            existing_task = self.db.execute(
                select(TeamTask).where(
                    TeamTask.id == existing_id,
                    TeamTask.tenant_id == tenant_id,
                    TeamTask.user_id == user_id,
                    TeamTask.conversation_id == conversation_id,
                )
            ).scalar_one_or_none()
            if existing_task is not None:
                return self.get_task(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    task_id=str(existing_task.id),
                )
        task = TeamTask(
            id=generate_uuid7_with_fallback(),
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            title=normalized_title,
            body=text,
            state=TEAM_TASK_STATE_PENDING,
            owner=owner_name,
            revision=1,
            depends_on=dependencies,
            write_scopes=scopes,
        )
        self.db.add(task)
        self._append_task_event(
            task, action="created", run_id=run_id, idempotency_key=idempotency_key
        )
        try:
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        notify_team_change(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id)
        return self.get_task(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            task_id=str(task.id),
        )

    def get_task(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        task_id: str,
    ) -> TeamTaskRecord:
        """Read one task on the shared board with DAG readiness and warnings.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the task belongs to.
            task_id: The id of the task to read.

        Returns:
            The task record.

        Raises:
            AgentTeamError: When the task is not on the shared board.
        """
        all_tasks = list(
            self.db.execute(
                select(TeamTask)
                .execution_options(populate_existing=True)
                .where(
                    TeamTask.tenant_id == tenant_id,
                    TeamTask.user_id == user_id,
                    TeamTask.conversation_id == conversation_id,
                )
                .order_by(TeamTask.created_at.asc())
            )
            .scalars()
            .all()
        )
        target = next((t for t in all_tasks if str(t.id) == str(task_id)), None)
        if target is None:
            raise AgentTeamError(f"No task with id {task_id!r} is on the shared board.")
        projected = self._project_tasks(all_tasks)
        return next(p for p in projected if str(p.id) == str(target.id))
