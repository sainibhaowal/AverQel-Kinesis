from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.documents.repositories.chunks import ChunksRepository
from app.query.services.agentic_runtime import QueryRunBudget, resolve_investigation_budget
from app.query.services.answer_service import AnswerService
from app.query.services.query_classifier import QueryType
from app.query.services.query_service import QueryService
from app.query.services.rag_tools import QUERY_RAG_TOOLS
from app.query.services.retrieval_service import RetrievedChunk


@pytest.mark.unit_no_db
def test_query_rag_tools_contract_exposes_deterministic_read_only_tools() -> None:
    names = [tool["function"]["name"] for tool in QUERY_RAG_TOOLS]  # type: ignore[index]
    assert names == [
        "delegate_research",
        "verify_claim_evidence",
        "list_scope_documents",
        "get_document_outline",
        "search_documents",
        "search_bm25_keyword",
        "search_semantic_vector",
        "rerank_candidates",
        "read_retrieved_chunks",
        "read_document_pages",
        "inspect_dataset_schema",
        "analyze_dataset",
        "set_retrieval_depth",
    ]


@pytest.mark.unit_no_db
def test_query_investigation_budgets_are_bounded_and_adaptive() -> None:
    quick = resolve_investigation_budget("quick", QueryType.FACTUAL)
    adaptive_comparison = resolve_investigation_budget("adaptive", QueryType.COMPARISON)
    ultra = resolve_investigation_budget("ultra", QueryType.FACTUAL)

    assert (quick.max_rounds, quick.max_tool_calls) == (2, 8)
    assert (adaptive_comparison.max_rounds, adaptive_comparison.max_tool_calls) == (12, 32)
    assert (ultra.max_parallel_calls, ultra.max_subagents) == (5, 4)
    assert (ultra.max_rounds, ultra.max_tool_calls, ultra.context_token_budget) == (20, 50, 64_000)
    shared = QueryRunBudget(quick)
    assert [shared.consume_tool_call() for _ in range(9)] == [True] * 8 + [False]
    assert shared.tool_calls_remaining == 0


@pytest.mark.unit_no_db
def test_status_history_updates_existing_activity_by_stable_code() -> None:
    history = QueryService._append_status_history_entry(
        [],
        {
            "code": "query_agent_abc",
            "label": "Research subagent",
            "state": "running",
            "activity_kind": "agent",
            "agent_id": "abc",
            "parent_tool_call_id": "call-1",
        },
    )
    history = QueryService._append_status_history_entry(
        history,
        {
            "code": "query_agent_abc",
            "label": "Research subagent",
            "state": "completed",
            "detail": "Returned evidence",
            "activity_kind": "agent",
            "agent_id": "abc",
            "parent_tool_call_id": "call-1",
            "tool_result": "2 chunks",
        },
    )

    assert len(history) == 1
    assert history[0]["state"] == "completed"
    assert history[0]["agent_id"] == "abc"
    assert history[0]["parent_tool_call_id"] == "call-1"


@pytest.mark.unit_no_db
def test_query_tool_call_ids_are_unique_before_provider_transcript_reuse() -> None:
    seen: set[str] = set()
    calls = QueryService._ensure_unique_query_tool_call_ids(
        [{"id": "provider-call"}, {"id": "provider-call"}, {"function": {"name": "search"}}],
        namespace="test",
        seen_ids=seen,
    )

    ids = [call["id"] for call in calls]
    assert len(set(ids)) == 3
    assert ids[0] == "provider-call"
    assert len(seen) == 3


@pytest.mark.unit_no_db
def test_query_tool_registry_hides_unavailable_rerank_and_currently_unusable_tools() -> None:
    service = QueryService.__new__(QueryService)
    service.settings = SimpleNamespace(
        reranking_enabled=False,
        reranking_provider="disabled",
    )

    names = [
        tool["function"]["name"]
        for tool in service._query_rag_tool_schemas(
            include_delegation=False,
            include_verification=False,
        )
    ]

    assert "delegate_research" not in names
    assert "verify_claim_evidence" not in names
    assert "rerank_candidates" not in names
    assert "search_documents" in names


