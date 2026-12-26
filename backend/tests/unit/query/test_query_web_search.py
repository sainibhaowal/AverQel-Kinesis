from __future__ import annotations

import json
import uuid

import pytest

from app.auth.dependencies import AuthContext
from app.core.config import get_settings
from app.providers.services.core.types import (
    ProviderSelectionCandidate,
    ProviderSelectionResult,
    WebSearchResponse,
    WebSearchResultItem,
)
from app.query.schemas.queries import QueryRequest
from app.query.services.agent.query_service import QueryService

pytestmark = pytest.mark.unit_no_db


def test_query_request_defaults_web_search_disabled_and_schemas_gate_it() -> None:
    req = QueryRequest(query="What is the revenue?", top_k=5)
    assert req.web_search_enabled is False

    service = object.__new__(QueryService)
    service.settings = get_settings()

    without_web = service._query_rag_tool_schemas(
        include_delegation=False,
        include_verification=False,
        include_web_search=False,
    )
    assert "web_search" not in {t["function"]["name"] for t in without_web}

    with_web = service._query_rag_tool_schemas(
        include_delegation=False,
        include_verification=False,
        include_web_search=True,
    )
    assert "web_search" in {t["function"]["name"] for t in with_web}


def test_query_web_search_tool_executes_configured_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = object.__new__(QueryService)
    service.settings = get_settings()
    service.db = None  # type: ignore[assignment]

    monkeypatch.setattr(
        "app.providers.services.core.selection_service.ProviderSelectionService.resolve_web_search",
        lambda self, **_kw: ProviderSelectionResult(
            feature_scope="web_search",
            candidates=[
                ProviderSelectionCandidate(
                    provider_type="searxng",
                    model_name="searxng",
                    feature_scope="web_search",
                    source="env_fallback",
                )
            ],
        ),
    )

    class _FakeWebProvider:
        def search(self, request):  # type: ignore[no-untyped-def]
            assert request.query == "AverQel Kinesis release"
            return WebSearchResponse(
                query=request.query,
                answer=None,
                results=[
                    WebSearchResultItem(
                        title="AverQel Docs",
                        url="https://averqel.com/docs",
                        content="Latest release notes.",
                        source="searxng",
                    )
                ],
            )

    monkeypatch.setattr(
        "app.providers.services.core.registry.ProviderRegistry.get_web_search_provider_from_selection",
        lambda self, _candidate: _FakeWebProvider(),
    )

    auth = AuthContext(
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        roles=frozenset(["user"]),
        token_id="tok",
    )
    raw_out, chunks, depth = service._execute_query_rag_tool(
        auth=auth,
        tool_name="web_search",
        arguments={"query": "AverQel Kinesis release", "limit": 3},
        top_k=5,
        document_ids=None,
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        default_search_mode="hybrid",
        current_chunks=[],
        current_depth="standard",
        maximum_depth="ultra",
    )
    assert chunks == []
    assert depth == "standard"
    parsed = json.loads(raw_out)
    assert parsed["results"][0]["url"] == "https://averqel.com/docs"
    assert parsed["citations"][0]["title"] == "AverQel Docs"
