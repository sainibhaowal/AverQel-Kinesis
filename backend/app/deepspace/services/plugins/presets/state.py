from __future__ import annotations

from .shared import (
    CUSTOM_PRESET_ID,
    DEFAULT_PRESET_ID,
    Any,
    Mapping,
    PresetSettingsError,
    custom_preset_from_settings,
    get_preset,
    is_custom_preset_id,
    user_default_conversation_id,
)  # noqa: F401  # noqa: F401


class PresetStateService:
    """The agent preset one conversation runs.

    The preset is recorded in the typed session log as a ``preset/mode``
    event, so it survives a restart by replay and cannot be changed out of
    band.  The deployment's default preset is only the default: the
    conversation's own preset decides.
    """

    def __init__(self, db: Any) -> None:
        """Create the service.

        Args:
            db: The database session.
        """
        from sqlalchemy import select

        from app.deepspace.models.conversations.session_event import DeepSpaceSessionEvent
        from app.deepspace.services.sessions.session_events import PRESET_MODE, SessionEventStore

        self.db = db
        self.events = SessionEventStore(db)
        self._select = select
        self._event_model = DeepSpaceSessionEvent
        self._event_type = PRESET_MODE

    def _last_preset_payload(
        self, *, tenant_id: Any, user_id: Any, conversation_id: Any
    ) -> dict[str, Any] | None:
        """Read the payload of the conversation's last preset event.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation to read.

        Returns:
            The payload, or None when the conversation never recorded one.
        """
        events = (
            self.db.execute(
                self._select(self._event_model)
                .where(
                    self._event_model.tenant_id == tenant_id,
                    self._event_model.user_id == user_id,
                    self._event_model.conversation_id == conversation_id,
                    self._event_model.event_type == self._event_type,
                )
                .order_by(self._event_model.seq.desc())
                .limit(1)
            )
            .scalars()
            .all()
        )
        if not events:
            return None
        payload: object = events[0].payload
        if not isinstance(payload, dict):
            return None
        return payload

    def recorded_preset(self, *, tenant_id: Any, user_id: Any, conversation_id: Any) -> str | None:
        """Read the conversation's last recorded preset.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation to read.

        Returns:
            The recorded preset id, or None when the conversation never
            recorded one.
        """
        payload = self._last_preset_payload(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        if payload is None:
            return None
        preset_id = str(payload.get("preset") or "")
        return preset_id or None

    def recorded_preset_settings(
        self, *, tenant_id: Any, user_id: Any, conversation_id: Any
    ) -> dict[str, Any] | None:
        """Read the settings the conversation recorded for its custom preset.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation to read.

        Returns:
            The recorded settings, or None when the conversation recorded
            none.
        """
        payload = self._last_preset_payload(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        if payload is None:
            return None
        settings = payload.get("settings")
        if not isinstance(settings, dict):
            return None
        return dict(settings)

    def user_default_custom_settings(
        self, *, tenant_id: Any, user_id: Any
    ) -> dict[str, Any] | None:
        """Read the user's saved settings for the built-in Custom mode.

        The user may choose another preset as the default without losing the
        last Custom configuration. Older events that predate the dedicated
        ``custom_settings`` field are also read when they still carry a
        built-in Custom settings payload.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.

        Returns:
            The saved Custom settings, or None when the user has never saved
            them.
        """
        events = (
            self.db.execute(
                self._select(self._event_model)
                .where(
                    self._event_model.tenant_id == tenant_id,
                    self._event_model.user_id == user_id,
                    self._event_model.conversation_id
                    == user_default_conversation_id(tenant_id, user_id),
                    self._event_model.event_type == self._event_type,
                )
                .order_by(self._event_model.seq.desc())
            )
            .scalars()
            .all()
        )
        for event in events:
            payload: object = event.payload
            if not isinstance(payload, dict):
                continue
            preserved = payload.get("custom_settings")
            if isinstance(preserved, dict):
                return dict(preserved)
            if str(payload.get("preset") or "").strip().lower() != CUSTOM_PRESET_ID:
                continue
            settings = payload.get("settings")
            if isinstance(settings, dict):
                return dict(settings)
        return None

    def user_default_preset(self, *, tenant_id: Any, user_id: Any) -> str | None:
        """Read the default preset the user chose for new conversations.

        The choice is recorded on the user-default pseudo-conversation, so
        it survives a restart with the rest of the typed log.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.

        Returns:
            The recorded preset id, or None when the user recorded none.
        """
        payload = self.last_user_default_payload(tenant_id=tenant_id, user_id=user_id)
        if payload is None:
            return None
        preset_id = str(payload.get("preset") or "")
        return preset_id or None

    def last_user_default_payload(self, *, tenant_id: Any, user_id: Any) -> dict[str, Any] | None:
        """Read the payload the user recorded for new conversations.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.

        Returns:
            The payload, or None when the user never recorded one.
        """
        return self._last_preset_payload(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=user_default_conversation_id(tenant_id, user_id),
        )

    def _ensure_user_default_conversation(self, *, tenant_id: Any, user_id: Any) -> None:
        """Create the hidden conversation required by the session-event FK."""
        from sqlalchemy import select

        from app.deepspace.models.conversations.conversation import Conversation

        conversation_id = user_default_conversation_id(tenant_id, user_id)
        existing = self.db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        ).scalar_one_or_none()
        if existing is not None:
            return
        self.db.add(
            Conversation(
                id=conversation_id,
                tenant_id=tenant_id,
                user_id=user_id,
                title="__user_default_preset__",
                kind="agent_preset_default",
            )
        )
        self.db.flush()

    def effective_preset_entry(
        self,
        *,
        tenant_id: Any,
        user_id: Any,
        conversation_id: Any,
        deployment_default: str | None = None,
    ) -> tuple[str, dict[str, Any] | None]:
        """Resolve the preset one conversation runs with, and its settings.

        The conversation's own record decides first.  A conversation that
        never recorded one inherits the default the user chose for new
        conversations, then the deployment's configured preset.  The custom
        settings travel with the record that decided, so a user's default
        custom preset applies to every new conversation that inherits it.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the call belongs to.
            deployment_default: The deployment's configured preset.

        Returns:
            The preset id and the custom settings the deciding record
            carries, or None when it carries none.
        """
        payload = self._last_preset_payload(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        if payload is None:
            payload = self.last_user_default_payload(tenant_id=tenant_id, user_id=user_id)
        if payload is None:
            preset_id = deployment_default or DEFAULT_PRESET_ID
            settings: dict[str, Any] | None = None
        else:
            preset_id = str(payload.get("preset") or "") or (
                deployment_default or DEFAULT_PRESET_ID
            )
            raw_settings = payload.get("settings")
            settings = dict(raw_settings) if isinstance(raw_settings, dict) else None
            # Older conversation-level Custom selections recorded only the
            # preset id.  Use the user's saved Custom settings in that case
            # rather than treating the missing list as permission for every
            # tool.  New selections persist the settings themselves.
            if settings is None and str(preset_id).strip().lower() == CUSTOM_PRESET_ID:
                settings = self.user_default_custom_settings(
                    tenant_id=tenant_id,
                    user_id=user_id,
                )
        return preset_id, settings

    def effective_preset(
        self,
        *,
        tenant_id: Any,
        user_id: Any,
        conversation_id: Any,
        deployment_default: str | None = None,
    ) -> str:
        """Resolve the preset one conversation runs with.

        The conversation's own record decides, then the user's default for
        new conversations, then the deployment's configured preset.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the call belongs to.
            deployment_default: The deployment's configured preset.

        Returns:
            The preset id.
        """
        entry = self.effective_preset_entry(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            deployment_default=deployment_default,
        )
        return entry[0]

    def set_preset(
        self,
        *,
        tenant_id: Any,
        user_id: Any,
        conversation_id: Any,
        preset_id: str,
        custom_settings: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Record the conversation's preset.

        The custom preset's settings are recorded with the preset, so the
        settings the user edited survive a restart and are read back by the
        next turn.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation to change.
            preset_id: The preset to record.
            custom_settings: The settings of the custom preset, when the
                conversation records one.

        Returns:
            The recorded state.

        Raises:
            PresetNotFoundError: When the id is not one the catalogue holds.
            PresetSettingsError: When the recorded settings are not
                acceptable.
        """
        normalized_id = str(preset_id or "").strip().lower()
        if is_custom_preset_id(normalized_id) and normalized_id != CUSTOM_PRESET_ID:
            if custom_settings is None:
                raise PresetSettingsError(
                    "A saved custom preset must provide its persisted settings."
                )
            custom_payload = dict(custom_settings)
            custom_payload["id"] = normalized_id
            preset = custom_preset_from_settings(custom_payload)
        else:
            preset = get_preset(normalized_id)
        if custom_settings is not None and not is_custom_preset_id(preset.id):
            raise PresetSettingsError(
                "Preset settings can only be supplied for the custom agent mode."
            )
        is_user_default = conversation_id == user_default_conversation_id(tenant_id, user_id)
        previous_custom_settings = (
            self.user_default_custom_settings(tenant_id=tenant_id, user_id=user_id)
            if is_user_default
            else None
        )
        payload: dict[str, Any] = {"preset": preset.id}
        if custom_settings is not None and is_custom_preset_id(preset.id):
            # The settings are checked before they are stored, so a stored
            # custom preset always resolves.
            custom_payload = dict(custom_settings)
            custom_payload["id"] = preset.id
            custom_preset_from_settings(custom_payload)
            payload["settings"] = dict(custom_settings)
            if is_user_default and preset.id == CUSTOM_PRESET_ID:
                payload["custom_settings"] = dict(custom_settings)
        elif is_user_default and previous_custom_settings is not None:
            if preset.id == CUSTOM_PRESET_ID:
                # Selecting Custom again without opening the editor must use
                # the last saved Custom configuration for new conversations.
                payload["settings"] = previous_custom_settings
            payload["custom_settings"] = previous_custom_settings
        if is_user_default:
            self._ensure_user_default_conversation(tenant_id=tenant_id, user_id=user_id)
        self.events.append(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            event_type=self._event_type,
            payload=payload,
        )
        self.db.commit()
        return {"preset": preset.id}