@pytest.mark.unit_no_db
def test_model_cannot_raise_retrieval_depth_above_the_selected_profile() -> None:
    assert QueryService._bounded_retrieval_depth("ultra", "deep") == "deep"
    assert QueryService._bounded_retrieval_depth("quick", "deep") == "quick"


@pytest.mark.unit_no_db
def test_verify_claim_evidence_only_returns_chunks_from_this_query_turn() -> None:
    service = QueryService.__new__(QueryService)
    service.settings = SimpleNamespace(query_top_k_min=2, query_top_k_max=24)
    service.db = MagicMock()
    chunk = RetrievedChunk(
        document_id=uuid.uuid4(),
        chunk_id=uuid.uuid4(),
        filename="release-notes.pdf",
        content="The release requires a security review before rollout.",
        similarity_score=0.93,
        page_number=3,
        section_header="Release gate",
    )
    auth = SimpleNamespace(tenant_id=uuid.uuid4(), user_id=uuid.uuid4(), bypass_scope=False)
    missing_id = str(uuid.uuid4())

    result, added, depth = service._execute_query_rag_tool(
        tool_name="verify_claim_evidence",
        arguments={
            "claims": [
                {
                    "claim": "A security review is the rollout gate.",
                    "chunk_ids": [str(chunk.chunk_id), missing_id],
                }
            ]
        },
        auth=auth,
        current_chunks=[chunk],
        current_depth="standard",
        top_k=6,
        document_ids=[chunk.document_id],
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        default_search_mode="hybrid",
    )

    assert added == []
    assert depth == "standard"
    assert str(chunk.chunk_id) in result
    assert missing_id in result
    assert "content_sha256" in result
    assert "does not infer entailment" in result


@pytest.mark.unit_no_db
def test_execute_query_rag_tool_supports_bm25_semantic_and_depth_without_db() -> None:
    service = QueryService.__new__(QueryService)
    service.settings = SimpleNamespace(query_top_k_min=2, query_top_k_max=24)
    service.db = MagicMock()
    service.normalize_query = lambda q: q.strip()

    doc_id = uuid.uuid4()
    chunk_id = uuid.uuid4()
    returned_chunk = RetrievedChunk(
        document_id=doc_id,
        chunk_id=chunk_id,
        filename="architecture.md",
        content="BM25 matched exact section 4.2.",
        similarity_score=0.91,
        page_number=4,
    )
    service._retrieve_with_trace = MagicMock(return_value={"retrieved_chunks": [returned_chunk]})

    auth = SimpleNamespace(
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        role="member",
        bypass_scope=False,
    )

    msg, added, depth = service._execute_query_rag_tool(
        tool_name="set_retrieval_depth",
        arguments={"depth": "deep"},
        auth=auth,
        current_chunks=[],
        current_depth="standard",
        top_k=6,
        document_ids=[doc_id],
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        default_search_mode="hybrid",
    )
    assert depth == "deep"
    assert added == []
    assert "deep" in msg

    msg, added, depth = service._execute_query_rag_tool(
        tool_name="search_bm25_keyword",
        arguments={"query": "section 4.2"},
        auth=auth,
        current_chunks=[],
        current_depth=depth,
        top_k=6,
        document_ids=[doc_id],
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        default_search_mode="hybrid",
    )
    assert len(added) == 1
    assert "keyword search returned 1 authorized evidence chunks" in msg
    assert service._retrieve_with_trace.call_args.kwargs["search_mode"] == "keyword"

    msg, added, _ = service._execute_query_rag_tool(
        tool_name="search_semantic_vector",
        arguments={"query": "architecture overview"},
        auth=auth,
        current_chunks=[],
        current_depth=depth,
        top_k=6,
        document_ids=[doc_id],
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        default_search_mode="hybrid",
    )
    assert len(added) == 1
    assert "semantic search returned 1 authorized evidence chunks" in msg
    assert service._retrieve_with_trace.call_args.kwargs["search_mode"] == "semantic"


