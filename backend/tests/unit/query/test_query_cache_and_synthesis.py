from uuid import uuid4

import pytest

from app.query.schemas.queries import QueryRequest
from app.query.services.agent.query_service import QueryService
from app.query.services.indexing.chunk_cache import ChunkMetadataCache
from app.query.services.retrieval.retrieval_service import RetrievedChunk
from app.query.services.synthesis.synthesis_service import (
    MatrixCell,
    _score_overlap,
    _status_from_score,
    _tokenize,
    build_synthesis_matrix,
)


def test_synthesis_helpers_and_matrix_statuses() -> None:
    assert _tokenize("The quick fox and a dog") == {"quick", "fox", "dog"}
    assert _score_overlap(set(), {"x"}) == 0
    assert _score_overlap({"a", "b"}, {"a"}) == 0.5
    assert _status_from_score(0.8) == "supported"
    assert _status_from_score(0.2) == "partial"
    assert _status_from_score(0.01) == "not_found"
    assert build_synthesis_matrix([], ["finding"]).cells == []
    assert build_synthesis_matrix([], []).findings == []

    document_id, chunk_id = uuid4(), uuid4()
    chunks = [
        RetrievedChunk(document_id, chunk_id, "b.md", "Alpha beta evidence", 0.9, page_number=2),
        RetrievedChunk(document_id, uuid4(), "a.md", "Unrelated text", 0.5),
    ]
    result = build_synthesis_matrix(chunks, ["Alpha beta", "  "])
    assert result.documents == ["a.md", "b.md"]
    assert len(result.cells) == 2
    assert all(isinstance(cell, MatrixCell) for cell in result.cells)
    assert next(cell for cell in result.cells if cell.document == "b.md").status == "supported"


def test_query_cache_identity_is_user_scope_and_provider_bound() -> None:
    owner_id = uuid4()
    common = {
        "tenant_id": uuid4(),
        "normalized_query": "private policy",
        "normalized_filters": {},
        "top_k": 5,
        "embedding_provider": "local",
        "embedding_model": "bge-small",
        "chat_provider": "openai-compatible",
        "chat_model": "model-a",
        "search_mode": "hybrid",
        "retrieval_depth": "adaptive",
    }
    owner_key = QueryService.build_cache_key(
        user_id=owner_id,
        access_scope_version="owner-scope",
        **common,
    )
    viewer_key = QueryService.build_cache_key(
        user_id=uuid4(),
        access_scope_version="viewer-scope",
        **common,
    )
    changed_model_key = QueryService.build_cache_key(
        user_id=owner_id,
        access_scope_version="owner-scope",
        chat_model="model-b",
        **{key: value for key, value in common.items() if key != "chat_model"},
    )

    assert owner_key != viewer_key
    assert owner_key != changed_model_key
    deeper_key = QueryService.build_cache_key(
        user_id=owner_id,
        access_scope_version="owner-scope",
        retrieval_depth="deep",
        **{key: value for key, value in common.items() if key != "retrieval_depth"},
    )
    assert owner_key != deeper_key


def test_query_retrieval_depth_is_bounded_and_chunk_reader_is_request_scoped() -> None:
    service = QueryService.__new__(QueryService)
    service.settings = type("Settings", (), {"query_top_k_min": 1, "query_top_k_max": 20})()
    assert service._depth_top_k(5, "quick") == 3
    assert service._depth_top_k(5, "standard") == 5
    assert service._depth_top_k(15, "deep") == 20
    assert service._depth_top_k(5, "unknown") == 5

    document_id, allowed_id, forbidden_id = uuid4(), uuid4(), uuid4()
    allowed = RetrievedChunk(document_id, allowed_id, "scope.md", "authorized text", 0.9)
    result, added, depth = service._execute_query_rag_tool(
        tool_name="read_retrieved_chunks",
        arguments={"chunk_ids": [str(allowed_id), str(forbidden_id)]},
        auth=None,  # type: ignore[arg-type]
        current_chunks=[allowed],
        current_depth="adaptive",
        top_k=5,
        document_ids=None,
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        default_search_mode="hybrid",
    )
    assert "authorized text" in result
    assert str(forbidden_id) not in result
    assert added == []
    assert depth == "adaptive"


def test_query_request_accepts_only_supported_retrieval_depths() -> None:
    payload = QueryRequest(query="Find the retention rule", top_k=5, retrieval_depth="deep")
    assert payload.retrieval_depth == "deep"
    with pytest.raises(ValueError):
        QueryRequest(query="Find the retention rule", top_k=5, retrieval_depth="unbounded")


def test_query_status_history_retains_safe_tool_call_summary() -> None:
    entry = QueryService._append_status_history_entry(
        [],
        {
            "code": "query_rag_tool_1",
            "label": "Semantic and embedding search",
            "state": "completed",
            "activity_kind": "tool",
            "tool_name": "search_documents",
            "tool_request": '{"query":"refund policy"}',
            "tool_result": "Found 3 additional scoped evidence chunks",
        },
    )[0]
    assert entry["activity_kind"] == "tool"
    assert entry["tool_name"] == "search_documents"
    assert entry["tool_result"] == "Found 3 additional scoped evidence chunks"


