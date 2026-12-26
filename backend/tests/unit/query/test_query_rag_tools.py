from __future__ import annotations

import asyncio
import concurrent.futures
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.documents.repositories.chunks import ChunksRepository
from app.query.services.agent.agentic_runtime import (
    QueryProgressGuard,
    QueryRunState,
    resolve_effort_profile,
)
from app.query.services.agent.query_service import QueryService
from app.query.services.agent.rag_tools import (
    QUERY_RAG_TOOLS,
    QUERY_RESEARCH_TOOL_NAMES,
    query_rag_tool_selection_guidance,
)
from app.query.services.retrieval.query_classifier import QueryType
from app.query.services.retrieval.retrieval_service import RetrievedChunk
from app.query.services.synthesis.answer_service import AnswerService
from app.query.services.synthesis.trace_service import TraceCollector


@pytest.mark.unit_no_db
def test_query_rag_tools_contract_exposes_deterministic_read_only_tools() -> None:
    names = [tool["function"]["name"] for tool in QUERY_RAG_TOOLS]  # type: ignore[index]
    assert names == [
        "create_evidence_plan",
        "audit_evidence_plan",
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
def test_query_tool_selection_guide_matches_currently_available_tools() -> None:
    guidance = query_rag_tool_selection_guidance(
        {
            "create_evidence_plan",
            "audit_evidence_plan",
            "search_documents",
            "read_retrieved_chunks",
            "verify_claim_evidence",
        }
    )

    assert "create_evidence_plan" in guidance
    assert "audit_evidence_plan" in guidance
    assert "start with `search_documents`" in guidance
    assert "`read_retrieved_chunks`" in guidance
    assert "`verify_claim_evidence`" in guidance
    assert "`search_bm25_keyword`" not in guidance
    assert "`search_semantic_vector`" not in guidance
    assert "`rerank_candidates`" not in guidance
    assert "`inspect_dataset_schema`" not in guidance
    assert "reranker already ran when available" not in guidance
    assert "semantically overlapping paraphrases" in guidance

    service = QueryService.__new__(QueryService)
    service.settings = SimpleNamespace(reranking_enabled=False, reranking_provider="disabled")
    names = {
        tool["function"]["name"]
        for tool in service._query_rag_tool_schemas(
            include_delegation=False,
            include_verification=False,
        )
    }
    assert {"create_evidence_plan", "audit_evidence_plan"} <= names


@pytest.mark.unit_no_db
def test_research_subagents_are_offered_tools_their_routing_guide_supports() -> None:
    assert {"inspect_dataset_schema", "analyze_dataset"} <= QUERY_RESEARCH_TOOL_NAMES
    assert "delegate_research" not in QUERY_RESEARCH_TOOL_NAMES
    assert "set_retrieval_depth" not in QUERY_RESEARCH_TOOL_NAMES
    assert "create_evidence_plan" not in QUERY_RESEARCH_TOOL_NAMES
    assert "audit_evidence_plan" not in QUERY_RESEARCH_TOOL_NAMES

    service = QueryService.__new__(QueryService)
    service.settings = SimpleNamespace(reranking_enabled=False, reranking_provider="disabled")
    lead_tools = service._query_rag_tool_schemas(
        include_delegation=False,
        include_verification=False,
        include_plan=False,
        include_audit=True,
    )
    search_schema = next(
        tool["function"] for tool in lead_tools if tool["function"]["name"] == "search_documents"
    )
    assert "task_id" in search_schema["parameters"]["required"]

    available = {
        tool["function"]["name"]  # type: ignore[index]
        for tool in QUERY_RAG_TOOLS
        if tool["function"]["name"] in QUERY_RESEARCH_TOOL_NAMES  # type: ignore[index]
    }
    assert QUERY_RESEARCH_TOOL_NAMES <= available


@pytest.mark.unit_no_db
def test_effort_profiles_guide_depth_without_call_or_agent_quotas() -> None:
    quick = resolve_effort_profile("quick", QueryType.FACTUAL)
    adaptive_comparison = resolve_effort_profile("adaptive", QueryType.COMPARISON)
    adaptive_factual = resolve_effort_profile("adaptive", QueryType.FACTUAL)
    ultra = resolve_effort_profile("ultra", QueryType.FACTUAL)

    assert quick.initial_depth == "quick"
    assert adaptive_comparison.profile == adaptive_factual.profile == "adaptive"
    assert adaptive_comparison.initial_depth == adaptive_factual.initial_depth == "standard"
    assert all(
        profile.maximum_profile == "ultra"
        for profile in (quick, adaptive_comparison, adaptive_factual, ultra)
    )
    assert "shortest evidence path" in quick.effort_instruction
    assert "most thorough" in ultra.effort_instruction
    shared = QueryRunState(quick)
    assert shared.effort_profile is quick
    assert shared.started_at > 0


@pytest.mark.unit_no_db
def test_run_state_shares_the_effort_profile_with_child_research() -> None:
    standard = resolve_effort_profile("standard", QueryType.FACTUAL)
    shared = QueryRunState(standard)

    assert shared.effort_profile is standard
    assert shared.started_at > 0


@pytest.mark.unit_no_db
def test_research_delegation_queues_tasks_above_eight_workers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    effort_profile = resolve_effort_profile("standard", QueryType.FACTUAL)
    run_state = QueryRunState(effort_profile)
    service = QueryService.__new__(QueryService)
    child_runner = MagicMock(return_value=("Research complete.", []))
    service._run_query_research_subagent_isolated = child_runner
    original_executor = concurrent.futures.ThreadPoolExecutor
    requested_worker_counts: list[int] = []

    def recording_executor(*, max_workers: int, thread_name_prefix: str):
        requested_worker_counts.append(max_workers)
        return original_executor(max_workers=max_workers, thread_name_prefix=thread_name_prefix)

    monkeypatch.setattr(
        "app.query.services.agent.query_service.concurrent.futures.ThreadPoolExecutor",
        recording_executor,
    )
    common = {
        "auth": SimpleNamespace(),
        "current_chunks": [],
        "current_depth": "standard",
        "maximum_depth": "ultra",
        "top_k": 10,
        "document_ids": None,
        "created_at_from": None,
        "created_at_to": None,
        "source_types": None,
        "min_extraction_coverage": None,
        "max_extraction_coverage": None,
        "default_search_mode": "hybrid",
        "provider_candidate": object(),
        "run_state": run_state,
    }

    result, _, _ = service._execute_query_rag_tool(
        tool_name="delegate_research",
        arguments={
            "tasks": [
                {"question": f"Independent question number {number}"} for number in range(1, 10)
            ]
        },
        **common,
    )
    assert result.startswith("Parallel research completed")
    assert requested_worker_counts == [8]
    assert child_runner.call_count == 9

    result_again, chunks, _ = service._execute_query_rag_tool(
        tool_name="delegate_research",
        arguments={"tasks": [{"question": "Third independent question"}]},
        **common,
    )
    assert result_again.startswith("Parallel research completed")
    assert chunks == []
    assert requested_worker_counts == [8, 1]
    assert child_runner.call_count == 10


@pytest.mark.unit_no_db
def test_progress_guard_stops_only_after_consecutive_unchanged_rounds() -> None:
    guard = QueryProgressGuard(no_progress_round_limit=3)
    unchanged = (frozenset({"chunk-1"}), "deep")
    changed = (frozenset({"chunk-1", "chunk-2"}), "deep")

    assert not guard.observe(before=unchanged, after=unchanged)
    assert not guard.observe(before=unchanged, after=unchanged)
    assert not guard.observe(before=unchanged, after=changed)
    assert not guard.observe(before=unchanged, after=unchanged)
    assert not guard.observe(before=unchanged, after=unchanged)
    assert guard.observe(before=unchanged, after=unchanged)


@pytest.mark.unit_no_db
def test_progress_guard_uses_shared_request_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    guard = QueryProgressGuard(maximum_runtime_seconds=10)
    monkeypatch.setattr(
        "app.query.services.agent.agentic_runtime.time.monotonic",
        lambda: guard.started_at + 11,
    )

    assert guard.observe(before=("before",), after=("progress",))
    assert guard.stop_reason == "request_deadline"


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
            include_plan=False,
            include_audit=False,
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
def test_identical_search_requests_share_a_turn_local_cache_key() -> None:
    service = QueryService.__new__(QueryService)
    service.normalize_query = lambda query: " ".join(query.split())
    cache_key = {
        "default_search_mode": "hybrid",
        "current_depth": "standard",
        "maximum_depth": "deep",
    }

    first = service._query_search_cache_key(
        tool_name="search_documents",
        arguments={"query": "  How does   retrieval work? ", "mode": "hybrid"},
        **cache_key,
    )
    duplicate = service._query_search_cache_key(
        tool_name="search_documents",
        arguments={"query": "how does retrieval work?", "mode": "hybrid"},
        **cache_key,
    )
    different_mode = service._query_search_cache_key(
        tool_name="search_documents",
        arguments={"query": "How does retrieval work?", "mode": "semantic"},
        **cache_key,
    )
    assert first == duplicate
    assert first != different_mode
    assert (
        service._query_search_cache_key(
            tool_name="read_retrieved_chunks",
            arguments={"query": "How does retrieval work?"},
            **cache_key,
        )
        is None
    )


@pytest.mark.unit_no_db
def test_query_parallelizes_only_distinct_same_depth_search_only_batches() -> None:
    service = QueryService.__new__(QueryService)
    service.normalize_query = lambda query: " ".join(query.split())
    service.settings = SimpleNamespace(query_top_k_min=1, query_top_k_max=20)
    service._retrieve_with_trace = lambda **_: {"retrieved_chunks": [], "trace": None}
    service._unindexed_title_notice = lambda **_: ""
    calls = [
        {
            "id": "search-1",
            "function": {
                "name": "search_documents",
                "arguments": '{"query":"product retention","mode":"hybrid"}',
            },
        },
        {
            "id": "search-2",
            "function": {
                "name": "search_bm25_keyword",
                "arguments": {"query": "exact account code", "depth": "standard"},
            },
        },
    ]
    common = {
        "current_depth": "standard",
        "maximum_depth": "ultra",
        "default_search_mode": "hybrid",
    }

    specs = service._parallel_query_search_specs(calls, **common)
    assert [spec[0] for spec in specs] == ["search-1", "search-2"]
    assert [spec[1] for spec in specs] == ["search_documents", "search_bm25_keyword"]

    different_depth = [
        calls[0],
        {
            "id": "search-deep",
            "function": {
                "name": "search_semantic_vector",
                "arguments": '{"query":"meaning","depth":"deep"}',
            },
        },
    ]
    mixed_stateful_call = [
        calls[0],
        {
            "id": "change-depth",
            "function": {
                "name": "set_retrieval_depth",
                "arguments": '{"depth":"quick"}',
            },
        },
    ]
    duplicate_search = [calls[0], {**calls[0], "id": "duplicate"}]
    overlapping_modes = [
        calls[0],
        {
            "id": "same-question-bm25",
            "function": {
                "name": "search_bm25_keyword",
                "arguments": '{"query":"product retention"}',
            },
        },
    ]
    assert service._parallel_query_search_specs(different_depth, **common) == []
    assert service._parallel_query_search_specs(mixed_stateful_call, **common) == []
    assert service._parallel_query_search_specs(duplicate_search, **common) == []
    assert service._parallel_query_search_specs(overlapping_modes, **common) == []
    independent_topics = [
        "climate policy legislation",
        "machine learning neural networks",
        "ancient roman architecture",
        "ocean currents marine biology",
        "accounting depreciation schedules",
        "employee leave entitlements",
    ]
    expanded_searches = [
        {
            "id": f"search-{index}",
            "function": {
                "name": "search_semantic_vector",
                "arguments": {"query": topic},
            },
        }
        for index, topic in enumerate(independent_topics)
    ]
    assert len(service._parallel_query_search_specs(expanded_searches, **common)) == 6
    malformed_tool_name = [
        calls[0],
        {"id": "malformed", "function": {"name": [], "arguments": "{}"}},
    ]
    assert service._parallel_query_search_specs(malformed_tool_name, **common) == []
    assert service._query_search_cache_key(
        tool_name="search_documents",
        arguments={"query": "valid", "mode": [], "depth": []},
        **{
            "default_search_mode": "hybrid",
            "current_depth": "standard",
            "maximum_depth": "deep",
        },
    ) == ("valid", "hybrid", "standard")
    malformed_depth_result = service._execute_query_rag_tool(
        tool_name="search_documents",
        arguments={"query": "valid", "mode": [], "depth": []},
        auth=SimpleNamespace(tenant_id=uuid.uuid4(), user_id=uuid.uuid4()),
        current_chunks=[],
        current_depth="standard",
        maximum_depth="deep",
        top_k=5,
        document_ids=None,
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        default_search_mode="hybrid",
    )
    assert malformed_depth_result[2] == "standard"


@pytest.mark.unit_no_db
def test_query_search_batch_tasks_overlap_and_keep_planner_order() -> None:
    service = QueryService.__new__(QueryService)
    specs = [
        ("first", "search_documents", {"query": "first"}),
        ("second", "search_semantic_vector", {"query": "second"}),
    ]

    async def run_batch() -> list[str]:
        started: list[str] = []
        both_started = asyncio.Event()
        release = asyncio.Event()

        async def execute(name: str, arguments: dict[str, str]) -> str:
            started.append(arguments["query"])
            if len(started) == 2:
                both_started.set()
            await release.wait()
            return f"{name}:{arguments['query']}"

        tasks = service._start_parallel_query_search_tasks(
            specs,
            task_factory=execute,
        )
        await asyncio.wait_for(both_started.wait(), timeout=1)
        release.set()
        return [result for result in await asyncio.gather(tasks["first"], tasks["second"])]

    results = asyncio.run(run_batch())
    assert results == ["search_documents:first", "search_semantic_vector:second"]


@pytest.mark.unit_no_db
def test_retrieval_trace_contains_only_ranked_evidence_not_reference_injection() -> None:
    service = QueryService.__new__(QueryService)
    evidence = RetrievedChunk(
        document_id=uuid.uuid4(),
        chunk_id=uuid.uuid4(),
        filename="paper.pdf",
        content="The measured result is 12 percent.",
        similarity_score=0.73,
    )
    service.retrieval = MagicMock()
    service.retrieval.retrieve.return_value = [evidence]
    service.auth = SimpleNamespace(tenant_id=uuid.uuid4(), user_id=uuid.uuid4())
    result = service._retrieve_with_trace(
        auth=service.auth,
        normalized_query="measured result",
        top_k=5,
        document_ids=None,
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        search_mode="hybrid",
    )

    assert result["retrieved_chunks"] == [evidence]
    assert result["retrieved_chunks"][0].similarity_score == 0.73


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
def test_search_tool_reports_the_retrieval_stages_that_actually_ran() -> None:
    service = QueryService.__new__(QueryService)
    service.settings = SimpleNamespace(query_top_k_min=1, query_top_k_max=20)
    service.db = MagicMock()
    service.normalize_query = lambda query: query.strip()
    trace = TraceCollector(search_strategy="hybrid")
    trace.set_metadata(
        retrieval_method="hybrid",
        vector_search_ran=True,
        bm25_search_ran=True,
        bm25_backend="fts5",
        semantic_candidate_count=12,
        bm25_candidate_count=9,
        fusion_method="rrf",
        embedding_provider="sentence-transformers",
        embedding_model="Qwen/Qwen3-Embedding-0.6B",
        reranking_enabled=True,
        reranking_applied=True,
        reranker_provider="sentence-transformers",
        reranker_model="Qwen/Qwen3-Reranker-0.6B",
        reranker_candidate_count=8,
        reranker_selected_count=5,
    )
    chunk = RetrievedChunk(
        document_id=uuid.uuid4(),
        chunk_id=uuid.uuid4(),
        filename="retrieval-guide.pdf",
        content="Hybrid retrieval combines lexical and semantic matches.",
        similarity_score=0.93,
    )
    service._retrieve_with_trace = MagicMock(
        return_value={"retrieved_chunks": [chunk], "trace": trace}
    )

    result, chunks, _depth = service._execute_query_rag_tool(
        tool_name="search_documents",
        arguments={"query": "How does retrieval combine results?"},
        auth=SimpleNamespace(tenant_id=uuid.uuid4(), user_id=uuid.uuid4()),
        current_chunks=[],
        current_depth="standard",
        top_k=5,
        document_ids=[chunk.document_id],
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        default_search_mode="hybrid",
    )

    assert chunks == [chunk]
    assert "BM25 term search found 9" in result
    assert "SQLite FTS5 index" in result
    assert "embedding vector search found 12" in result
    assert "reciprocal-rank fusion (RRF)" in result
    assert "query embedded with sentence-transformers/Qwen/Qwen3-Embedding-0.6B" in result
    assert "reranked 8 candidates with Qwen/Qwen3-Reranker-0.6B, kept 5" in result


@pytest.mark.unit_no_db
def test_pipeline_summary_says_when_vector_and_reranker_stages_did_not_run() -> None:
    trace = TraceCollector(search_strategy="keyword")
    trace.set_metadata(
        retrieval_method="keyword",
        vector_search_ran=False,
        bm25_search_ran=True,
        bm25_candidate_count=3,
        fusion_method="none",
        reranking_enabled=False,
        reranking_applied=False,
        reranker_failure_reason="reranking_disabled",
    )

    summary = QueryService._retrieval_pipeline_summary("keyword", trace)

    assert "BM25 term search found 3" in summary
    assert "vector search not run" not in summary
    assert "reranker not applied (disabled in settings)" in summary


@pytest.mark.unit_no_db
def test_pipeline_summary_reports_embedded_ann_index_state_without_overclaiming() -> None:
    trace = TraceCollector(search_strategy="semantic")
    trace.set_metadata(
        retrieval_method="semantic",
        vector_search_ran=True,
        vector_search_backend="qdrant_edge",
        vector_index_algorithm="hnsw_available",
        vector_indexed_vectors=10_000,
        vector_index_point_count=10_000,
        semantic_candidate_count=20,
    )

    summary = QueryService._retrieval_pipeline_summary("semantic", trace)

    assert "embedded Qdrant Edge index (HNSW available)" in summary


@pytest.mark.unit_no_db
def test_explicit_rerank_tool_reports_model_and_applied_state() -> None:
    service = QueryService.__new__(QueryService)
    service.settings = SimpleNamespace(query_top_k_min=1, query_top_k_max=20)
    service.db = MagicMock()
    service.normalize_query = lambda query: query.strip()
    chunk = RetrievedChunk(
        document_id=uuid.uuid4(),
        chunk_id=uuid.uuid4(),
        filename="retrieval-guide.pdf",
        content="Rerank this evidence.",
        similarity_score=0.8,
    )

    def rerank_chunks(**kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            chunks=kwargs["chunks"],
            metadata=SimpleNamespace(
                applied=True,
                provider="sentence-transformers",
                model="Qwen/Qwen3-Reranker-0.6B",
            ),
        )

    service.retrieval = SimpleNamespace(reranker=SimpleNamespace(rerank_chunks=rerank_chunks))
    result, ranked, _depth = service._execute_query_rag_tool(
        tool_name="rerank_candidates",
        arguments={"query": "retrieval evidence", "chunk_ids": [str(chunk.chunk_id)]},
        auth=SimpleNamespace(tenant_id=uuid.uuid4(), user_id=uuid.uuid4()),
        current_chunks=[chunk],
        current_depth="standard",
        top_k=5,
        document_ids=[chunk.document_id],
        created_at_from=None,
        created_at_to=None,
        source_types=None,
        min_extraction_coverage=None,
        max_extraction_coverage=None,
        default_search_mode="hybrid",
    )

    assert len(ranked) == 1
    assert "Reranked 1 candidates with sentence-transformers/Qwen/Qwen3-Reranker-0.6B" in result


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
