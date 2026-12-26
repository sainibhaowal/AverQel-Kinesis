"""An upload without an ingestion job must not manufacture a UUID."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.core.config import Settings
from app.documents.schemas.documents import DocumentUploadResponse
from app.ingestion.services.pipeline.ingestion_service import IngestionService

pytestmark = pytest.mark.unit_no_db


def test_deduplicated_upload_without_job_returns_null_job_id() -> None:
    service = object.__new__(IngestionService)
    service.settings = Settings(upload_allowed_extensions=[".txt"])
    service.idempotency = MagicMock()
    service.idempotency.check_replay_or_conflict.return_value = None
    service.documents = MagicMock()
    existing_document = SimpleNamespace(id=uuid.uuid4(), status="indexed")
    service.documents.get_by_hash.return_value = existing_document
    service.jobs = MagicMock()
    service.jobs.get_by_document_id.return_value = None

    result = service.upload_document(
        auth=SimpleNamespace(tenant_id=uuid.uuid4(), user_id=uuid.uuid4()),
        idempotency_key="retry-1",
        filename="notes.txt",
        content_type="text/plain",
        payload=b"existing content",
    )

    assert result.document_id == existing_document.id
    assert result.ingestion_job_id is None
    response = DocumentUploadResponse(
        document_id=result.document_id,
        status=result.status,
        ingestion_job_id=result.ingestion_job_id,
    )
    assert response.ingestion_job_id is None