def test_query_search_tool_uses_selected_mode_depth_and_document_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = QueryService.__new__(QueryService)
    service.settings = type("Settings", (), {"query_top_k_min": 1, "query_top_k_max": 20})()
    chunk = RetrievedChunk(uuid4(), uuid4(), "policy.md", "Refunds are allowed for 30 days.", 0.9)
    captured: dict[str, object] = {}

    def retrieve(_service: QueryService, **kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {"retrieved_chunks": [chunk], "trace": object()}

    monkeypatch.setattr(QueryService, "_retrieve_with_trace", retrieve)
    result, chunks, depth = service._execute_query_rag_tool(
        tool_name="search_documents",
        arguments={"query": "  refund policy  ", "mode": "keyword", "depth": "deep"},
        auth=None,  # type: ignore[arg-type]
        current_chunks=[],
        current_depth="quick",
        top_k=5,
        document_ids=[chunk.document_id],
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        default_search_mode="hybrid",
    )

    assert captured["normalized_query"] == "refund policy"
    assert captured["search_mode"] == "keyword"
    assert captured["top_k"] == 10
    assert captured["document_ids"] == [chunk.document_id]
    assert chunks == [chunk]
    assert depth == "deep"
    assert str(chunk.chunk_id) in result


def test_query_rag_planner_requests_native_tools_and_respects_provider_support(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    candidate = type(
        "Candidate",
        (),
        {
            "provider_type": "test-provider",
            "model_name": "test-model",
            "base_url": "https://provider.test/v1",
            "api_key": "test-key",
        },
    )()
    service = QueryService.__new__(QueryService)
    service.settings = type(
        "Settings",
        (),
        {
            "llm_max_tokens_per_request": 1024,
            "llm_api_base_url": "https://fallback.test/v1",
            "provider_timeout_seconds": 8,
        },
    )()
    sentinel = object()

    class _Provider:
        supports_tool_calling = True

        def generate(self, request: object) -> object:
            captured["request"] = request
            return sentinel

    class _Registry:
        def __init__(self, _settings: object) -> None:
            pass

        def get_chat_provider_from_selection(self, _candidate: object) -> _Provider:
            return provider

    captured: dict[str, object] = {}
    provider = _Provider()
    monkeypatch.setattr("app.query.services.agent.query_service.ProviderRegistry", _Registry)
    assert (
        service._generate_query_rag_plan(candidate, [{"role": "user", "content": "question"}])
        is sentinel
    )
    request = captured["request"]
    assert request.tools
    assert request.tool_choice == "auto"
    assert request.model == "test-model"

    provider.supports_tool_calling = False
    assert service._generate_query_rag_plan(candidate, []) is None


@pytest.mark.unit_no_db
@pytest.mark.parametrize("query", ["hi", "hello!", "Good morning.", "thank you"])
def test_query_rag_skips_scoped_fallback_for_simple_greetings(query: str) -> None:
    assert QueryService._is_query_rag_smalltalk(query)


@pytest.mark.unit_no_db
@pytest.mark.parametrize(
    "query",
    ["hi, summarize my policy", "what does the invoice say?", "thanks, find the refund clause"],
)
def test_query_rag_uses_scoped_fallback_for_document_questions(query: str) -> None:
    assert not QueryService._is_query_rag_smalltalk(query)


class _FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    def setex(self, key: str, ttl: int, value: str) -> None:
        del ttl
        self.values[key] = value

    def delete(self, key: str) -> None:
        self.values.pop(key, None)

    def mget(self, keys: list[str]) -> list[str | None]:
        return [self.values.get(key) for key in keys]

    def pipeline(self) -> "_FakeRedis":
        return self

    def __enter__(self) -> "_FakeRedis":
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def execute(self) -> None:
        return None


def test_chunk_metadata_cache_round_trip_and_failures() -> None:
    cache = ChunkMetadataCache(ttl=10)
    redis = _FakeRedis()
    cache._redis = redis
    chunk_id = uuid4()
    assert cache.get(chunk_id) is None
    cache.set(chunk_id, {"created": object(), "value": 2})
    assert cache.get(chunk_id)["value"] == 2  # type: ignore[index]
    assert cache.get_many([chunk_id, uuid4()])[chunk_id]["value"] == 2
    cache.set_many({chunk_id: {"batch": True}})
    assert cache.get(chunk_id)["batch"] is True  # type: ignore[index]
    cache.delete(chunk_id)
    assert cache.get(chunk_id) is None
    assert cache.get_many([]) == {}

    class _Broken:
        def get(self, _key: str) -> str:
            raise RuntimeError("down")

        def setex(self, *_args: object) -> None:
            raise RuntimeError("down")

        def delete(self, _key: str) -> None:
            raise RuntimeError("down")

    cache._redis = _Broken()
    assert cache.get(chunk_id) is None
    cache.set(chunk_id, {"x": 1})
    cache.delete(chunk_id)
    with pytest.raises(ValueError):
        ChunkMetadataCache(ttl=0)
