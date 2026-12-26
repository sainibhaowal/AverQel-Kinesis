from __future__ import annotations

from .shared import (
    MAX_PERSONA_CHARS,
    MAX_RESULT_CHARS,
    TEAM_EVENT_TYPES,
    TEAM_MEMBER_SPAWNED,
    TEAM_MEMBER_STATE,
    TEAM_MEMBER_STATE_IDLE,
    TEAM_MEMBER_STATE_RUNNING,
    TEAM_MEMBER_STATES,
    UTC,
    AgentTeamError,
    Any,
    DeepSpaceSessionEvent,
    DeepSpaceSubagentRun,
    Sequence,
    TeamMember,
    TeamMemberRecord,
    TeamMessageRecord,
    _member_record,
    _name_list,
    _normalize_member_name,
    datetime,
    func,
    generate_uuid7_with_fallback,
    notify_team_change,
    select,
    timedelta,
    uuid,
)  # noqa: F401  # noqa: F401  # noqa: F401


class AgentTeamServiceMembersAndMessagesMixin:
    """Members And Messages mixin for AgentTeamService."""

    def _team_revision(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> int:
        """Read the latest committed team event sequence."""
        revision = self.db.execute(
            select(func.max(DeepSpaceSessionEvent.seq)).where(
                DeepSpaceSessionEvent.tenant_id == tenant_id,
                DeepSpaceSessionEvent.user_id == user_id,
                DeepSpaceSessionEvent.conversation_id == conversation_id,
                DeepSpaceSessionEvent.event_type.in_(TEAM_EVENT_TYPES),
            )
        ).scalar()
        return int(revision or 0)

    def _idempotent_entity_id(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        event_type: str,
        idempotency_key: str | None,
    ) -> uuid.UUID | None:
        """Find an entity created by an earlier request with the same key."""
        key = str(idempotency_key or "").strip()
        if not key:
            return None
        rows = (
            self.db.execute(
                select(DeepSpaceSessionEvent)
                .where(
                    DeepSpaceSessionEvent.tenant_id == tenant_id,
                    DeepSpaceSessionEvent.user_id == user_id,
                    DeepSpaceSessionEvent.conversation_id == conversation_id,
                    DeepSpaceSessionEvent.event_type == event_type,
                )
                .order_by(DeepSpaceSessionEvent.seq.desc())
            )
            .scalars()
            .all()
        )
        for event in rows:
            payload = event.payload if isinstance(event.payload, dict) else {}
            if payload.get("idempotency_key") != key:
                continue
            try:
                return uuid.UUID(str(payload.get("entity_id")))
            except (TypeError, ValueError):
                return None
        return None

    def team_revision(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> int:
        """Return the durable revision used by coordination reads."""
        return self._team_revision(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )

    def _commit_event(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        event_type: str,
        payload: dict[str, Any],
        run_id: uuid.UUID | None = None,
        tool_name: str | None = None,
    ) -> DeepSpaceSessionEvent:
        """Commit one state change and its event, then wake local waiters."""
        try:
            event = self.events.append(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                event_type=event_type,
                payload=payload,
                run_id=run_id,
                tool_name=tool_name,
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        notify_team_change(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id)
        return event

    def _commit_events(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        events: list[tuple[str, dict[str, Any], str | None]],
        run_id: uuid.UUID | None = None,
    ) -> None:
        """Commit several state events atomically and wake local waiters once."""
        if not events:
            return
        try:
            for event_type, payload, tool_name in events:
                self.events.append(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    event_type=event_type,
                    payload=payload,
                    run_id=run_id,
                    tool_name=tool_name,
                )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        notify_team_change(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id)

    def spawn_member(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        name: str,
        provider: str | None = None,
        model: str | None = None,
        reasoning_effort: str | None = None,
        persona: str | None = None,
        tool_filter: list[str] | None = None,
        state: str = TEAM_MEMBER_STATE_IDLE,
        max_members: int | None = None,
        run_id: uuid.UUID | None = None,
        idempotency_key: str | None = None,
    ) -> TeamMemberRecord:
        """Create a named teammate of a conversation.

        The teammate's composition is prepared with the delegation machinery,
        so it carries the same descriptor a delegated child carries and a later
        turn can rebuild it.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the teammate belongs to.
            name: The name the agent addresses the teammate by.
            provider: The provider route the teammate runs under.
            model: The model the teammate runs under.
            persona: The persona that shapes how the teammate works.
            tool_filter: The only tools the teammate may use.
            state: The state the teammate starts in.
            max_members: The largest number of teammates the conversation may
                hold, when the deployment sets one.
            run_id: The run that asked for the teammate.
            idempotency_key: Optional stable key used to replay a retried create.

        Returns:
            The created teammate.

        Raises:
            AgentTeamError: When the name is unusable, when a teammate with
                that name already exists, or when the conversation already
                holds as many teammates as it may.
        """
        normalized_name = _normalize_member_name(name)
        existing_id = self._idempotent_entity_id(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            event_type=TEAM_MEMBER_SPAWNED,
            idempotency_key=idempotency_key,
        )
        if existing_id is not None:
            existing_member = self.db.execute(
                select(TeamMember).where(
                    TeamMember.id == existing_id,
                    TeamMember.tenant_id == tenant_id,
                    TeamMember.user_id == user_id,
                    TeamMember.conversation_id == conversation_id,
                )
            ).scalar_one_or_none()
            if existing_member is not None:
                return _member_record(existing_member, replayed=True)
        if state not in TEAM_MEMBER_STATES:
            raise AgentTeamError(
                f"A teammate state must be one of {', '.join(TEAM_MEMBER_STATES)}."
            )
        existing = self._member_by_name(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            name=normalized_name,
        )
        if existing is not None:
            raise AgentTeamError(
                f"A teammate named {normalized_name!r} is already in this conversation."
            )
        if max_members is not None:
            held = len(
                self.list_members(
                    tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
                )
            )
            if held >= max_members:
                raise AgentTeamError(
                    f"This conversation already holds the maximum of {max_members} teammates."
                )
        allow = _name_list(list(tool_filter or []))
        filter_payload: dict[str, list[str]] = {"allow": allow, "deny": []}
        trimmed_persona = str(persona)[:MAX_PERSONA_CHARS] if persona else None
        descriptor, child_id = self._descriptor(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            name=normalized_name,
            provider=provider,
            model=model,
            reasoning_effort=reasoning_effort,
            persona=trimmed_persona,
            tool_filter=filter_payload,
            run_id=run_id,
        )
        member = TeamMember(
            id=generate_uuid7_with_fallback(),
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            name=normalized_name,
            provider=provider,
            model=model,
            persona=trimmed_persona,
            tool_filter=filter_payload,
            descriptor=descriptor,
            child_id=child_id,
            state=state,
        )
        self.db.add(member)
        self._commit_event(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            event_type=TEAM_MEMBER_SPAWNED,
            payload={
                "entity_id": str(member.id),
                "member_id": str(member.id),
                "name": member.name,
                "provider": member.provider,
                "model": member.model,
                "state": member.state,
                "idempotency_key": str(idempotency_key or "").strip() or None,
            },
            run_id=run_id,
            tool_name="spawn_teammate",
        )
        return _member_record(member)

    def _descriptor(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        name: str,
        provider: str | None,
        model: str | None,
        reasoning_effort: str | None = None,
        persona: str | None,
        tool_filter: dict[str, list[str]],
        run_id: uuid.UUID | None = None,
    ) -> tuple[dict[str, Any], uuid.UUID]:
        """Prepare a teammate's descriptor with the delegation machinery.

        The teammate is described exactly as a delegated child is, so the
        composition that runs it is the one the delegation code already knows.
        The child run carries the run that created the teammate as its
        parent, so the teammate's place in the conversation's delegation tree
        is recorded the same way a delegated child's is.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the teammate belongs to.
            name: The name the agent addresses the teammate by.
            provider: The provider route the teammate runs under.
            model: The model the teammate runs under.
            persona: The persona that shapes how the teammate works.
            tool_filter: The tools the teammate may use.
            run_id: The run that created the teammate.

        Returns:
            The descriptor payload, and the id of the child run that runs the
            teammate.
        """
        from app.deepspace.services.subagents.orchestration.subagent_runner import (
            CHILD_STATUS_IDLE,
            build_child_descriptor,
            new_child_record,
        )

        child = new_child_record(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            parent_run_id=run_id,
            parent_agent_id=None,
            origin="subagent",
            mode="continuable",
            label=name,
            delegation_depth=1,
            agent_provider=provider,
            agent_model=model,
            reasoning_effort=reasoning_effort,
            persona=persona,
            tool_filter=dict(tool_filter),
            # The teammate waits for a message before it works, so it is not
            # running yet.
            status=CHILD_STATUS_IDLE,
        )
        # The child run is what the worker runs, so it is persisted with the
        # teammate.
        self.db.add(child)
        # TeamMember.child_id is a database foreign key, and there is no ORM
        # relationship for SQLAlchemy to use when ordering these inserts.
        # Flush the parent row before spawn_member adds the member row so the
        # atomic state/event commit cannot violate that foreign key.
        self.db.flush([child])
        return build_child_descriptor(child), child.id

    def list_members(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> list[TeamMemberRecord]:
        """List the teammates of a conversation.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation to read.

        Returns:
            The teammates, oldest first.
        """
        rows = (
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
        details = self._member_details(rows)
        return [
            _member_record(
                member,
                result=details.get(member.id, (None, None))[0],
                outcome=details.get(member.id, (None, None))[1],
            )
            for member in rows
        ]

    def _member_details(
        self, members: Sequence[TeamMember]
    ) -> dict[uuid.UUID, tuple[str | None, str | None]]:
        """Read the last answer and outcome of every teammate that has worked.

        The answer lives on the child run that works the teammate, so the
        teammate's projection shows what the teammate last reported.

        Args:
            members: The teammates to read the answers of.

        Returns:
            Answer and outcome pairs, keyed by teammate id.
        """
        members_by_child = {
            member.child_id: member.id for member in members if member.child_id is not None
        }
        if not members_by_child:
            return {}
        rows = self.db.execute(
            select(
                DeepSpaceSubagentRun.id,
                DeepSpaceSubagentRun.result_text,
                DeepSpaceSubagentRun.status,
                DeepSpaceSubagentRun.stop_reason,
                DeepSpaceSubagentRun.cancel_requested,
            ).where(DeepSpaceSubagentRun.id.in_(list(members_by_child)))
        ).all()
        details: dict[uuid.UUID, tuple[str | None, str | None]] = {}
        for child_id, text, status, stop_reason, cancel_requested in rows:
            if child_id not in members_by_child:
                continue
            outcome = "pending"
            if bool(cancel_requested) or str(stop_reason or "") in {"cancelled", "interrupted"}:
                outcome = "cancelled"
            elif str(status or "") == "failed" or str(stop_reason or "") in {
                "failed",
                "error",
                "lease_expired",
            }:
                outcome = "failed"
            elif str(stop_reason or "") == "completed":
                outcome = "succeeded"
            details[members_by_child[child_id]] = (
                str(text)[:MAX_RESULT_CHARS] if text else None,
                outcome,
            )
        return details

    def member_child_id(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        member_name: str,
    ) -> uuid.UUID | None:
        """Read the child run that works one teammate.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the teammate belongs to.
            member_name: The name of the teammate.

        Returns:
            The child run's id, or None when the conversation has no such
            teammate or the teammate has no child run.
        """
        try:
            member = self._require_member(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                member_name=member_name,
            )
        except AgentTeamError:
            return None
        return member.child_id

    def set_member_state(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        member_name: str,
        state: str,
    ) -> TeamMemberRecord:
        """Set the state of a teammate.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the teammate belongs to.
            member_name: The name of the teammate.
            state: ``idle``, ``running``, or ``finished``.

        Returns:
            The teammate as it stands.

        Raises:
            AgentTeamError: When the state is not one the product accepts, or
                when no teammate of that name is in the conversation.
        """
        if state not in TEAM_MEMBER_STATES:
            raise AgentTeamError(
                f"A teammate state must be one of {', '.join(TEAM_MEMBER_STATES)}."
            )
        member = self._require_member(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            member_name=member_name,
        )
        member.state = state
        self._commit_event(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            event_type=TEAM_MEMBER_STATE,
            payload={"member_id": str(member.id), "name": member.name, "state": state},
            tool_name="team_member_state",
        )
        return _member_record(member)

    def resume_member(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        member_name: str,
        run_id: uuid.UUID | None = None,
    ) -> tuple[TeamMemberRecord, list[TeamMessageRecord]]:
        """Resume a teammate and hand it the messages that waited for it.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the teammate belongs to.
            member_name: The name of the teammate.
            run_id: The run that resumed the teammate.

        Returns:
            The resumed teammate and the messages it received.

        Raises:
            AgentTeamError: When no teammate of that name is in the conversation.
        """
        member = self.set_member_state(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            member_name=member_name,
            state=TEAM_MEMBER_STATE_RUNNING,
        )
        delivered = self.deliver_pending(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            member_name=member.name,
            run_id=run_id,
        )
        return member, delivered

    def recover_stale_members(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        stale_after_seconds: int,
    ) -> list[TeamMemberRecord]:
        """Release teammates whose worker lease expired.

        The teammate and child rows, the recovery event, and the worker's
        reusable queue state are committed together. A later dispatch can
        claim the still-pending messages, so a worker crash does not lose
        work or leave the roster permanently running.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the team belongs to.
            stale_after_seconds: The configured worker lease duration.

        Returns:
            The teammates released by this call.
        """
        cutoff = datetime.now(UTC) - timedelta(seconds=max(60, int(stale_after_seconds)))
        members = (
            self.db.execute(
                select(TeamMember)
                .execution_options(populate_existing=True)
                .where(
                    TeamMember.tenant_id == tenant_id,
                    TeamMember.user_id == user_id,
                    TeamMember.conversation_id == conversation_id,
                    TeamMember.state == TEAM_MEMBER_STATE_RUNNING,
                    TeamMember.updated_at < cutoff,
                )
                .with_for_update()
            )
            .scalars()
            .all()
        )
        if not members:
            return []
        events: list[tuple[str, dict[str, Any], str | None]] = []
        recovered: list[TeamMemberRecord] = []
        for member in members:
            child = None
            if member.child_id is not None:
                child = self.db.execute(
                    select(DeepSpaceSubagentRun)
                    .execution_options(populate_existing=True)
                    .where(
                        DeepSpaceSubagentRun.id == member.child_id,
                        DeepSpaceSubagentRun.tenant_id == tenant_id,
                        DeepSpaceSubagentRun.user_id == user_id,
                        DeepSpaceSubagentRun.conversation_id == conversation_id,
                    )
                    .with_for_update()
                ).scalar_one_or_none()
            member.state = TEAM_MEMBER_STATE_IDLE
            if child is not None:
                child.busy = False
                if child.status == "running":
                    child.status = "idle"
                child.stop_reason = "lease_expired"
                child.last_error = "stale_team_worker_recovered"
            events.append(
                (
                    TEAM_MEMBER_STATE,
                    {
                        "entity_id": str(member.id),
                        "member_id": str(member.id),
                        "name": member.name,
                        "state": member.state,
                        "stop_reason": "lease_expired",
                        "recovered": True,
                    },
                    "team_member_state",
                )
            )
            recovered.append(_member_record(member))
        self._commit_events(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            events=events,
        )
        return recovered