@pytest.mark.unit_no_db
def test_execute_query_rag_tool_blocks_out_of_scope_document_pages() -> None:
    service = QueryService.__new__(QueryService)
    service.settings = SimpleNamespace(query_top_k_min=2, query_top_k_max=24)
    service.db = MagicMock()

    allowed_doc = uuid.uuid4()
    forbidden_doc = uuid.uuid4()
    auth = SimpleNamespace(
        tenant_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        role="member",
        bypass_scope=False,
    )

    msg, added, _ = service._execute_query_rag_tool(
        tool_name="read_document_pages",
        arguments={"document_id": str(forbidden_doc), "page_start": 1},
        auth=auth,
        current_chunks=[],
        current_depth="standard",
        top_k=6,
        document_ids=[allowed_doc],
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        default_search_mode="hybrid",
    )
    assert added == []
    assert "outside the current Query scope" in msg


@pytest.mark.unit_no_db
def test_read_retrieved_chunks_reads_neighbor_location_from_chunk_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = QueryService.__new__(QueryService)
    service.db = MagicMock()
    document_id = uuid.uuid4()
    base_id = uuid.uuid4()
    neighbor_id = uuid.uuid4()
    neighbor = SimpleNamespace(
        id=neighbor_id,
        chunk_index=3,
        content="Adjacent passage.",
        chunk_metadata={"header_1": "Findings", "page_number": 4},
    )
    monkeypatch.setattr(
        ChunksRepository,
        "get_all_by_document_id",
        lambda _repo, *, tenant_id, document_id: [
            SimpleNamespace(
                id=base_id,
                chunk_index=2,
                content="Selected passage.",
                chunk_metadata={},
            ),
            neighbor,
        ],
    )
    base_chunk = RetrievedChunk(
        document_id=document_id,
        chunk_id=base_id,
        filename="findings.pdf",
        content="Selected passage.",
        similarity_score=0.9,
    )
    auth = SimpleNamespace(tenant_id=uuid.uuid4(), user_id=uuid.uuid4(), bypass_scope=False)

    content, added, depth = service._execute_query_rag_tool(
        tool_name="read_retrieved_chunks",
        arguments={"chunk_ids": [str(base_id)], "neighbor_window": 1},
        auth=auth,
        current_chunks=[base_chunk],
        current_depth="standard",
        top_k=6,
        document_ids=[document_id],
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        default_search_mode="hybrid",
    )

    assert depth == "standard"
    assert len(added) == 1
    assert added[0].chunk_id == neighbor_id
    assert added[0].section_header == "Findings"
    assert added[0].page_number == 4
    assert "Adjacent passage." in content


@pytest.mark.unit_no_db
def test_generate_followups_drops_greetings_and_grounds_in_retrieved_chunks() -> None:
    answer_service = AnswerService(SimpleNamespace())

    assert (
        answer_service.generate_followups(
            query_text="hi",
            answer_text="Hello! How can I help you today?",
            tenant_id=uuid.uuid4(),
        )
        == []
    )

    chunks = [
        RetrievedChunk(
            document_id=uuid.uuid4(),
            chunk_id=uuid.uuid4(),
            filename="q4-financials.pdf",
            content="Revenue rose 18% YoY.",
            similarity_score=0.92,
            section_header="Revenue Breakdown",
            page_number=4,
        ),
        RetrievedChunk(
            document_id=uuid.uuid4(),
            chunk_id=uuid.uuid4(),
            filename="risk-memo.pdf",
            content="Supply chain exposure.",
            similarity_score=0.88,
            page_number=2,
        ),
    ]
    followups = answer_service.generate_followups(
        query_text="Summarize my indexed documents",
        answer_text="Revenue rose 18% YoY.",
        tenant_id=uuid.uuid4(),
        retrieved_chunks=chunks,
    )
    assert followups
    assert all("how can i help" not in item.lower() for item in followups)
    assert any("q4-financials.pdf" in item for item in followups)
    assert any("Revenue Breakdown" in item or "risk-memo.pdf" in item for item in followups)
