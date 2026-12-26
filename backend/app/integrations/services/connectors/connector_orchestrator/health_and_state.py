from __future__ import annotations

from .shared import (
    UTC,
    Any,
    AuditService,
    Connector,
    ConnectorHealthStatus,
    ConnectorSecret,
    ConnectorSecretCrypto,
    ConnectorService,
    ConnectorStatus,
    Integration,
    Session,
    backoff_seconds,
    build_health_report,
    cast,
    classify_health_status,
    datetime,
    future_iso,
    get_session_factory,
    get_settings,
    logger,
    now_iso,
    select,
    set_db_tenant_context,
    text,
    uuid,
)  # noqa: F401  # noqa: F401


class _ConnectorHealthMixin:
    """Cohesive slice of ConnectorOrchestrator."""

    def __init__(self, session: Session):
        self.session = session
        self.settings = get_settings()
        self.audit = AuditService(session)

    @staticmethod
    def _emit_progress(
        progress_callback: Any | None,
        *,
        phase: str,
        message: str,
        **extra: Any,
    ) -> None:
        if not callable(progress_callback):
            return
        try:
            progress_callback({"phase": phase, "message": message, **extra})
        except Exception:
            logger.debug("Connector progress callback failed", exc_info=True)

    @staticmethod
    def _parse_health_datetime(value: Any) -> datetime | None:
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed

    def _connector_health_state(self, connector: Connector) -> dict[str, Any]:
        config = connector.config if isinstance(connector.config, dict) else {}
        health = config.get(Connector.HEALTH_CONFIG_KEY)
        return dict(health) if isinstance(health, dict) else {}

    def _last_success_snapshot(self, connector: Connector) -> dict[str, Any] | None:
        config = connector.config if isinstance(connector.config, dict) else {}
        snapshot = config.get(Connector.LAST_SUCCESS_SNAPSHOT_KEY)
        return dict(snapshot) if isinstance(snapshot, dict) else None

    def _health_circuit_open(self, connector: Connector) -> bool:
        circuit_open_until = self._parse_health_datetime(
            self._connector_health_state(connector).get("circuit_open_until")
        )
        return bool(circuit_open_until and circuit_open_until > datetime.now(tz=UTC))

    @staticmethod
    def _apply_tenant_context(session: Session, tenant_id: uuid.UUID) -> None:
        set_db_tenant_context(session, tenant_id)

    @staticmethod
    def _normalize_health_report(report: Any) -> dict[str, Any]:
        if not isinstance(report, dict):
            report = {}
        healthy = bool(report.get("healthy"))
        raw_status = (
            str(report.get("status") or ("healthy" if healthy else "degraded")).strip().lower()
        )
        status: ConnectorHealthStatus = cast(
            ConnectorHealthStatus,
            (
                raw_status
                if raw_status in {"healthy", "degraded", "auth_expired", "offline", "stale"}
                else ("healthy" if healthy else "degraded")
            ),
        )
        metadata = report.get("metadata")
        if not isinstance(metadata, dict):
            metadata = {}
        return {
            "healthy": healthy,
            "status": status,
            "error_code": report.get("error_code"),
            "error_message": report.get("error_message") or report.get("message"),
            "http_status": report.get("http_status"),
            "metadata": metadata,
            "checked_at": str(report.get("checked_at") or now_iso()),
            "last_good_at": report.get("last_good_at"),
            "circuit_open_until": report.get("circuit_open_until"),
            "consecutive_failures": int(report.get("consecutive_failures") or 0),
            "latency_ms": report.get("latency_ms"),
        }

    def _apply_health_report(
        self,
        *,
        connector: Connector,
        integration_slug: str,
        report: Any,
        phase: str,
    ) -> dict[str, Any]:
        normalized = self._normalize_health_report(report)
        current_health = self._connector_health_state(connector)
        checked_at = normalized["checked_at"]
        metadata = dict(current_health.get("metadata") or {})
        metadata.update(normalized.get("metadata") or {})

        if normalized["healthy"]:
            consecutive_failures = 0
            circuit_open_until = None
            last_good_at = checked_at
            connector.status = ConnectorStatus.ACTIVE
            connector.last_error = None
            connector.error_count = 0
        else:
            consecutive_failures = max(1, int(current_health.get("consecutive_failures") or 0) + 1)
            circuit_open_until = future_iso(backoff_seconds(consecutive_failures))
            last_good_at = current_health.get("last_good_at")
            connector.error_count = consecutive_failures
            connector.last_error = normalized["error_message"] or normalized["error_code"]
            connector.status = (
                ConnectorStatus.ERROR
                if normalized["status"] == "auth_expired"
                else ConnectorStatus.PAUSED
            )

        health_contract = {
            "status": normalized["status"],
            "healthy": normalized["healthy"],
            "last_checked_at": checked_at,
            "last_good_at": last_good_at,
            "circuit_open_until": circuit_open_until,
            "consecutive_failures": consecutive_failures,
            "last_error_code": normalized["error_code"],
            "last_error_message": normalized["error_message"],
            "http_status": normalized["http_status"],
            "latency_ms": normalized["latency_ms"],
            "metadata": {
                **metadata,
                "integration_slug": integration_slug,
                "phase": phase,
            },
        }
        config = dict(connector.config or {})
        config[Connector.HEALTH_CONFIG_KEY] = health_contract
        connector.config = config
        return health_contract

    def _decorate_with_cached_snapshot(
        self,
        *,
        connector: Connector,
        report: dict[str, Any],
    ) -> dict[str, Any]:
        snapshot = self._last_success_snapshot(connector)
        if not snapshot:
            return report

        decorated = dict(report)
        metadata = dict(decorated.get("metadata") or {})
        metadata.update(
            {
                "has_fallback_snapshot": True,
                "fallback_mode": "last_success_snapshot",
                "last_success_snapshot_document_id": snapshot.get("document_id"),
                "last_success_snapshot_title": snapshot.get("title"),
                "last_success_snapshot_synced_at": snapshot.get("synced_at"),
            }
        )
        decorated["metadata"] = metadata
        if not decorated.get("healthy"):
            decorated["status"] = "stale"
        return decorated

    def _persist_success_snapshot(
        self,
        *,
        connector: Connector,
        integration_slug: str,
        result: dict[str, Any],
        document_id: Any | None,
    ) -> dict[str, Any]:
        snapshot = {
            "integration_slug": integration_slug,
            "document_id": str(document_id) if document_id is not None else None,
            "filename": result.get("filename"),
            "title": result.get("title") or connector.name,
            "summary": result.get("summary") or result.get("description"),
            "hash": result.get("hash"),
            "synced_at": now_iso(),
        }
        config = dict(connector.config or {})
        config[Connector.LAST_SUCCESS_SNAPSHOT_KEY] = snapshot
        connector.config = config
        return snapshot

    def _update_sync_checkpoint(
        self,
        *,
        connector: Connector,
        integration_slug: str,
        run_id: str,
        phase: str,
        attempt: int = 1,
        status: str = "running",
        error_code: str | None = None,
        error_message: str | None = None,
        retryable: bool | None = None,
        retry_after_at: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        checkpoint = {
            "run_id": run_id,
            "connector_id": str(connector.id),
            "connector_name": connector.name,
            "integration_slug": integration_slug,
            "phase": phase,
            "status": status,
            "attempt": attempt,
            "updated_at": now_iso(),
            "error_code": error_code,
            "error_message": error_message,
            "retryable": retryable,
            "retry_after_at": retry_after_at,
            **dict(extra or {}),
        }
        config = dict(connector.config or {})
        config[Connector.SYNC_CHECKPOINT_CONFIG_KEY] = checkpoint
        connector.config = config
        self.session.flush()
        return checkpoint

    def _circuit_open_report(self, connector: Connector, integration_slug: str) -> dict[str, Any]:
        health = self._connector_health_state(connector)
        raw_status = str(health.get("status") or "degraded").strip().lower()
        status: ConnectorHealthStatus = cast(
            ConnectorHealthStatus,
            (
                raw_status
                if raw_status in {"healthy", "degraded", "auth_expired", "offline", "stale"}
                else "degraded"
            ),
        )
        return build_health_report(
            status=status,
            healthy=False,
            message=(
                f"Circuit open until {health.get('circuit_open_until')}"
                if health.get("circuit_open_until")
                else "Circuit is open."
            ),
            error_code="circuit_open",
            metadata={
                "integration_slug": integration_slug,
                "phase": "circuit_breaker",
                **(health.get("metadata") or {}),
            },
            last_good_at=health.get("last_good_at"),
            circuit_open_until=health.get("circuit_open_until"),
            consecutive_failures=int(health.get("consecutive_failures") or 0),
        )

    def _run_health_check(
        self,
        *,
        connector: Connector,
        integration_slug: str,
        service: ConnectorService,
        phase: str,
    ) -> dict[str, Any]:
        if self._health_circuit_open(connector):
            report = self._decorate_with_cached_snapshot(
                connector=connector,
                report=self._circuit_open_report(connector, integration_slug),
            )
            config = dict(connector.config or {})
            config[Connector.HEALTH_CONFIG_KEY] = report
            connector.config = config
            self.session.flush()
            return report

        try:
            report = service.validate_health()
        except Exception as exc:  # noqa: BLE001
            health_status, error_code = classify_health_status(exception=exc)
            report = build_health_report(
                status=health_status,
                healthy=False,
                message=str(exc),
                error_code=error_code,
                metadata={
                    "integration_slug": integration_slug,
                    "phase": phase,
                    "exception_type": type(exc).__name__,
                },
            )

        applied = self._apply_health_report(
            connector=connector,
            integration_slug=integration_slug,
            report=report,
            phase=phase,
        )
        applied = self._decorate_with_cached_snapshot(connector=connector, report=applied)
        config = dict(connector.config or {})
        config[Connector.HEALTH_CONFIG_KEY] = applied
        connector.config = config
        self.session.flush()
        return applied

    def validate_connector_health(
        self,
        connector_id: uuid.UUID,
        tenant_id: uuid.UUID,
        progress_callback: Any | None = None,
    ) -> dict[str, Any]:
        """
        Validate connector credentials and live auth without ingesting data.
        """

        with get_session_factory()() as session:
            self.session = session
            self.audit = AuditService(session)
            session.execute(text("SET ROLE aks_app"))
            self._apply_tenant_context(session, tenant_id)

            connector = self.session.get(Connector, connector_id)
            if not connector:
                return {"error": "Connector not found"}

            integration = self.session.get(Integration, connector.integration_id)
            if not integration:
                return {"error": "Integration not found"}

            service_cls = self._REGISTRY.get(integration.slug)
            if not service_cls:
                return {"error": f"No service implementation for integration: {integration.slug}"}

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
                connector.status = ConnectorStatus.ERROR
                connector.last_error = f"Decryption failure: {secret_err}"
                self.session.commit()
                self._emit_progress(
                    progress_callback,
                    phase="error",
                    message=f"Failed to validate credentials for {connector.name}.",
                    connector_id=str(connector.id),
                    integration_slug=integration.slug,
                )
                snapshot = self._last_success_snapshot(connector)
                return {
                    "status": "stale" if snapshot else "error",
                    "message": "Failed to validate credentials",
                    "fallback_snapshot": snapshot,
                }

            service = service_cls(runtime_connector, self.session)

            try:
                health = self._run_health_check(
                    connector=connector,
                    integration_slug=integration.slug,
                    service=service,
                    phase="validation",
                )
            except Exception as exc:  # noqa: BLE001
                health_status, error_code = classify_health_status(exception=exc)
                health = build_health_report(
                    status=health_status,
                    healthy=False,
                    message=str(exc),
                    error_code=error_code,
                    metadata={
                        "integration_slug": integration.slug,
                        "phase": "validation",
                        "connector_id": str(connector.id),
                        "connector_name": connector.name,
                        "exception_type": type(exc).__name__,
                    },
                )
                self._apply_health_report(
                    connector=connector,
                    integration_slug=integration.slug,
                    report=health,
                    phase="validation",
                )
                health = self._decorate_with_cached_snapshot(
                    connector=connector,
                    report=health,
                )
                config = dict(connector.config or {})
                config[Connector.HEALTH_CONFIG_KEY] = health
                connector.config = config
                self.session.commit()

            if health["healthy"]:
                self._log_activity(
                    tenant_id=connector.tenant_id,
                    activity_type="heartbeat",
                    description=f"Validated connector health for {connector.name}.",
                    source=integration.slug,
                    metadata={
                        "phase": "validation",
                        "connector_id": str(connector.id),
                        "integration_slug": integration.slug,
                        "connector_name": connector.name,
                        "status": connector.status.value,
                        "health": health,
                    },
                )
                self._emit_progress(
                    progress_callback,
                    phase="complete",
                    message=f"Validation completed for {connector.name}.",
                    connector_id=str(connector.id),
                    integration_slug=integration.slug,
                )
                return {
                    "status": "healthy",
                    "healthy": True,
                    "message": f"{connector.name} validated successfully.",
                    "health": health,
                    "fallback_snapshot": self._last_success_snapshot(connector),
                }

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
            self._log_activity(
                tenant_id=connector.tenant_id,
                activity_type="error",
                description=f"Connector validation failed for {connector.name}.",
                source=integration.slug,
                metadata={
                    "phase": "validation",
                    "connector_id": str(connector.id),
                    "integration_slug": integration.slug,
                    "connector_name": connector.name,
                    "status": connector.status.value,
                    "error": connector.last_error,
                    "health": health,
                },
            )
            self._emit_progress(
                progress_callback,
                phase="error",
                message=f"Validation failed for {connector.name}.",
                connector_id=str(connector.id),
                integration_slug=integration.slug,
            )
            return {
                "status": health["status"],
                "healthy": False,
                "message": health.get("last_error_message")
                or health.get("error_message")
                or connector.last_error
                or f"{connector.name} validation failed",
                "health": health,
                "fallback_snapshot": self._last_success_snapshot(connector),
            }
