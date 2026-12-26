from __future__ import annotations

from .shared import (
    CUSTOM_PRESET_ID,
    CUSTOM_PRESET_PREFIX,
    DEFAULT_PRESET_ID,
    Any,
    PresetNotFoundError,
    PresetResolution,
    PresetSettingsError,
    PresetUnavailableError,
    get_preset,
    is_custom_preset_id,
    list_presets,
    resolve_preset,
)  # noqa: F401  # noqa: F401
from .state import (
    PresetStateService,
)  # noqa: F401


class PresetEnablementService:
    """The agent modes one user may choose.

    A row named for a preset records whether the user's mode selector lists
    it.  An absent row keeps the preset available, so the catalogue the
    deployment ships stays available before the user touches a toggle.  The
    deployment's default preset cannot be hidden, because new conversations
    run with it.
    """

    def __init__(self, db: Any) -> None:
        """Create the service.

        Args:
            db: The database session.
        """
        from sqlalchemy import select

        from app.deepspace.models.automation.preset_enablement import DeepSpacePresetEnablement

        self.db = db
        self._select = select
        self._model = DeepSpacePresetEnablement

    def enabled_map(self, *, tenant_id: Any, user_id: Any) -> dict[str, bool]:
        """Read the enablement state of every preset the catalogue holds.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.

        Returns:
            The catalogue's preset ids, each naming whether the user's mode
            selector lists it.
        """
        tenant = str(tenant_id)
        user = str(user_id)
        from app.deepspace.models.automation.custom_preset import DeepSpaceCustomPreset

        rows = (
            self.db.execute(
                self._select(self._model).where(
                    self._model.tenant_id == tenant,
                    self._model.user_id == user,
                )
            )
            .scalars()
            .all()
        )
        recorded = {str(row.preset_id): bool(row.enabled) for row in rows}
        custom_rows = (
            self.db.execute(
                self._select(DeepSpaceCustomPreset).where(
                    DeepSpaceCustomPreset.tenant_id == tenant,
                    DeepSpaceCustomPreset.user_id == user,
                )
            )
            .scalars()
            .all()
        )
        preset_ids = [preset.id for preset in list_presets()]
        preset_ids.extend(f"{CUSTOM_PRESET_PREFIX}{row.id}" for row in custom_rows)
        return {preset_id: recorded.get(preset_id, True) for preset_id in preset_ids}

    def set_enabled(
        self,
        *,
        tenant_id: Any,
        user_id: Any,
        preset_id: str,
        enabled: bool,
        deployment_default: str | None = None,
    ) -> dict[str, bool]:
        """Record whether the user's mode selector lists one preset.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            preset_id: The preset the toggle names.
            enabled: Whether the mode may be chosen.
            deployment_default: The deployment's configured preset.

        Returns:
            The enablement state of every catalogue preset after the change.

        Raises:
            PresetNotFoundError: When the id is not one the catalogue holds.
            PresetSettingsError: When the deployment's default preset is
                hidden.
        """
        normalized_id = str(preset_id or "").strip().lower()
        if is_custom_preset_id(normalized_id) and normalized_id != CUSTOM_PRESET_ID:
            from app.deepspace.models.automation.custom_preset import DeepSpaceCustomPreset

            custom_exists = self.db.execute(
                self._select(DeepSpaceCustomPreset).where(
                    DeepSpaceCustomPreset.id == normalized_id.removeprefix(CUSTOM_PRESET_PREFIX),
                    DeepSpaceCustomPreset.tenant_id == str(tenant_id),
                    DeepSpaceCustomPreset.user_id == str(user_id),
                )
            ).scalar_one_or_none()
            if custom_exists is None:
                raise PresetNotFoundError(f"Unknown agent preset: {preset_id!r}")
            preset_id = normalized_id
        else:
            preset = get_preset(normalized_id)
            preset_id = preset.id
        if not enabled and preset_id == str(deployment_default or DEFAULT_PRESET_ID):
            raise PresetSettingsError("The deployment's default agent mode cannot be hidden.")
        tenant = str(tenant_id)
        user = str(user_id)
        self.db.commit()
        row = (
            self.db.execute(
                self._select(self._model).where(
                    self._model.tenant_id == tenant,
                    self._model.user_id == user,
                    self._model.preset_id == preset_id,
                )
            )
            .scalars()
            .first()
        )
        if row is None:
            row = self._model(tenant_id=tenant, user_id=user, preset_id=preset_id, enabled=enabled)
            self.db.add(row)
        else:
            row.enabled = enabled
        self.db.commit()
        return self.enabled_map(tenant_id=tenant, user_id=user)

    def unavailable_preset_ids(self, *, tenant_id: Any, user_id: Any) -> frozenset[str]:
        """Read the preset ids the user's mode selector does not list.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.

        Returns:
            The hidden preset ids.
        """
        states = self.enabled_map(tenant_id=tenant_id, user_id=user_id)
        return frozenset(preset_id for preset_id, on in states.items() if not on)

    def assert_preset_available(
        self,
        *,
        tenant_id: Any,
        user_id: Any,
        preset_id: str,
        deployment_default: str | None = None,
    ) -> None:
        """Check a preset may be recorded on a conversation.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            preset_id: The preset the conversation records.
            deployment_default: The deployment's configured preset.

        Raises:
            PresetNotFoundError: When the id is not one the catalogue holds.
            PresetUnavailableError: When the user hid the preset.
        """
        normalized_id = str(preset_id or "").strip().lower()
        if is_custom_preset_id(normalized_id) and normalized_id != CUSTOM_PRESET_ID:
            from app.deepspace.models.automation.custom_preset import DeepSpaceCustomPreset

            custom_row = self.db.execute(
                self._select(DeepSpaceCustomPreset).where(
                    DeepSpaceCustomPreset.id == normalized_id.removeprefix(CUSTOM_PRESET_PREFIX),
                    DeepSpaceCustomPreset.tenant_id == str(tenant_id),
                    DeepSpaceCustomPreset.user_id == str(user_id),
                )
            ).scalar_one_or_none()
            if custom_row is None:
                raise PresetNotFoundError(f"Unknown agent preset: {preset_id!r}")
            preset_name = custom_row.name
            resolved_id = normalized_id
        else:
            preset = get_preset(normalized_id)
            preset_name = preset.name
            resolved_id = preset.id
        hidden = self.unavailable_preset_ids(tenant_id=tenant_id, user_id=user_id)
        if resolved_id in hidden:
            raise PresetUnavailableError(
                f"The agent mode '{preset_name}' is hidden for this account."
            )


def effective_preset_resolution(
    *,
    db: Any,
    tenant_id: Any,
    user_id: Any,
    conversation_id: Any,
    settings: Any = None,
    deployment_default: str | None = None,
) -> PresetResolution:
    """Resolve the preset one conversation runs with.

    The conversation's own preset decides, and the settings it recorded for a
    custom preset are part of that decision.  A conversation that never
    recorded one inherits the default the user chose for new conversations,
    then the deployment's configured preset, so the settings the user edited
    on the preset page apply to every new conversation.

    Args:
        db: The database session.
        tenant_id: The owning tenant.
        user_id: The owning user.
        conversation_id: The conversation the call belongs to.
        settings: The deployment settings in force.
        deployment_default: The deployment's configured preset.

    Returns:
        The effective settings for the conversation.
    """
    service = PresetStateService(db)
    preset_id, custom_settings = service.effective_preset_entry(
        tenant_id=tenant_id,
        user_id=user_id,
        conversation_id=conversation_id,
        deployment_default=deployment_default,
    )
    return resolve_preset(preset_id, settings=settings, custom_settings=custom_settings)
