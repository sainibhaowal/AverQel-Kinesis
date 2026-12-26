from __future__ import annotations

from .shared import (
    DEFAULT_POLL_INTERVAL_SECONDS,
    DEFAULT_WAIT_SECONDS,
    MAX_TASK_BODY_CHARS,
    TEAM_ENABLED,
    TEAM_MEMBER_INTERRUPTED,
    TEAM_MEMBER_STATE_FINISHED,
    TEAM_TASK,
    TEAM_TASK_STATES,
    AgentTeamError,
    DeepSpaceSessionEvent,
    DeepSpaceSubagentRun,
    StaleTaskRevisionError,
    TeamChange,
    TeamMember,
    TeamMemberRecord,
    TeamMessage,
    TeamTask,
    TeamTaskRecord,
    _activity_channel,
    _diff,
    _member_record,
    _name_list,
    _normalize_member_name,
    _parse_task_id,
    _remote_team_subscription,
    _Snapshot,
    notify_team_change,
    select,
    time,
    uuid,
)  # noqa: F401  # noqa: F401  # noqa: F401


class AgentTeamServiceExecutionMixin:
    """Execution mixin for AgentTeamService."""

    def list_tasks(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> list[TeamTaskRecord]:
        """List the tasks on the shared board.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation to read.

        Returns:
            The tasks, oldest first.
        """
        rows = list(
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
        return self._project_tasks(rows)

    def update_task(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        task_id: str,
        revision: int,
        status: str | None = None,
        owner: str | None = None,
        body: str | None = None,
        write_scopes: list[str] | None = None,
        run_id: uuid.UUID | None = None,
        idempotency_key: str | None = None,
    ) -> TeamTaskRecord:
        """Update a task on the shared board.

        The update names the revision it read, and it is refused when that
        revision is no longer the current one, so two members cannot silently
        overwrite each other.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the task belongs to.
            task_id: The id of the task to update.
            revision: The revision the caller read.
            status: The new state of the task.
            owner: The name of the teammate that owns the task.
            body: The new body of the task.
            write_scopes: The new write scopes of the task.
            run_id: The run that updated the task.

        Returns:
            The updated task, at its new revision.

        Raises:
            AgentTeamError: When the task is not a task of the conversation, or
                when the new state is not one the product accepts.
            StaleTaskRevisionError: When the named revision is not the current
                revision of the task.
        """
        task = self._task(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            task_id=task_id,
        )
        if task is None:
            raise AgentTeamError("No task with that id belongs to this conversation.")
        existing_id = self._idempotent_entity_id(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            event_type=TEAM_TASK,
            idempotency_key=idempotency_key,
        )
        if existing_id is not None and existing_id == task.id:
            return self.get_task(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                task_id=str(task.id),
            )
        current_revision = int(task.revision or 0)
        if int(revision) != current_revision:
            raise StaleTaskRevisionError(
                f"The task is at revision {current_revision}, not {int(revision)}. Read the "
                "task again and apply the change to what it says now."
            )
        if status is not None:
            if status not in TEAM_TASK_STATES:
                raise AgentTeamError(f"A task status must be one of {', '.join(TEAM_TASK_STATES)}.")
            task.state = status
        if owner is not None:
            owner_name = str(owner).strip()
            if owner_name:
                self._require_member(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    member_name=owner_name,
                )
            task.owner = owner_name or None
        if body is not None:
            text = str(body).strip()
            if len(text) > MAX_TASK_BODY_CHARS:
                raise AgentTeamError(
                    f"A task body may be at most {MAX_TASK_BODY_CHARS} characters long."
                )
            task.body = text
        if write_scopes is not None:
            task.write_scopes = _name_list(write_scopes)
        task.revision = current_revision + 1
        self._append_task_event(
            task, action="updated", run_id=run_id, idempotency_key=idempotency_key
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

    def interrupt_member(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        member_name: str,
        run_id: uuid.UUID | None = None,
    ) -> TeamMemberRecord:
        """Interrupt a running teammate and set its state to finished.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the teammate belongs to.
            member_name: The name of the teammate to interrupt.
            run_id: The run that asked for the interruption.

        Returns:
            The interrupted teammate record.

        Raises:
            AgentTeamError: When no teammate of that name is in the conversation.
        """
        member = self._require_member(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            member_name=_normalize_member_name(member_name),
        )
        member.state = TEAM_MEMBER_STATE_FINISHED
        if member.child_id:
            child = self.db.execute(
                select(DeepSpaceSubagentRun).where(
                    DeepSpaceSubagentRun.id == member.child_id,
                    DeepSpaceSubagentRun.tenant_id == tenant_id,
                    DeepSpaceSubagentRun.user_id == user_id,
                    DeepSpaceSubagentRun.conversation_id == conversation_id,
                )
            ).scalar_one_or_none()
            if child is not None:
                child.cancel_requested = True
        self._commit_event(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            run_id=run_id,
            event_type=TEAM_MEMBER_INTERRUPTED,
            payload={"member_id": str(member.id), "name": member.name, "state": member.state},
        )
        return _member_record(member)

    def is_team_enabled(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        deployment_default: bool = True,
    ) -> bool:
        """Check whether agent teams are enabled for this conversation."""
        event = (
            self.db.execute(
                select(DeepSpaceSessionEvent)
                .where(
                    DeepSpaceSessionEvent.tenant_id == tenant_id,
                    DeepSpaceSessionEvent.user_id == user_id,
                    DeepSpaceSessionEvent.conversation_id == conversation_id,
                    DeepSpaceSessionEvent.event_type == TEAM_ENABLED,
                )
                .order_by(DeepSpaceSessionEvent.seq.desc())
            )
            .scalars()
            .first()
        )
        if event is not None and isinstance(event.payload, dict) and "enabled" in event.payload:
            return bool(event.payload["enabled"])
        return deployment_default

    def set_team_enabled(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        enabled: bool,
        run_id: uuid.UUID | None = None,
    ) -> bool:
        """Persist whether agent teams are enabled for this conversation."""
        self._commit_event(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            run_id=run_id,
            event_type=TEAM_ENABLED,
            payload={"enabled": bool(enabled)},
        )
        return bool(enabled)

    def _task(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        task_id: str,
    ) -> TeamTask | None:
        """Read one task of a conversation.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the task belongs to.
            task_id: The id of the task.

        Returns:
            The task row, or None when the conversation has no such task.
        """
        parsed = _parse_task_id(task_id)
        if parsed is None:
            return None
        return self.db.execute(
            select(TeamTask)
            .execution_options(populate_existing=True)
            .where(
                TeamTask.id == parsed,
                TeamTask.tenant_id == tenant_id,
                TeamTask.user_id == user_id,
                TeamTask.conversation_id == conversation_id,
            )
        ).scalar_one_or_none()

    def _append_task_event(
        self,
        task: TeamTask,
        *,
        action: str,
        run_id: uuid.UUID | None,
        idempotency_key: str | None = None,
    ) -> None:
        """Record one task change in the conversation's typed log.

        Args:
            task: The task that changed.
            action: ``created`` or ``updated``.
            run_id: The run that changed the task.
        """
        self.events.append(
            tenant_id=task.tenant_id,
            user_id=task.user_id,
            conversation_id=task.conversation_id,
            event_type=TEAM_TASK,
            payload={
                "entity_id": str(task.id),
                "task_id": str(task.id),
                "action": action,
                "status": task.state,
                "owner": task.owner,
                "revision": int(task.revision or 0),
                "idempotency_key": str(idempotency_key or "").strip() or None,
            },
            run_id=run_id,
            tool_name="team_task_update",
        )

    def wait_for_change(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        timeout_seconds: float = DEFAULT_WAIT_SECONDS,
        poll_interval: float = DEFAULT_POLL_INTERVAL_SECONDS,
    ) -> TeamChange:
        """Wait for a committed team change without tight database polling.

        Local writers wake the condition after commit. Configured Redis
        deployments receive the same after-commit signal across workers. The
        durable event revision is checked on a coarse fallback interval only
        when no notifier is available.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation to watch.
            timeout_seconds: How long the wait lasts.
            poll_interval: Legacy fallback interval; it is clamped to at
                least one second and does not control local or Redis
                notifications.

        Returns:
            The change that ended the wait, or an empty change when the wait
            ran out.
        """
        deadline = time.monotonic() + max(0.0, float(timeout_seconds))
        channel = _activity_channel(tenant_id, user_id, conversation_id)
        fallback_seconds = max(1.0, float(poll_interval))
        remote_subscription = _remote_team_subscription(tenant_id, user_id, conversation_id)
        try:
            baseline = self._snapshot(
                tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
            )
            baseline_revision = self._team_revision(
                tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
            )
            observed_generation = channel.generation
            while True:
                current_revision = self._team_revision(
                    tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
                )
                current = self._snapshot(
                    tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
                )
                changes = _diff(baseline, current)
                members = [_member_record(member) for member in current.member_rows]
                if changes or current_revision != baseline_revision:
                    return TeamChange(
                        changed=changes,
                        members=members,
                        timed_out=False,
                        revision=current_revision,
                    )
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return TeamChange(
                        changed=[],
                        members=members,
                        timed_out=True,
                        no_progress=channel.generation == observed_generation,
                        revision=current_revision,
                    )
                if remote_subscription is not None:
                    try:
                        remote_subscription.get_message(
                            ignore_subscribe_messages=True,
                            timeout=min(remaining, 30.0),
                        )
                        observed_generation = channel.generation
                        continue
                    except Exception:  # noqa: BLE001
                        try:
                            remote_subscription.close()
                        except Exception:  # noqa: BLE001
                            pass
                        remote_subscription = None
                # Check the generation while holding the condition before
                # sleeping. A local notification that arrived during the
                # database read therefore cannot be lost.
                with channel.condition:
                    if channel.generation != observed_generation:
                        observed_generation = channel.generation
                        continue
                    channel.condition.wait(timeout=min(remaining, fallback_seconds))
                    observed_generation = channel.generation
        finally:
            if remote_subscription is not None:
                try:
                    remote_subscription.close()
                except Exception:  # noqa: BLE001
                    pass

    def _snapshot(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> _Snapshot:
        """Read the state of a team at one moment.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation to read.

        Returns:
            The snapshot.
        """
        member_rows = (
            self.db.execute(
                select(TeamMember)
                .execution_options(populate_existing=True)
                .where(
                    TeamMember.tenant_id == tenant_id,
                    TeamMember.user_id == user_id,
                    TeamMember.conversation_id == conversation_id,
                )
                .order_by(TeamMember.created_at.asc())
            )
            .scalars()
            .all()
        )
        message_rows = (
            self.db.execute(
                select(TeamMessage)
                .execution_options(populate_existing=True)
                .where(
                    TeamMessage.tenant_id == tenant_id,
                    TeamMessage.user_id == user_id,
                    TeamMessage.conversation_id == conversation_id,
                )
                .order_by(TeamMessage.created_at.asc())
            )
            .scalars()
            .all()
        )
        task_rows = (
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
        return _Snapshot(
            members={str(member.id): (member.name, member.state) for member in member_rows},
            messages={
                str(message.id): (message.recipient, message.state) for message in message_rows
            },
            tasks={
                str(task.id): (task.state, task.owner, int(task.revision or 0))
                for task in task_rows
            },
            member_rows=list(member_rows),
        )
