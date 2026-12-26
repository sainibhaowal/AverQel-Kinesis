from __future__ import annotations

from .shared import (
    UTC,
    AgentActivity,
    Any,
    AuditService,
    AuthContext,
    Connector,
    ConnectorSecret,
    ConnectorSecretCrypto,
    ConnectorStatus,
    IngestionService,
    Integration,
    SimpleNamespace,
    StorageQuotaService,
    TodoService,
    _notify_user,
    build_health_report,
    classify_health_status,
    datetime,
    future_iso,
    get_session_factory,
    hashlib,
    logger,
    select,
    text,
    uuid,
)  # noqa: F401  # noqa: F401


class _ConnectorSyncMixin:
    """Cohesive slice of _connector_orch_cls()."""

    @staticmethod
    def _compute_retry_after_at(*, attempt: int | None) -> str | None:
        if attempt is None:
            return None
        delay_seconds = min(15 * 60, max(30, 30 * (2 ** max(0, int(attempt) - 1))))
        return future_iso(delay_seconds)

    @staticmethod
    def _retry_after_seconds(retry_after_at: str | None) -> int | None:
        if not retry_after_at:
            return None
        parsed = _connector_orch_cls()._parse_health_datetime(retry_after_at)
        if parsed is None:
            return None
        remaining = int((parsed - datetime.now(tz=UTC)).total_seconds())
        return max(0, remaining)

    @staticmethod
    def _sync_error_domain(
        *, error_code: str | None, phase: str | None, retryable: bool | None = None
    ) -> str:
        normalized_code = str(error_code or "").strip().lower()
        normalized_phase = str(phase or "").strip().lower()
        if normalized_code in {"credential_decryption_failed"}:
            return "credentials"
        if normalized_code in {"integration_not_found", "integration_service_missing"}:
            return "configuration"
        if normalized_code in {"validation_failed", "invalid_config"}:
            return "validation"
        if normalized_code in {"auth_expired", "unauthorized"}:
            return "authorization"
        if normalized_code in {
            "connectivity_failure",
            "rate_limited",
            "provider_timeout",
            "temporary_failure",
        }:
            return "upstream"
        if normalized_phase in {"credentials"}:
            return "credentials"
        if normalized_phase in {"sync_preflight"}:
            return "health"
        if normalized_phase in {"fetch"}:
            return "fetch"
        if normalized_phase in {"ingest", "finalize", "sync_error"}:
            return "execution" if retryable is not False else "execution"
        return "unknown"

    @staticmethod
    def _is_retryable_connector_error(error_code: str | None) -> bool:
        return str(error_code or "") in {
            "connectivity_failure",
            "rate_limited",
            "provider_timeout",
            "temporary_failure",
        }

    @staticmethod
    def _build_sync_response(
        *,
        status: str,
        message: str,
        run_id: str | None,
        phase: str | None = None,
        attempt: int | None = None,
        duration_ms: int | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
        error_code: str | None = None,
        retryable: bool | None = None,
        retry_after_at: str | None = None,
        health: dict[str, Any] | None = None,
        fallback_snapshot: dict[str, Any] | None = None,
        document_id: Any | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        response: dict[str, Any] = {
            "status": status,
            "message": message,
            "sync": {
                "run_id": run_id,
                "phase": phase,
                "attempt": attempt,
                "duration_ms": duration_ms,
                "started_at": started_at,
                "completed_at": completed_at,
                "error_code": error_code,
                "retryable": retryable,
                "retry_after_at": retry_after_at,
                "retry_after_seconds": _connector_orch_cls()._retry_after_seconds(retry_after_at),
                "error_domain": _connector_orch_cls()._sync_error_domain(
                    error_code=error_code, phase=phase, retryable=retryable
                ),
            },
        }
        if health is not None:
            response["health"] = health
        if fallback_snapshot is not None:
            response["fallback_snapshot"] = fallback_snapshot
        if document_id is not None:
            response["document_id"] = document_id
        if extra:
            nested_sync = extra.pop("sync", None)
            response.update(extra)
            if isinstance(nested_sync, dict):
                response.setdefault("sync", {}).update(nested_sync)
                sync_payload = response.setdefault("sync", {})
                if sync_payload.get("retry_after_at") is not None:
                    sync_payload[
                        "retry_after_seconds"
                    ] = _connector_orch_cls()._retry_after_seconds(
                        str(sync_payload.get("retry_after_at"))
                    )
        return response

    @staticmethod
    def _build_sync_error_metadata(
        *,
        connector: Connector,
        integration_slug: str,
        run_id: str,
        phase: str,
        error_code: str | None,
        retryable: bool | None,
        attempt: int | None = None,
        health: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        metadata: dict[str, Any] = {
            "connector_id": str(connector.id),
            "connector_name": connector.name,
            "integration_slug": integration_slug,
            "run_id": run_id,
            "phase": phase,
            "error_code": error_code,
            "retryable": retryable,
        }
        if attempt is not None:
            metadata["attempt"] = attempt
        metadata["error_domain"] = _connector_orch_cls()._sync_error_domain(
            error_code=error_code, phase=phase, retryable=retryable
        )
        if health is not None:
            metadata["health"] = health
        return metadata

    def _write_sync_audit_event(
        self,
        *,
        connector: Connector,
        integration_slug: str,
        run_id: str,
        phase: str,
        status: str,
        attempt: int | None = None,
        error_code: str | None = None,
        retryable: bool | None = None,
        retry_after_at: str | None = None,
        duration_ms: int | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        details: dict[str, Any] = {
            "connector_id": str(connector.id),
            "connector_name": connector.name,
            "integration_slug": integration_slug,
            "run_id": run_id,
            "phase": phase,
            "status": status,
            "attempt": attempt,
            "error_code": error_code,
            "retryable": retryable,
            "retry_after_at": retry_after_at,
            "retry_after_seconds": self._retry_after_seconds(retry_after_at),
            "duration_ms": duration_ms,
            "error_domain": self._sync_error_domain(
                error_code=error_code, phase=phase, retryable=retryable
            ),
            **dict(extra or {}),
        }
        self.audit.write_event(
            tenant_id=connector.tenant_id,
            actor_user_id=connector.user_id,
            action="connector_sync",
            resource_type="connector",
            resource_id=str(connector.id),
            status=status,
            details=details,
        )

    @staticmethod
    def _runtime_connector_with_secrets(
        *,
        connector: Connector,
        runtime_secret_values: dict[str, str],
    ) -> Any:
        runtime_config = dict(connector.config or {})
        runtime_config.update(runtime_secret_values)
        return SimpleNamespace(
            id=connector.id,
            tenant_id=connector.tenant_id,
            user_id=connector.user_id,
            integration_id=connector.integration_id,
            collection_id=connector.collection_id,
            name=connector.name,
            status=connector.status,
            config=runtime_config,
            sync_frequency=connector.sync_frequency,
            last_sync_at=connector.last_sync_at,
            next_sync_at=connector.next_sync_at,
            last_error=connector.last_error,
            error_count=connector.error_count,
            created_at=connector.created_at,
            updated_at=connector.updated_at,
            integration=connector.integration,
            secrets=connector.secrets,
        )

    def sync_connector(
        self,
        connector_id: uuid.UUID,
        tenant_id: uuid.UUID,
        progress_callback: Any | None = None,
        attempt: int = 1,
    ) -> dict[str, Any]:
        """
        Run a single connector sync with automated secret decryption.
        Uses a fresh session for background task stability.
        """
        with get_session_factory()() as session:
            self.session = session
            self.audit = AuditService(session)
            session.execute(text("SET ROLE aks_app"))
            self._apply_tenant_context(session, tenant_id)
            sync_run_id = str(uuid.uuid4())
            sync_started_at = datetime.now(tz=UTC)
            integration_slug = "unknown"

            def sync_elapsed_ms() -> int:
                return int((datetime.now(tz=UTC) - sync_started_at).total_seconds() * 1000)

            connector = self.session.get(Connector, connector_id)
            if not connector:
                logger.error(f"Sync failed: Connector {connector_id} not found")
                return self._build_sync_response(
                    status="error",
                    message="Connector not found",
                    run_id=sync_run_id,
                    phase="start",
                    duration_ms=sync_elapsed_ms(),
                    started_at=sync_started_at.isoformat(),
                    completed_at=datetime.now(tz=UTC).isoformat(),
                )

            logger.info(f"🚀 [Sync Start] {connector.name} ({connector_id})")
            self._write_sync_audit_event(
                connector=connector,
                integration_slug=integration_slug,
                run_id=sync_run_id,
                phase="start",
                status="started",
                attempt=attempt,
                extra={"connector_status": connector.status.value},
            )
            self._emit_progress(
                progress_callback,
                phase="start",
                message=f"Starting sync for {connector.name}.",
                connector_id=str(connector.id),
                connector_name=connector.name,
                run_id=sync_run_id,
            )

            integration = self.session.get(Integration, connector.integration_id)
            if not integration:
                connector.status = ConnectorStatus.ERROR
                connector.last_error = "Integration not found"
                self._update_sync_checkpoint(
                    connector=connector,
                    integration_slug="unknown",
                    run_id=sync_run_id,
                    phase="start",
                    status="failed",
                    error_code="integration_not_found",
                    error_message="Integration not found",
                    retryable=False,
                    attempt=attempt,
                    extra={
                        "started_at": sync_started_at.isoformat(),
                        "duration_ms": sync_elapsed_ms(),
                    },
                )
                self.session.commit()
                self._write_sync_audit_event(
                    connector=connector,
                    integration_slug="unknown",
                    run_id=sync_run_id,
                    phase="start",
                    status="error",
                    attempt=attempt,
                    error_code="integration_not_found",
                    retryable=False,
                    duration_ms=sync_elapsed_ms(),
                )
                return self._build_sync_response(
                    status="error",
                    message="Integration not found",
                    run_id=sync_run_id,
                    phase="start",
                    duration_ms=sync_elapsed_ms(),
                    started_at=sync_started_at.isoformat(),
                    completed_at=datetime.now(tz=UTC).isoformat(),
                )
            integration_slug = integration.slug
            self._log_activity(
                tenant_id=connector.tenant_id,
                activity_type="heartbeat",
                description=f"Connector heartbeat for {connector.name}.",
                source=integration.slug,
                metadata={
                    "phase": "start",
                    "connector_id": str(connector.id),
                    "integration_slug": integration.slug,
                    "connector_name": connector.name,
                    "status": connector.status.value,
                    "run_id": sync_run_id,
                },
            )

            # Update status to syncing immediately
            connector.status = ConnectorStatus.SYNCING
            connector.last_error = None
            self.session.flush()
            self._update_sync_checkpoint(
                connector=connector,
                integration_slug=integration.slug,
                run_id=sync_run_id,
                phase="credentials",
                status="running",
                attempt=attempt,
                extra={"started_at": sync_started_at.isoformat()},
            )
            self._emit_progress(
                progress_callback,
                phase="credentials",
                message=f"Decrypting credentials for {connector.name}.",
                connector_id=str(connector.id),
                integration_slug=integration.slug,
                run_id=sync_run_id,
            )

            # Decrypt and inject secrets into connector config
            try:
                stmt = select(ConnectorSecret).where(ConnectorSecret.connector_id == connector_id)
                secrets = self.session.execute(stmt).scalars().all()
                runtime_secret_values: dict[str, str] = {}
                if secrets:
                    crypto = ConnectorSecretCrypto()
                    for secret in secrets:
                        decrypted = crypto.decrypt(
                            ciphertext=secret.secret_ciphertext,
                            nonce=secret.secret_nonce,
                            kid=secret.secret_kid,
                            aad=str(connector.tenant_id).encode(),
                        )
                        runtime_secret_values[secret.secret_type] = decrypted.decode()
                runtime_connector = self._runtime_connector_with_secrets(
                    connector=connector,
                    runtime_secret_values=runtime_secret_values,
                )
            except Exception as secret_err:
                logger.error(
                    f"Failed to decrypt secrets for connector {connector_id}: {secret_err}"
                )
                self._update_sync_checkpoint(
                    connector=connector,
                    integration_slug=integration.slug,
                    run_id=sync_run_id,
                    phase="credentials",
                    status="failed",
                    error_code="credential_decryption_failed",
                    error_message="Invalid connector credentials",
                    retryable=False,
                    attempt=attempt,
                    extra={
                        "started_at": sync_started_at.isoformat(),
                        "duration_ms": sync_elapsed_ms(),
                    },
                )
                connector.status = ConnectorStatus.ERROR
                connector.last_error = "Decryption failure: Invalid credentials"
                self.session.commit()
                self._write_sync_audit_event(
                    connector=connector,
                    integration_slug=integration.slug,
                    run_id=sync_run_id,
                    phase="credentials",
                    status="error",
                    attempt=attempt,
                    error_code="credential_decryption_failed",
                    retryable=False,
                    duration_ms=sync_elapsed_ms(),
                )
                self._emit_progress(
                    progress_callback,
                    phase="error",
                    message=f"Failed to decrypt credentials for {connector.name}.",
                    connector_id=str(connector.id),
                    integration_slug=integration.slug,
                    run_id=sync_run_id,
                )
                return self._build_sync_response(
                    status="error",
                    message="Failed to decrypt credentials",
                    run_id=sync_run_id,
                    phase="credentials",
                    duration_ms=sync_elapsed_ms(),
                    started_at=sync_started_at.isoformat(),
                    completed_at=datetime.now(tz=UTC).isoformat(),
                    error_code="credential_decryption_failed",
                    retryable=False,
                    health=connector.health_contract(),
                )

            service_cls = self._REGISTRY.get(integration.slug)
            if not service_cls:
                connector.status = ConnectorStatus.ERROR
                connector.last_error = (
                    f"No service implementation for integration: {integration.slug}"
                )
                self._update_sync_checkpoint(
                    connector=connector,
                    integration_slug=integration.slug,
                    run_id=sync_run_id,
                    phase="start",
                    status="failed",
                    error_code="integration_service_missing",
                    error_message=connector.last_error,
                    retryable=False,
                    attempt=attempt,
                    extra={
                        "started_at": sync_started_at.isoformat(),
                        "duration_ms": sync_elapsed_ms(),
                    },
                )
                self.session.commit()
                self._write_sync_audit_event(
                    connector=connector,
                    integration_slug=integration.slug,
                    run_id=sync_run_id,
                    phase="start",
                    status="error",
                    attempt=attempt,
                    error_code="integration_service_missing",
                    retryable=False,
                    duration_ms=sync_elapsed_ms(),
                )
                return self._build_sync_response(
                    status="error",
                    message=f"No service implementation for integration: {integration.slug}",
                    run_id=sync_run_id,
                    phase="start",
                    duration_ms=sync_elapsed_ms(),
                    started_at=sync_started_at.isoformat(),
                    completed_at=datetime.now(tz=UTC).isoformat(),
                )

            service = service_cls(runtime_connector, self.session)
            todo_service = TodoService(self.session)

            try:
                health = self._run_health_check(
                    connector=connector,
                    integration_slug=integration.slug,
                    service=service,
                    phase="sync_preflight",
                )
                if not health["healthy"]:
                    retryable = self._is_retryable_connector_error(
                        health.get("last_error_code") or health.get("error_code")
                    )
                    self._update_sync_checkpoint(
                        connector=connector,
                        integration_slug=integration.slug,
                        run_id=sync_run_id,
                        phase="sync_preflight",
                        status="blocked",
                        error_code=health.get("last_error_code") or health.get("error_code"),
                        error_message=health.get("last_error_message")
                        or health.get("error_message"),
                        retryable=retryable,
                        attempt=attempt,
                        retry_after_at=(health.get("circuit_open_until") if retryable else None),
                        extra={
                            "started_at": sync_started_at.isoformat(),
                            "duration_ms": sync_elapsed_ms(),
                        },
                    )
                    connector.status = (
                        ConnectorStatus.ERROR
                        if health["status"] == "auth_expired"
                        else ConnectorStatus.PAUSED
                    )
                    connector.error_count = int(health.get("consecutive_failures") or 0)
                    connector.last_error = (
                        health.get("last_error_message")
                        or health.get("error_message")
                        or connector.last_error
                    )
                    self.session.commit()
                    self._write_sync_audit_event(
                        connector=connector,
                        integration_slug=integration.slug,
                        run_id=sync_run_id,
                        phase="sync_preflight",
                        status="blocked",
                        attempt=attempt,
                        error_code=health.get("last_error_code") or health.get("error_code"),
                        retryable=retryable,
                        retry_after_at=(health.get("circuit_open_until") if retryable else None),
                        duration_ms=sync_elapsed_ms(),
                    )
                    self._log_activity(
                        tenant_id=connector.tenant_id,
                        activity_type="error",
                        description=f"Connector health check blocked sync for {connector.name}.",
                        source=integration.slug,
                        metadata={
                            "phase": "sync_preflight",
                            "connector_id": str(connector.id),
                            "integration_slug": integration.slug,
                            "connector_name": connector.name,
                            "health": health,
                        },
                    )
                    self._emit_progress(
                        progress_callback,
                        phase="blocked",
                        message=f"Health check blocked sync for {connector.name}.",
                        connector_id=str(connector.id),
                        integration_slug=integration.slug,
                        run_id=sync_run_id,
                    )
                    return self._build_sync_response(
                        status=health["status"],
                        message=health.get("last_error_message")
                        or health.get("error_message")
                        or f"Health check blocked sync for {connector.name}",
                        run_id=sync_run_id,
                        phase="sync_preflight",
                        duration_ms=sync_elapsed_ms(),
                        started_at=sync_started_at.isoformat(),
                        completed_at=datetime.now(tz=UTC).isoformat(),
                        error_code=health.get("last_error_code") or health.get("error_code"),
                        retryable=retryable,
                        health=health,
                        fallback_snapshot=self._last_success_snapshot(connector),
                        extra={
                            "sync": {
                                "retry_after_at": (
                                    health.get("circuit_open_until") if retryable else None
                                )
                            }
                        },
                    )
            except Exception as exc:
                health_status, error_code = classify_health_status(exception=exc)
                self._update_sync_checkpoint(
                    connector=connector,
                    integration_slug=integration.slug,
                    run_id=sync_run_id,
                    phase="sync_preflight",
                    status="failed",
                    error_code=error_code,
                    error_message=str(exc),
                    retryable=self._is_retryable_connector_error(error_code),
                    attempt=attempt,
                    retry_after_at=(
                        self._compute_retry_after_at(attempt=1)
                        if self._is_retryable_connector_error(error_code)
                        else None
                    ),
                    extra={
                        "health_status": health_status,
                        "started_at": sync_started_at.isoformat(),
                        "duration_ms": sync_elapsed_ms(),
                    },
                )
                connector.status = ConnectorStatus.ERROR
                connector.last_error = str(exc)
                self.session.commit()
                self._write_sync_audit_event(
                    connector=connector,
                    integration_slug=integration.slug,
                    run_id=sync_run_id,
                    phase="sync_preflight",
                    status="error",
                    attempt=attempt,
                    error_code=error_code,
                    retryable=self._is_retryable_connector_error(error_code),
                    retry_after_at=(
                        self._compute_retry_after_at(attempt=1)
                        if self._is_retryable_connector_error(error_code)
                        else None
                    ),
                    duration_ms=sync_elapsed_ms(),
                    extra={"health_status": health_status},
                )
                self._emit_progress(
                    progress_callback,
                    phase="error",
                    message=f"Validation failed for {connector.name}.",
                    connector_id=str(connector.id),
                    integration_slug=integration.slug,
                    run_id=sync_run_id,
                )
                snapshot = self._last_success_snapshot(connector)
                return self._build_sync_response(
                    status="stale" if snapshot else "error",
                    message=f"Validation failed for {connector.name}",
                    run_id=sync_run_id,
                    phase="sync_preflight",
                    duration_ms=sync_elapsed_ms(),
                    started_at=sync_started_at.isoformat(),
                    completed_at=datetime.now(tz=UTC).isoformat(),
                    error_code=error_code,
                    retryable=self._is_retryable_connector_error(error_code),
                    health=connector.health_contract(),
                    fallback_snapshot=snapshot,
                    extra={
                        "sync": {
                            "retry_after_at": (
                                self._compute_retry_after_at(attempt=1)
                                if self._is_retryable_connector_error(error_code)
                                else None
                            )
                        }
                    },
                )

            # Update status to syncing
            connector.status = ConnectorStatus.SYNCING
            self.session.flush()

            try:
                logger.info(f"📡 [{connector.name}] Phase 1: Fetching intelligence from source...")
                self._emit_progress(
                    progress_callback,
                    phase="fetch",
                    message=f"Fetching source data from {integration.slug}.",
                    connector_id=str(connector.id),
                    integration_slug=integration.slug,
                    run_id=sync_run_id,
                )
                self._update_sync_checkpoint(
                    connector=connector,
                    integration_slug=integration.slug,
                    run_id=sync_run_id,
                    phase="fetch",
                    status="running",
                    attempt=attempt,
                    extra={"started_at": sync_started_at.isoformat()},
                )
                result: dict[str, Any] | None = None
                max_attempts = 2
                for attempt in range(1, max_attempts + 1):
                    try:
                        self._update_sync_checkpoint(
                            connector=connector,
                            integration_slug=integration.slug,
                            run_id=sync_run_id,
                            phase="fetch",
                            status="running",
                            attempt=attempt,
                        )
                        result = service.sync()
                        break
                    except Exception as sync_exc:
                        failure_status, failure_code = classify_health_status(
                            exception=sync_exc, message=str(sync_exc)
                        )
                        retryable = self._is_retryable_connector_error(failure_code)
                        retry_after_at = (
                            self._compute_retry_after_at(attempt=attempt + 1)
                            if retryable and attempt < max_attempts
                            else None
                        )
                        self._update_sync_checkpoint(
                            connector=connector,
                            integration_slug=integration.slug,
                            run_id=sync_run_id,
                            phase="fetch",
                            status=(
                                "retrying" if retryable and attempt < max_attempts else "failed"
                            ),
                            attempt=attempt,
                            error_code=failure_code,
                            error_message=str(sync_exc),
                            retryable=retryable,
                            retry_after_at=retry_after_at,
                            extra={
                                "health_status": failure_status,
                                "started_at": sync_started_at.isoformat(),
                                "duration_ms": sync_elapsed_ms(),
                            },
                        )
                        if not retryable or attempt >= max_attempts:
                            raise
                if result is None:
                    raise RuntimeError("connector sync did not return a result")

                if result.get("status") == "error":
                    raise ValueError(result.get("message", "Source fetch failed"))

                if result.get("status") == "skipped":
                    logger.info(f"✅ [{connector.name}] Sync skipped: No new content found.")
                    self._emit_progress(
                        progress_callback,
                        phase="skipped",
                        message=f"No new content found for {connector.name}.",
                        connector_id=str(connector.id),
                        run_id=sync_run_id,
                        attempt=attempt,
                    )
                    self._log_activity(
                        tenant_id=connector.tenant_id,
                        activity_type="sync",
                        description=f"Sync skipped for {connector.name}.",
                        source=integration.slug,
                        metadata={
                            "phase": "skipped",
                            "connector_id": str(connector.id),
                            "integration_slug": integration.slug,
                            "connector_name": connector.name,
                        },
                    )
                    connector.status = ConnectorStatus.ACTIVE
                    connector.last_sync_at = datetime.now(tz=UTC)
                    self._update_sync_checkpoint(
                        connector=connector,
                        integration_slug=integration.slug,
                        run_id=sync_run_id,
                        phase="skipped",
                        status="completed",
                        attempt=attempt,
                        extra={
                            "started_at": sync_started_at.isoformat(),
                            "duration_ms": sync_elapsed_ms(),
                        },
                    )
                    self._write_sync_audit_event(
                        connector=connector,
                        integration_slug=integration.slug,
                        run_id=sync_run_id,
                        phase="skipped",
                        status="success",
                        attempt=attempt,
                        duration_ms=sync_elapsed_ms(),
                    )
                    self.session.commit()
                    return self._build_sync_response(
                        status="skipped",
                        message=str(result.get("message") or "No new content found."),
                        run_id=sync_run_id,
                        phase="skipped",
                        attempt=attempt,
                        duration_ms=sync_elapsed_ms(),
                        started_at=sync_started_at.isoformat(),
                        completed_at=datetime.now(tz=UTC).isoformat(),
                        health=connector.health_contract(),
                        extra=dict(result),
                    )

                # Trigger ingestion if sync was successful and returned content
                if result.get("status") == "success" and result.get("payload"):
                    logger.info(
                        f"🧠 [{connector.name}] Phase 2: Embedding & Ingesting into DeepSpace..."
                    )
                    self._update_sync_checkpoint(
                        connector=connector,
                        integration_slug=integration.slug,
                        run_id=sync_run_id,
                        phase="ingest",
                        status="running",
                        extra={"started_at": sync_started_at.isoformat()},
                    )
                    self._emit_progress(
                        progress_callback,
                        phase="ingest",
                        message=f"Ingesting synced content from {connector.name} into DeepSpace.",
                        connector_id=str(connector.id),
                        run_id=sync_run_id,
                        attempt=attempt,
                    )
                    ingestion = IngestionService(self.session, self.settings)
                    payload = result.get("payload")
                    if isinstance(payload, str):
                        payload = payload.encode("utf-8")
                    if not isinstance(payload, bytes):
                        raise TypeError("connector sync payload must be bytes")

                    # Create auth context for ingestion as the connector owner
                    auth = AuthContext(
                        tenant_id=connector.tenant_id,
                        user_id=connector.user_id,
                        roles=frozenset(["user"]),
                        token_id=f"sync-{connector.id}-{datetime.now(tz=UTC).timestamp()}",
                    )

                    upload_res = ingestion.upload_document(
                        auth=auth,
                        idempotency_key=f"sync-{connector.id}-{result.get('hash', 'unhashed')}",
                        filename=result.get("filename", "sync_document.md"),
                        content_type="text/markdown",
                        payload=payload,
                        connector_id=connector.id,
                    )

                    logger.info(f"✨ [{connector.name}] Phase 3: Finalizing index...")
                    self._emit_progress(
                        progress_callback,
                        phase="finalize",
                        message=f"Finalizing index updates for {connector.name}.",
                        connector_id=str(connector.id),
                        document_id=str(upload_res.document_id),
                        run_id=sync_run_id,
                        attempt=attempt,
                    )
                    connector.status = ConnectorStatus.ACTIVE
                    connector.last_sync_at = datetime.now(tz=UTC)
                    connector.config["last_content_hash"] = result.get("hash")
                    self._persist_success_snapshot(
                        connector=connector,
                        integration_slug=integration.slug,
                        result=result,
                        document_id=upload_res.document_id,
                    )
                    self.session.commit()

                    draft_title = str(result.get("title") or connector.name).strip()
                    draft_summary = str(
                        result.get("summary") or result.get("description") or ""
                    ).strip()
                    draft_body = draft_summary or (
                        f"{connector.name} completed a new sync from {integration.slug}."
                    )
                    self._log_activity(
                        tenant_id=connector.tenant_id,
                        activity_type="draft",
                        description=f"Draft prepared from {connector.name}.",
                        source=integration.slug,
                        metadata={
                            "phase": "draft",
                            "connector_id": str(connector.id),
                            "integration_slug": integration.slug,
                            "connector_name": connector.name,
                            "document_id": str(upload_res.document_id),
                            "draft_title": draft_title,
                            "draft_body": draft_body,
                            "draft_html": f"<p>{draft_body}</p>",
                            "insert_mode": "note",
                        },
                    )
                    todo_service.upsert_task(
                        tenant_id=str(connector.tenant_id),
                        user_id=str(connector.user_id),
                        content=f"Review {connector.name} sync: {draft_title}",
                        active_form=f"Review {connector.name} sync: {draft_title}",
                        status="pending",
                        priority=(60 if integration.slug in {"gmail", "google-calendar"} else 40),
                        metadata_json={
                            "source": integration.slug,
                            "connector_id": str(connector.id),
                            "connector_name": connector.name,
                            "phase": "review",
                            "document_id": str(upload_res.document_id),
                            "draft_title": draft_title,
                        },
                    )
                    _notify_user(
                        session=self.session,
                        recipient_user_id=connector.user_id,
                        message=f"New draft ready from {connector.name}: {draft_title}",
                        idempotency_key=hashlib.sha256(
                            f"{connector.id}|{sync_run_id}|draft_ready|{upload_res.document_id}".encode()
                        ).hexdigest(),
                    )
                    self._write_sync_audit_event(
                        connector=connector,
                        integration_slug=integration.slug,
                        run_id=sync_run_id,
                        phase="complete",
                        status="success",
                        attempt=attempt,
                        duration_ms=sync_elapsed_ms(),
                        extra={
                            "document_id": str(upload_res.document_id),
                            "draft_title": draft_title,
                        },
                    )
                    self.session.commit()

                    logger.info(
                        f"🎉 [{connector.name}] Sync Success! {result.get('title') or connector.name}"
                    )
                    self._emit_progress(
                        progress_callback,
                        phase="complete",
                        message=f"Sync completed for {connector.name}.",
                        connector_id=str(connector.id),
                        document_id=str(upload_res.document_id),
                        run_id=sync_run_id,
                        attempt=attempt,
                    )
                    self._update_sync_checkpoint(
                        connector=connector,
                        integration_slug=integration.slug,
                        run_id=sync_run_id,
                        phase="complete",
                        status="completed",
                        attempt=attempt,
                        extra={
                            "document_id": str(upload_res.document_id),
                            "started_at": sync_started_at.isoformat(),
                            "duration_ms": sync_elapsed_ms(),
                        },
                    )
                    self.session.commit()
                    return self._build_sync_response(
                        status="success",
                        message=f"Sync completed for {connector.name}.",
                        run_id=sync_run_id,
                        phase="complete",
                        attempt=attempt,
                        duration_ms=sync_elapsed_ms(),
                        started_at=sync_started_at.isoformat(),
                        completed_at=datetime.now(tz=UTC).isoformat(),
                        health=connector.health_contract(),
                        document_id=upload_res.document_id,
                        extra=dict(result),
                    )

                # Fallback for success without payload
                connector.status = ConnectorStatus.ACTIVE
                self._update_sync_checkpoint(
                    connector=connector,
                    integration_slug=integration.slug,
                    run_id=sync_run_id,
                    phase="complete",
                    status="completed",
                    attempt=attempt,
                    extra={
                        "started_at": sync_started_at.isoformat(),
                        "duration_ms": sync_elapsed_ms(),
                    },
                )
                self._write_sync_audit_event(
                    connector=connector,
                    integration_slug=integration.slug,
                    run_id=sync_run_id,
                    phase="complete",
                    status="success",
                    attempt=attempt,
                    duration_ms=sync_elapsed_ms(),
                )
                self.session.commit()
                self._emit_progress(
                    progress_callback,
                    phase="complete",
                    message=f"Sync completed for {connector.name}.",
                    connector_id=str(connector.id),
                    run_id=sync_run_id,
                    attempt=attempt,
                )
                return self._build_sync_response(
                    status=str(result.get("status") or "success"),
                    message=str(result.get("message") or f"Sync completed for {connector.name}."),
                    run_id=sync_run_id,
                    phase="complete",
                    attempt=attempt,
                    duration_ms=sync_elapsed_ms(),
                    started_at=sync_started_at.isoformat(),
                    completed_at=datetime.now(tz=UTC).isoformat(),
                    health=connector.health_contract(),
                    extra=dict(result),
                )

            except Exception as e:
                logger.error(f"❌ [{connector.name}] Sync FAILED: {str(e)}")
                failure_status, failure_code = classify_health_status(exception=e, message=str(e))
                failure_report = build_health_report(
                    status=failure_status,
                    healthy=False,
                    message=str(e),
                    error_code=failure_code,
                    metadata={
                        "integration_slug": integration.slug,
                        "phase": "sync_error",
                        "connector_id": str(connector.id),
                        "connector_name": connector.name,
                        "exception_type": type(e).__name__,
                    },
                )
                failure_report = self._decorate_with_cached_snapshot(
                    connector=connector,
                    report=failure_report,
                )
                failure_code = failure_report.get("error_code") or failure_code
                retryable = self._is_retryable_connector_error(str(failure_code))
                self._emit_progress(
                    progress_callback,
                    phase="error",
                    message=f"Sync failed for {connector.name}: {str(e)}",
                    connector_id=str(connector.id),
                    run_id=sync_run_id,
                    retryable=retryable,
                    error_code=str(failure_code),
                )
                # Refresh to avoid stale state and update error
                self.session.rollback()
                with get_session_factory()() as err_session:
                    conn = err_session.get(Connector, connector_id)
                    if conn:
                        orchestrator = _connector_orch_cls()(err_session)
                        orchestrator._apply_health_report(
                            connector=conn,
                            integration_slug=integration.slug,
                            report=failure_report,
                            phase="sync_error",
                        )
                        orchestrator._update_sync_checkpoint(
                            connector=conn,
                            integration_slug=integration.slug,
                            run_id=sync_run_id,
                            phase="sync_error",
                            status="failed",
                            error_code=str(failure_code),
                            error_message=str(e),
                            retryable=retryable,
                            attempt=attempt,
                            retry_after_at=(
                                orchestrator._compute_retry_after_at(attempt=1)
                                if retryable
                                else None
                            ),
                            extra={
                                "health": failure_report,
                                "started_at": sync_started_at.isoformat(),
                                "duration_ms": sync_elapsed_ms(),
                            },
                        )
                        conn.last_error = str(e)
                    orchestrator._write_sync_audit_event(
                        connector=conn or connector,
                        integration_slug=integration.slug,
                        run_id=sync_run_id,
                        phase="sync_error",
                        status="error",
                        attempt=attempt,
                        error_code=str(failure_code),
                        retryable=retryable,
                        retry_after_at=(
                            orchestrator._compute_retry_after_at(attempt=1) if retryable else None
                        ),
                        duration_ms=sync_elapsed_ms(),
                    )
                    StorageQuotaService(err_session).ensure_capacity(
                        tenant_id=connector.tenant_id,
                        user_id=connector.user_id,
                        additional_bytes=StorageQuotaService.estimate_bytes(
                            "Sync failed",
                            failure_report,
                        ),
                    )
                    err_session.add(
                        AgentActivity(
                            tenant_id=connector.tenant_id,
                            activity_type="error",
                            description=f"Sync failed for {connector.name}.",
                            source=integration.slug,
                            metadata_json={
                                "phase": "error",
                                "connector_id": str(connector_id),
                                "integration_slug": integration.slug,
                                "connector_name": connector.name,
                                "message": str(e),
                                "health": failure_report,
                                "run_id": sync_run_id,
                                "retryable": retryable,
                                "error_code": str(failure_code),
                            },
                        )
                    )
                    _notify_user(
                        session=err_session,
                        recipient_user_id=connector.user_id,
                        message=f"Connector sync failed for {connector.name}: {str(e)}",
                        idempotency_key=hashlib.sha256(
                            f"{connector.id}|{sync_run_id}|sync_failed|{str(failure_code)}".encode()
                        ).hexdigest(),
                    )
                    TodoService(err_session).upsert_task(
                        tenant_id=str(connector.tenant_id),
                        user_id=str(connector.user_id),
                        content=f"Investigate {connector.name} sync failure",
                        active_form=f"Investigate {connector.name} sync failure",
                        status="pending",
                        priority=90,
                        metadata_json={
                            "source": integration.slug,
                            "connector_id": str(connector.id),
                            "connector_name": connector.name,
                            "phase": "error",
                            "message": str(e),
                            "health": failure_report,
                        },
                    )
                    err_session.commit()
                return {
                    **self._build_sync_response(
                        status=(
                            failure_report["status"]
                            if failure_report["status"] == "stale"
                            else "error"
                        ),
                        message=str(e),
                        run_id=sync_run_id,
                        phase="sync_error",
                        duration_ms=sync_elapsed_ms(),
                        started_at=sync_started_at.isoformat(),
                        completed_at=datetime.now(tz=UTC).isoformat(),
                        error_code=str(failure_code),
                        retryable=retryable,
                        health=failure_report,
                        fallback_snapshot=self._last_success_snapshot(connector),
                        extra={
                            "sync": {
                                "retry_after_at": (
                                    orchestrator._compute_retry_after_at(attempt=1)
                                    if retryable
                                    else None
                                )
                            }
                        },
                    ),
                    "health": failure_report,
                }

    def _log_activity(
        self,
        *,
        tenant_id: uuid.UUID,
        activity_type: str,
        description: str,
        source: str,
        metadata: dict[str, Any] | None = None,
        commit: bool = False,
    ) -> None:
        StorageQuotaService(self.session).ensure_capacity(
            tenant_id=tenant_id,
            user_id=None,
            additional_bytes=StorageQuotaService.estimate_bytes(
                activity_type,
                description,
                source,
                metadata,
            ),
        )
        self.session.add(
            AgentActivity(
                tenant_id=tenant_id,
                activity_type=activity_type,
                description=description,
                source=source,
                metadata_json=metadata or {},
            )
        )
        if commit:
            self.session.commit()
        else:
            self.session.flush()


def _connector_orch_cls() -> Any:
    from app.integrations.services.connectors.connector_orchestrator import ConnectorOrchestrator

    return ConnectorOrchestrator
