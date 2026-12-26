from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.models.tenant import Tenant
from app.auth.models.user import User
from app.auth.rbac import resolve_permissions
from app.auth.tenancy import require_request_tenant_id
from app.documents.models.collection import CollectionDocument, CollectionPermission
from app.documents.models.document import Document
from app.documents.models.organization import (
    DocumentAutomationSchedule,
    DocumentAutomationScheduleRule,
    DocumentAutomationScheduleRun,
    DocumentClassificationApplication,
    DocumentClassificationRule,
    DocumentClassificationRun,
    DocumentFolder,
    DocumentFolderAssignment,
    DocumentSavedView,
    DocumentShare,
    DocumentSmartCollection,
    DocumentSmartCollectionEvaluation,
    DocumentTag,
    DocumentTagAssignment,
    DocumentWebhookDelivery,
    DocumentWebhookSubscription,
)
from app.documents.workers import local_schedule_dispatch as doc_local_dispatch
from app.documents.workers.tasks_classification import apply_classification_schedules
from app.main import app
from app.platform.database.base import Base
from app.platform.database.session import get_db
from app.platform.worker.celery_app import celery_app

pytestmark = pytest.mark.unit_no_db


def test_all_seven_organization_and_automation_features_end_to_end(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(celery_app.conf, "task_always_eager", True)
    monkeypatch.setattr(celery_app.conf, "task_eager_propagates", True)
    db_path = tmp_path / "org_all_seven.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(
        engine,
        tables=[
            Tenant.__table__,
            User.__table__,
            Document.__table__,
            CollectionDocument.__table__,
            CollectionPermission.__table__,
            DocumentShare.__table__,
            DocumentTag.__table__,
            DocumentTagAssignment.__table__,
            DocumentFolder.__table__,
            DocumentFolderAssignment.__table__,
            DocumentSavedView.__table__,
            DocumentSmartCollection.__table__,
            DocumentSmartCollectionEvaluation.__table__,
            DocumentWebhookSubscription.__table__,
            DocumentWebhookDelivery.__table__,
            DocumentClassificationRule.__table__,
            DocumentClassificationRun.__table__,
            DocumentClassificationApplication.__table__,
            DocumentAutomationSchedule.__table__,
            DocumentAutomationScheduleRule.__table__,
            DocumentAutomationScheduleRun.__table__,
        ],
    )
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(
        "app.documents.workers.tasks_classification.get_session_factory",
        lambda: session_factory,
    )
    monkeypatch.setattr(
        "app.documents.workers.tasks_webhooks.get_session_factory",
        lambda: session_factory,
    )
    delivered_calls: list[dict] = []
    monkeypatch.setattr(
        "app.documents.workers.tasks_webhooks.deliver_document_webhook.delay",
        lambda **kwargs: delivered_calls.append(kwargs),
    )

    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()

    with session_factory() as seed_db:
        seed_db.add(Tenant(id=tenant_id, name="Org Test Tenant"))
        seed_db.add(
            User(
                id=user_id,
                tenant_id=tenant_id,
                email="org-admin@example.com",
                collection_code="ORG001",
                password_hash="not-used",
                is_active=True,
            )
        )
        seed_db.add(
            Document(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                uploaded_by_user_id=user_id,
                filename="invoice-2026-01.pdf",
                content_type="application/pdf",
                size_bytes=1234,
                sha256_hash="a" * 64,
                storage_bucket="local",
                storage_object_key="docs/invoice-2026-01.pdf",
                status="ready",
            )
        )
        seed_db.commit()

    def _override_db():
        db: Session = session_factory()
        try:
            yield db
        finally:
            db.close()

    auth_ctx = AuthContext(
        user_id=user_id,
        tenant_id=tenant_id,
        roles=frozenset({"admin"}),
        permissions=resolve_permissions(roles=frozenset({"admin"})),
        session_id=uuid.uuid4(),
        token_id=uuid.uuid4(),
    )

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_auth_context] = lambda: auth_ctx
    app.dependency_overrides[require_request_tenant_id] = lambda: tenant_id

    try:
        client = TestClient(app)

        # 1. Tags
        tag_resp = client.post("/api/v1/documents/organization/tags", json={"name": "finance"})
        assert tag_resp.status_code == 200, tag_resp.text
        tag_id = tag_resp.json()["id"]
        tags_payload = client.get("/api/v1/documents/organization/tags").json()
        tag_items = tags_payload["items"] if isinstance(tags_payload, dict) else tags_payload
        assert any(t["id"] == tag_id for t in tag_items)

        # 2. Folders
        folder_resp = client.post(
            "/api/v1/documents/organization/folders", json={"name": "Invoices"}
        )
        assert folder_resp.status_code == 200, folder_resp.text
        folder_id = folder_resp.json()["id"]
        folders_payload = client.get("/api/v1/documents/organization/folders").json()
        folder_items = (
            folders_payload["items"] if isinstance(folders_payload, dict) else folders_payload
        )
        assert any(f["id"] == folder_id for f in folder_items)

        # 3. Saved Views
        view_resp = client.post(
            "/api/v1/documents/organization/saved-views",
            json={"name": "PDF Invoices", "filters": {"q": "invoice"}},
        )
        assert view_resp.status_code == 200, view_resp.text
        view_id = view_resp.json()["id"]
        view_docs = client.get(f"/api/v1/documents/organization/saved-views/{view_id}/documents")
        assert view_docs.status_code == 200, view_docs.text
        view_payload = view_docs.json()
        assert len(view_payload.get("items") or view_payload.get("documents") or []) == 1

        # 4. Classification Rules (create + preview + run)
        rule_resp = client.post(
            "/api/v1/documents/organization/classification-rules",
            json={
                "name": "Tag Invoices",
                "filename_pattern": "invoice*",
                "tag_id": tag_id,
                "folder_id": folder_id,
            },
        )
        assert rule_resp.status_code == 200, rule_resp.text
        rule_id = rule_resp.json()["id"]
        preview = client.post(
            f"/api/v1/documents/organization/classification-rules/{rule_id}/preview"
        )
        assert preview.status_code == 200, preview.text
        assert preview.json()["matched_count"] == 1
        run_rule = client.post(f"/api/v1/documents/organization/classification-rules/{rule_id}/run")
        assert run_rule.status_code == 200, run_rule.text

        # 5. Automation Schedules (create + manual run + due schedule dispatch)
        sched_resp = client.post(
            "/api/v1/documents/organization/automation-schedules",
            json={
                "name": "Hourly Invoice Tagging",
                "cadence": "hourly",
                "interval_seconds": 3600,
                "rule_ids": [rule_id],
                "enabled": True,
            },
        )
        assert sched_resp.status_code == 200, sched_resp.text
        sched_id = sched_resp.json()["id"]
        run_sched = client.post(
            f"/api/v1/documents/organization/automation-schedules/{sched_id}/run"
        )
        assert run_sched.status_code == 200, run_sched.text
        with session_factory() as due_db:
            due_sched = (
                due_db.query(DocumentAutomationSchedule)
                .filter(DocumentAutomationSchedule.id == uuid.UUID(sched_id))
                .one()
            )
            due_sched.next_run_at = datetime.now(UTC) - timedelta(minutes=1)
            due_db.commit()
        assert apply_classification_schedules() >= 1
        sched_runs = client.get(
            f"/api/v1/documents/organization/automation-schedules/{sched_id}/runs"
        )
        assert sched_runs.status_code == 200, sched_runs.text
        assert len(sched_runs.json()["items"]) >= 2

        # 6. Smart Collections (create + documents + evaluate)
        sc_resp = client.post(
            "/api/v1/documents/organization/smart-collections",
            json={
                "name": "Finance PDFs",
                "match_mode": "all",
                "conditions": [{"field": "filename", "operator": "contains", "value": "invoice"}],
            },
        )
        assert sc_resp.status_code == 200, sc_resp.text
        sc_id = sc_resp.json()["id"]
        sc_eval = client.post(f"/api/v1/documents/organization/smart-collections/{sc_id}/evaluate")
        assert sc_eval.status_code == 200, sc_eval.text
        assert sc_eval.json()["total"] == 1
        assert len(sc_eval.json()["items"]) == 1

        # 7. Webhooks (create + list + rotate-secret + test + deliveries + delete)
        wh_resp = client.post(
            "/api/v1/documents/webhooks",
            json={
                "endpoint_url": "https://example.com/hook",
                "event_types": ["document.indexed"],
            },
        )
        assert wh_resp.status_code == 200, wh_resp.text
        wh_id = wh_resp.json()["id"]
        assert any(w["id"] == wh_id for w in client.get("/api/v1/documents/webhooks").json())
        rotated = client.post(f"/api/v1/documents/webhooks/{wh_id}/rotate-secret")
        assert rotated.status_code == 200, rotated.text
        assert rotated.json()["secret"]
        test_wh = client.post(f"/api/v1/documents/webhooks/{wh_id}/test")
        assert test_wh.status_code == 202, test_wh.text
        deliveries = client.get(f"/api/v1/documents/webhooks/{wh_id}/deliveries")
        assert deliveries.status_code == 200, deliveries.text
        delivery_items = deliveries.json()
        assert len(delivery_items) == 1
        assert delivery_items[0]["event_type"] == "document.indexed"
        assert len(delivered_calls) == 1

        # Cleanup deletes
        assert client.delete(f"/api/v1/documents/webhooks/{wh_id}").status_code == 204
        assert (
            client.delete(f"/api/v1/documents/organization/smart-collections/{sc_id}").status_code
            == 204
        )
        assert (
            client.delete(
                f"/api/v1/documents/organization/automation-schedules/{sched_id}"
            ).status_code
            == 204
        )
        assert (
            client.delete(
                f"/api/v1/documents/organization/classification-rules/{rule_id}"
            ).status_code
            == 204
        )
        assert (
            client.delete(f"/api/v1/documents/organization/saved-views/{view_id}").status_code
            == 204
        )
        assert (
            client.delete(f"/api/v1/documents/organization/folders/{folder_id}").status_code == 204
        )
        assert client.delete(f"/api/v1/documents/organization/tags/{tag_id}").status_code == 204
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_local_document_schedule_dispatcher_desktop_gate_and_poll(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []
    monkeypatch.setattr(doc_local_dispatch, "is_averqel_desktop_runtime", lambda: False)
    monkeypatch.setattr(
        doc_local_dispatch, "apply_classification_schedules", lambda: calls.append(1) or 0
    )
    non_desktop = doc_local_dispatch.LocalDocumentScheduleDispatcher(poll_interval_seconds=0.01)

    async def run_non_desktop() -> None:
        await non_desktop.start()
        assert non_desktop.running is False
        await asyncio.sleep(0.03)
        await non_desktop.stop()

    asyncio.run(run_non_desktop())
    assert calls == []

    monkeypatch.setattr(doc_local_dispatch, "is_averqel_desktop_runtime", lambda: True)
    desktop = doc_local_dispatch.LocalDocumentScheduleDispatcher(poll_interval_seconds=0.01)

    async def run_desktop() -> None:
        await desktop.start()
        for _ in range(100):
            if calls:
                break
            await asyncio.sleep(0.01)
        assert desktop.running is True
        await desktop.stop()
        assert desktop.running is False

    asyncio.run(run_desktop())
    assert calls
