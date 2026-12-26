from __future__ import annotations

import asyncio
import concurrent.futures
import hashlib
import json
import logging
import re
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, cast

from app.auth.dependencies import AuthContext
from app.core.config import Settings
from app.documents.repositories.chunks import ChunksRepository, RetrievedChunkRow
from app.providers.services.core.types import ProviderSelectionCandidate
from app.query.services.agent.agentic_runtime import (
    QueryRunState,
)
from app.query.services.agent.evidence_plan import QueryEvidencePlan, near_duplicate_search
from app.query.services.agent.rag_tools import (
    MAX_QUERY_RAG_CONTEXT_CHARS,
)
from app.query.services.indexing.dataset_indexing import (
    QueryDatasetIndexService,
    execute_dataset_plan,
    is_tabular_document,
)
from app.query.services.retrieval.retrieval_service import RetrievedChunk
from app.query.services.synthesis.trace_service import TraceCollector

logger = logging.getLogger(__name__)
UTC = getattr(datetime, "UTC", timezone.utc)  # noqa: UP017

_DOCUMENT_COUNT_QUERY_RE = re.compile(
    r"(?i)(?:\bhow many\b|\bnumber of\b|\bcount\b).*\b(?:documents?|files?|pdfs?)\b|"
    r"\b(?:documents?|files?|pdfs?)\b.*\b(?:count|total|number)\b"
)
_DOCUMENT_LIST_QUERY_RE = re.compile(
    r"(?i)\b(?:which|what|list|show)\b.*\b(?:documents?|files?|pdfs?)\b|"
    r"\bwhat documents do you have\b|"
    r"\bwhich documents do you have\b"
)
_DOCUMENT_METADATA_QUERY_RE = re.compile(
    r"(?i)\b(latest|last uploaded|recent|indexed|failed|queued|embedding model|embedder|storage|size|sizes|total storage|uploaded today|uploaded yesterday|this week|this month|named|name contains|filename)\b"
)
_DOC_STATUS_RE = re.compile(
    r"(?i)\b(indexed|failed|dead[_ -]?lettered|queued|embedding|chunking|parsing|downloading)\b"
)
_NAMED_FILTER_RE = re.compile(
    r'(?i)\b(?:named|filename|name contains)\s+"([^"]+)"|\b(?:named|filename|name contains)\s+([^\n]+)$'
)
_COLLECTION_QUERY_RE = re.compile(r"(?i)\bcollection[s]?\b")
_QUALITY_QUERY_RE = re.compile(r"(?i)\b(low quality|quality|confidence|yield|quarantined)\b")
_OCR_VISION_QUERY_RE = re.compile(r"(?i)\b(ocr|vision)\b")
_FAILURE_DIAG_QUERY_RE = re.compile(
    r"(?i)\b(why did .* fail|failed ingestion|failure reason|last error|dead letter)\b"
)
_CONTENT_FILTER_QUERY_RE = re.compile(
    r"(?i)\b(mention|mentions|contains|contain|talk about|discuss|about)\b"
)
_QUOTED_TERM_RE = re.compile(r'"([^"]+)"')
_COMPARISON_QUERY_RE = re.compile(
    r"(?i)\b(compare|comparison|differences?|versus|vs\.?|side[- ]by[- ]side)\b"
)
_DOCUMENT_CONTENT_OVERRIDE_RE = re.compile(
    r"(?i)\b(?:inside|within|from|in|across)\s+(?:the\s+|my\s+)?(?:indexed\s+)?(?:pdf|document|documents|file|files|paper|papers)\b|"
    r"\b(?:title|topic|summary|abstract|introduction|section|findings?|insights?|takeaways?)\b.*\b(?:inside|within|from|in|across)\b|"
    r"\bwhat is the title of\b.*\b(?:pdf|document|paper|content)\b|"
    r"\btext inside\b|\bcontent inside\b|"
    r"\b(?:heading|headings|subheading|subheadings|outline|section headings?)\b"
)
_DOCUMENT_CONTENT_INTENT_RE = re.compile(
    r"(?i)\b("
    r"explain|summari[sz]e|describe|tell me about|walk me through|interpret|analy[sz]e|"
    r"what does|why does|how does|compare|contrast|outline|headings?|subheadings?|"
    r"sections?|table\b|figure\b|diagram\b|chart\b|line\b|paragraph\b|quote\b|passage\b|"
    r"topic\b|abstract\b|introduction\b|conclusion\b|method(?:s)?\b|results?\b|discussion\b"
    r")\b"
)
_DOCUMENT_OPERATIONAL_METADATA_RE = re.compile(
    r"(?i)\b("
    r"how many|number of|count|which documents do you have|what documents do you have|"
    r"list all uploaded|uploaded|latest|last uploaded|recent|indexed|failed|queued|"
    r"storage|size|sizes|total storage|collection|collections|embedding model|embedder|"
    r"provider|runtime|filename|named|name contains|status"
    r")\b"
)
_DOCUMENT_OUTLINE_QUERY_RE = re.compile(
    r"(?i)\b(?:show|list|give|extract|what are)\b.*\b(?:heading|headings|subheading|subheadings|outline|sections?)\b|"
    r"\b(?:heading|headings|subheading|subheadings|outline|table of contents)\b"
)
_SECTION_HEADING_LINE_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\s+)?(?:abstract|introduction|background|preliminar(?:y|ies)|related work|method(?:s)?|approach|architecture|experiments?|results?|discussion|conclusion|references|appendix\b.*)$",
    re.IGNORECASE,
)
_TITLE_CANDIDATE_RE = re.compile(r"^[A-Z][A-Za-z0-9,:;()'\"/+& -]{12,140}$")
_COLLECTION_ANALYSIS_QUERY_RE = re.compile(
    r"(?i)\b(best collection|strongest collection|collection summary|qel connect summary|"
    r"summari[sz]e .*(?:collection|qel connect)|strongest coverage|best collection for|"
    r"best collection to|which collection .*coverage|qel connect .*coverage)\b"
)
_COLLECTION_FILTER_RE = re.compile(
    r'(?i)\b(?:in|from|inside)\s+collection\s+"([^"]+)"|'
    r"\bcollection\s+named\s+\"([^\"]+)\"|"
    r"\bcollection\s+([a-z0-9][a-z0-9 _/\-]{1,80})|"
    r'\b(?:in|from|inside)\s+qel\s+connect\s+"([^"]+)"|'
    r"\bqel\s+connect\s+named\s+\"([^\"]+)\"|"
    r"\bqel\s+connect\s+([a-z0-9][a-z0-9 _/\-]{1,80})"
)
_EMBEDDING_MODEL_FILTER_RE = re.compile(
    r'(?i)\b(?:using|use|with)\s+(?:embedding model|embedder)\s+"([^"]+)"|'
    r"\b(?:using|use|with)\s+(?:embedding model|embedder)\s+([a-z0-9._:/\-]+)|"
    r"\b(?:embedding model|embedder)\s+\"([^\"]+)\""
)
_BATCH_QUESTION_SPLIT_RE = re.compile(r"\n+")
_FALLBACK_LIST_RE = re.compile(r"(?i)\b(if not|otherwise|else|if none|if no match)\b")
_EXACT_DATASET_QUERY_RE = re.compile(
    r"(?i)\b(count|how many|sum|total|average|avg|mean|minimum|maximum|min|max|"
    r"filter|sort|order|group|rank|top\s+\d+|bottom\s+\d+|calculate|percentage|"
    r"distinct|unique values?|rows? matching|matching rows?|show|list|display|find|"
    r"select|which|who|where|highest|lowest|largest|smallest|greater than|less than|"
    r"between|breakdown|distribution)\b"
)
UTC = getattr(datetime, "UTC", timezone.utc)  # noqa: UP017


class QueryRagToolExecutionMixin:
    """Deterministic RAG tool execution, search cache keys, and parallel batching."""

    def _execute_query_rag_tool_isolated(
        self, *, settings: Settings, **kwargs: Any
    ) -> tuple[str, list[RetrievedChunk], str]:
        """Execute a read-only Query tool with its own tenant-scoped DB session."""

        from app.platform.database.session import managed_db_session, set_db_tenant_context

        auth = kwargs.get("auth")
        if not isinstance(auth, AuthContext):
            raise TypeError("Query tool execution requires an authenticated context.")
        with managed_db_session() as tool_db:
            set_db_tenant_context(tool_db, auth.tenant_id)
            from . import QueryService

            tool_service = QueryService(tool_db, settings)
            return tool_service._execute_query_rag_tool(**kwargs)

    def _execute_query_rag_tool(
        self,
        *,
        tool_name: Any,
        arguments: dict[str, Any],
        auth: AuthContext,
        current_chunks: list[RetrievedChunk],
        current_depth: str,
        maximum_depth: str = "ultra",
        top_k: int,
        document_ids: list[uuid.UUID] | None,
        created_at_from: datetime | None,
        created_at_to: datetime | None,
        source_types: list[str] | None,
        min_extraction_coverage: float | None,
        max_extraction_coverage: float | None,
        default_search_mode: str,
        provider_candidate: ProviderSelectionCandidate | None = None,
        run_state: QueryRunState | None = None,
        parent_tool_call_id: str | None = None,
        progress_callback: Callable[[dict[str, Any]], None] | None = None,
        planner_state: QueryEvidencePlan | None = None,
    ) -> tuple[str, list[RetrievedChunk], str]:
        if tool_name == "create_evidence_plan":
            if planner_state is None:
                return "Plan tool unavailable outside the lead Query planner.", [], current_depth
            return planner_state.create(arguments), [], current_depth
        if tool_name == "audit_evidence_plan":
            if planner_state is None:
                return (
                    "Evidence audit unavailable outside the lead Query planner.",
                    [],
                    current_depth,
                )
            return planner_state.complete(arguments, current_chunks), [], current_depth
        if tool_name == "delegate_research":
            raw_tasks = arguments.get("tasks")
            if not isinstance(raw_tasks, list) or not raw_tasks:
                return "No valid independent research tasks were provided.", [], current_depth
            if provider_candidate is None:
                return (
                    "Research delegation is unavailable because no chat model is selected.",
                    [],
                    current_depth,
                )
            tasks: list[tuple[str, str, str]] = []
            seen_questions: set[str] = set()
            for item in raw_tasks:
                if not isinstance(item, dict):
                    continue
                question = item.get("question")
                if not isinstance(question, str) or not question.strip() or len(question) > 1000:
                    continue
                normalized_question = self.normalize_query(question)
                key = normalized_question.casefold()
                if key in seen_questions:
                    continue
                seen_questions.add(key)
                focus = item.get("focus")
                focus = focus.strip()[:300] if isinstance(focus, str) else ""
                agent_id = str(uuid.uuid4())
                tasks.append((agent_id, normalized_question, focus))
            if not tasks:
                return "No valid independent research tasks were provided.", [], current_depth

            parent_id = parent_tool_call_id or "query_research"
            for agent_id, question, focus in tasks:
                if progress_callback is not None:
                    progress_callback(
                        {
                            "code": f"query_agent_{agent_id}",
                            "label": f"Research subagent: {focus or question[:64]}",
                            "state": "running",
                            "detail": "Assigned an independent, read-only research task in the current document scope.",
                            "activity_kind": "agent",
                            "agent_id": agent_id,
                            "parent_tool_call_id": parent_id,
                            "tool_name": "delegate_research",
                            "tool_request": json.dumps(
                                {"question": question, "focus": focus}, ensure_ascii=False
                            ),
                        }
                    )

            all_chunks: list[RetrievedChunk] = []
            summaries: list[str] = []
            with concurrent.futures.ThreadPoolExecutor(
                # Bound simultaneous Python worker threads to protect a local
                # desktop process; queued children remain part of the model's
                # dynamic delegation plan and are not dropped.
                max_workers=min(len(tasks), 8),
                thread_name_prefix="query-research",
            ) as executor:
                futures = {
                    executor.submit(
                        self._run_query_research_subagent_isolated,
                        query=question,
                        focus=focus,
                        agent_id=agent_id,
                        parent_tool_call_id=parent_id,
                        candidate=provider_candidate,
                        run_state=run_state,
                        auth=auth,
                        current_depth=current_depth,
                        maximum_depth=maximum_depth,
                        top_k=top_k,
                        document_ids=document_ids,
                        created_at_from=created_at_from,
                        created_at_to=created_at_to,
                        source_types=source_types,
                        min_extraction_coverage=min_extraction_coverage,
                        max_extraction_coverage=max_extraction_coverage,
                        default_search_mode=default_search_mode,
                        progress_callback=progress_callback,
                    ): (agent_id, question, focus)
                    for agent_id, question, focus in tasks
                }
                for future in concurrent.futures.as_completed(futures):
                    agent_id, question, focus = futures[future]
                    try:
                        result_text, chunks = future.result()
                        all_chunks.extend(chunks)
                        summaries.append(result_text)
                        state = "completed"
                        detail = f"Researcher returned {len(chunks)} evidence chunks."
                        tool_result = result_text
                    except Exception as exc:  # noqa: BLE001
                        logger.exception("Query research subagent failed.")
                        state = "error"
                        detail = f"Researcher failed ({type(exc).__name__})."
                        tool_result = detail
                    if progress_callback is not None:
                        progress_callback(
                            {
                                "code": f"query_agent_{agent_id}",
                                "label": f"Research subagent: {focus or question[:64]}",
                                "state": state,
                                "detail": detail,
                                "activity_kind": "agent",
                                "agent_id": agent_id,
                                "parent_tool_call_id": parent_id,
                                "tool_name": "delegate_research",
                                "tool_request": json.dumps(
                                    {"question": question, "focus": focus}, ensure_ascii=False
                                ),
                                "tool_result": tool_result[:500],
                            }
                        )
            unique_chunks: list[RetrievedChunk] = []
            known_ids: set[uuid.UUID] = set()
            for chunk in all_chunks:
                if chunk.chunk_id not in known_ids:
                    known_ids.add(chunk.chunk_id)
                    unique_chunks.append(chunk)
            return (
                "Parallel research completed. Each researcher used its own read-only retrieval "
                "tools inside the same authorized Query scope.\n\n"
                + "\n\n".join(summaries)[:MAX_QUERY_RAG_CONTEXT_CHARS],
                unique_chunks,
                current_depth,
            )

        if tool_name == "set_retrieval_depth":
            depth = arguments.get("depth")
            if depth not in {"quick", "standard", "deep", "ultra"}:
                return "Invalid depth; retained the current setting.", [], current_depth
            effective_depth = self._bounded_retrieval_depth(depth, maximum_depth)
            return (
                (
                    f"Subsequent searches will use {effective_depth} retrieval depth."
                    if effective_depth == depth
                    else f"Requested {depth}; using {effective_depth}, the maximum supported retrieval depth."
                ),
                [],
                effective_depth,
            )

        if tool_name == "get_document_outline":
            doc, error = self._resolve_authorized_document(
                auth=auth,
                document_ids=document_ids,
                raw_document_id=arguments.get("document_id"),
            )
            if doc is None:
                return (
                    error or "Document not found or not accessible in this scope.",
                    [],
                    current_depth,
                )
            chunks_repo = ChunksRepository(self.db)
            doc_chunks = chunks_repo.get_by_document_id(
                tenant_id=auth.tenant_id,
                document_id=doc.id,
                limit=400,
            )
            if not doc_chunks:
                return (
                    f"Document {doc.filename} is authorized but has no extracted chunks yet "
                    f"(status={doc.status}). Its outline cannot be read from the index.",
                    [],
                    current_depth,
                )
            title, headings = self._extract_document_outline_from_chunks(
                [chunk.content for chunk in doc_chunks]
            )
            pages = sorted(
                {
                    page_number
                    for chunk in doc_chunks
                    if isinstance(page_number := chunk.chunk_metadata.get("page_number"), int)
                }
            )
            lines = [
                f"Document outline for {doc.filename} (document_id={doc.id})",
                f"status={doc.status} | chunks={len(doc_chunks)}"
                + (f" | pages={pages[0]}-{pages[-1]}" if pages else ""),
            ]
            if title:
                lines.append(f"Title: {title}")
            if headings:
                lines.append("Sections:")
                lines.extend(f"- {heading}" for heading in headings[:80])
            else:
                lines.append(
                    "No section headings were detected. Use `read_document_pages` to inspect "
                    "the document text directly."
                )
            return "\n".join(lines)[:MAX_QUERY_RAG_CONTEXT_CHARS], [], current_depth

        if tool_name == "list_scope_documents":
            raw_limit = arguments.get("limit", 25)
            limit = max(1, min(50, int(raw_limit))) if isinstance(raw_limit, int) else 25
            docs = self._resolve_scope_documents(auth=auth, document_ids=document_ids, limit=limit)
            if not docs:
                return "0 authorized documents found in this scope.", [], current_depth
            chunks_repo = ChunksRepository(self.db)
            stats = chunks_repo.get_chunk_stats_by_document_ids(
                tenant_id=auth.tenant_id,
                document_ids=[doc.id for doc in docs],
            )
            lines = [f"Authorized scope contains {len(docs)} document(s):"]
            for doc in docs:
                doc_stats = stats.get(doc.id)
                chunk_count = int(getattr(doc_stats, "chunk_count", 0) or 0) if doc_stats else 0
                tabular = is_tabular_document(doc)
                lines.append(
                    f"- document_id={doc.id} | filename={doc.filename} | status={doc.status} "
                    f"| chunks={chunk_count} | tabular={tabular}"
                )
            return "\n".join(lines)[:MAX_QUERY_RAG_CONTEXT_CHARS], [], current_depth

        if tool_name == "web_search":
            from app.providers.services import ProviderRegistry, WebSearchRequest
            from app.providers.services.core.selection_service import ProviderSelectionService

            raw_query = str(arguments.get("query") or "").strip()[:512]
            if not raw_query:
                return (
                    json.dumps({"status": "error", "message": "Web search query is required."}),
                    [],
                    current_depth,
                )
            try:
                max_results = max(1, min(10, int(arguments.get("limit") or 5)))
            except (TypeError, ValueError):
                max_results = 5
            try:
                selection = ProviderSelectionService(self.db, self.settings).resolve_web_search(
                    tenant_id=auth.tenant_id,
                    workspace_id=None,
                    actor_user_id=auth.user_id,
                )
                if not selection.candidates:
                    return (
                        json.dumps(
                            {
                                "status": "error",
                                "message": (
                                    "No web search provider configured "
                                    "(configure SearXNG or Tavily in Providers)."
                                ),
                            }
                        ),
                        [],
                        current_depth,
                    )
                candidate = selection.candidates[0]
                provider = ProviderRegistry(self.settings).get_web_search_provider_from_selection(
                    candidate
                )
                req = WebSearchRequest(
                    query=raw_query,
                    max_results=max_results,
                    timeout_seconds=15,
                    include_answer=False,
                    include_raw_content=False,
                    provider_name=str(getattr(candidate, "provider_type", "")),
                    metadata={
                        "tenant_id": str(auth.tenant_id),
                        "user_id": str(auth.user_id),
                    },
                )
                resp = provider.search(req)
                web_results = [
                    {
                        "title": str(item.title or "Source"),
                        "url": str(item.url),
                        "snippet": str(item.content or "")[:800],
                        "source": str(getattr(item, "source", "web_search")),
                    }
                    for item in resp.results[:max_results]
                ]
                citations = [
                    {
                        "id": idx,
                        "title": str(item["title"]),
                        "url": str(item["url"]),
                        "snippet": str(item["snippet"]),
                        "source": str(item["source"]),
                    }
                    for idx, item in enumerate(web_results, start=1)
                ]
                return (
                    json.dumps({"results": web_results, "citations": citations})[
                        :MAX_QUERY_RAG_CONTEXT_CHARS
                    ],
                    [],
                    current_depth,
                )
            except Exception as exc:  # noqa: BLE001
                return (
                    json.dumps({"status": "error", "message": f"Web search failed: {exc}"}),
                    [],
                    current_depth,
                )

        if tool_name == "verify_claim_evidence":
            raw_claims = arguments.get("claims")
            if not isinstance(raw_claims, list) or not raw_claims:
                return "No claim references were provided for evidence checking.", [], current_depth
            permitted = {str(chunk.chunk_id): chunk for chunk in current_chunks}
            results: list[dict[str, Any]] = []
            for item in raw_claims[:8]:
                if not isinstance(item, dict):
                    continue
                claim = item.get("claim")
                raw_chunk_ids = item.get("chunk_ids")
                if not isinstance(claim, str) or not claim.strip() or len(claim) > 500:
                    continue
                requested_ids = (
                    [value for value in raw_chunk_ids[:4] if isinstance(value, str)]
                    if isinstance(raw_chunk_ids, list)
                    else []
                )
                evidence = []
                for chunk_id in requested_ids:
                    evidence_chunk = permitted.get(chunk_id)
                    if evidence_chunk is None:
                        continue
                    evidence.append(
                        {
                            "chunk_id": chunk_id,
                            "document_id": str(evidence_chunk.document_id),
                            "filename": evidence_chunk.filename,
                            "page_number": evidence_chunk.page_number,
                            "section_header": evidence_chunk.section_header,
                            "source_type": evidence_chunk.source_type,
                            "content_sha256": hashlib.sha256(
                                evidence_chunk.content.encode("utf-8", errors="replace")
                            ).hexdigest(),
                            "passage": evidence_chunk.content[:2000],
                        }
                    )
                results.append(
                    {
                        "claim": claim.strip(),
                        "references_found": len(evidence),
                        "requested_chunk_ids": requested_ids,
                        "missing_or_unretrieved_chunk_ids": [
                            chunk_id for chunk_id in requested_ids if chunk_id not in permitted
                        ],
                        "evidence": evidence,
                    }
                )
            if not results:
                return "No valid claim references were provided.", [], current_depth
            return (
                "Claim reference audit only: every returned passage is from evidence retrieved "
                "in this authorized Query turn. Missing IDs are not valid citations. Assess whether "
                "each passage actually supports its claim; this tool does not infer entailment.\n"
                + json.dumps(results, ensure_ascii=False, default=str)[
                    :MAX_QUERY_RAG_CONTEXT_CHARS
                ],
                [],
                current_depth,
            )

        if tool_name in {"search_documents", "search_bm25_keyword", "search_semantic_vector"}:
            query = arguments.get("query")
            if not isinstance(query, str) or not query.strip() or len(query) > 1000:
                return "Invalid search query.", [], current_depth
            if planner_state is not None and planner_state.is_planned:
                task_id = arguments.get("task_id")
                if not planner_state.has_task(task_id):
                    return (
                        "Search rejected: include a valid task_id from the current evidence plan.",
                        [],
                        current_depth,
                    )
            if tool_name == "search_bm25_keyword":
                mode = "keyword"
            elif tool_name == "search_semantic_vector":
                mode = "semantic"
            else:
                mode = arguments.get("mode", default_search_mode)
                if not isinstance(mode, str) or mode not in {"semantic", "keyword", "hybrid"}:
                    mode = default_search_mode
            requested_depth = arguments.get("depth", current_depth)
            depth = (
                self._bounded_retrieval_depth(requested_depth, maximum_depth)
                if isinstance(requested_depth, str)
                and requested_depth in {"quick", "standard", "deep", "ultra"}
                else current_depth
            )
            result = self._retrieve_with_trace(
                auth=auth,
                normalized_query=self.normalize_query(query),
                top_k=self._depth_top_k(top_k, depth),
                document_ids=document_ids,
                created_at_from=created_at_from,
                created_at_to=created_at_to,
                source_types=source_types,
                min_extraction_coverage=min_extraction_coverage,
                max_extraction_coverage=max_extraction_coverage,
                search_mode=mode,
            )
            chunks = cast(list[RetrievedChunk], result["retrieved_chunks"])
            retrieval_trace = result.get("trace")
            if not isinstance(retrieval_trace, TraceCollector):
                retrieval_trace = None
            unindexed_note = (
                self._unindexed_title_notice(
                    auth=auth,
                    query=query,
                    document_ids=document_ids,
                )
                if not chunks
                else ""
            )
            body = self._format_query_tool_context(chunks)
            if unindexed_note:
                body = f"{body}\n\n{unindexed_note}" if body else unindexed_note
            return (
                "Retrieval pipeline: "
                f"{self._retrieval_pipeline_summary(mode, retrieval_trace)}\n"
                f"{mode} search returned {len(chunks)} authorized evidence chunks.\n\n{body}",
                chunks,
                depth,
            )

        if tool_name == "rerank_candidates":
            query = arguments.get("query")
            if not isinstance(query, str) or not query.strip():
                return "Invalid rerank query.", [], current_depth
            raw_ids = arguments.get("chunk_ids")
            if isinstance(raw_ids, list) and raw_ids:
                permitted = {str(chunk.chunk_id): chunk for chunk in current_chunks}
                candidates = [
                    permitted[item]
                    for item in raw_ids[:20]
                    if isinstance(item, str) and item in permitted
                ]
            else:
                candidates = list(current_chunks[:20])
            if not candidates:
                return "No candidate chunks available to rerank.", [], current_depth
            raw_top_n = arguments.get("top_n", 6)
            top_n = max(1, min(12, int(raw_top_n))) if isinstance(raw_top_n, int) else 6
            rows = [
                RetrievedChunkRow(
                    chunk_id=c.chunk_id,
                    document_id=c.document_id,
                    filename=c.filename,
                    content=c.content,
                    chunk_index=idx,
                    similarity_score=c.similarity_score,
                    source_type=c.source_type,
                    section_header=c.section_header,
                    page_number=c.page_number,
                )
                for idx, c in enumerate(candidates)
            ]
            rerank_result = self.retrieval.reranker.rerank_chunks(
                tenant_id=auth.tenant_id,
                workspace_id=None,
                actor_user_id=auth.user_id,
                query=self.normalize_query(query),
                chunks=rows,
                top_n=top_n,
            )
            ranked = [
                RetrievedChunk(
                    document_id=row.document_id,
                    chunk_id=row.chunk_id,
                    filename=row.filename,
                    content=row.content,
                    similarity_score=row.similarity_score,
                    source_type=row.source_type,
                    section_header=row.section_header,
                    page_number=row.page_number,
                )
                for row in rerank_result.chunks
            ]
            if rerank_result.metadata.applied:
                reranker_name = (
                    f"{rerank_result.metadata.provider}/{rerank_result.metadata.model}"
                    if rerank_result.metadata.provider and rerank_result.metadata.model
                    else rerank_result.metadata.model or rerank_result.metadata.provider
                )
                status_note = (
                    f"Reranked {len(candidates)} candidates with "
                    f"{reranker_name or 'the configured reranker'}; returned {len(ranked)}."
                )
            else:
                reason = (
                    rerank_result.metadata.failure_reason or "the configured reranker did not run"
                )
                status_note = (
                    f"Reranking was not applied ({reason}); kept first-stage order for "
                    f"{len(ranked)} candidate(s)."
                )
            return (
                status_note + "\n\n" + self._format_query_tool_context(ranked),
                ranked,
                current_depth,
            )

        if tool_name == "read_retrieved_chunks":
            raw_ids = arguments.get("chunk_ids")
            if not isinstance(raw_ids, list):
                return "Invalid chunk ID list.", [], current_depth
            raw_window = arguments.get("neighbor_window", 0)
            neighbor_window = max(0, min(2, int(raw_window))) if isinstance(raw_window, int) else 0
            permitted = {str(chunk.chunk_id): chunk for chunk in current_chunks}
            selected = [
                permitted[item]
                for item in raw_ids[:8]
                if isinstance(item, str) and item in permitted
            ]
            if not selected:
                return (
                    "No requested chunk IDs are in this request's retrieved evidence.",
                    [],
                    current_depth,
                )
            neighbor_chunks: list[RetrievedChunk] = []
            if neighbor_window > 0:
                chunks_repo = ChunksRepository(self.db)
                for base_chunk in selected:
                    doc_chunks = chunks_repo.get_all_by_document_id(
                        tenant_id=auth.tenant_id,
                        document_id=base_chunk.document_id,
                    )
                    pos = next(
                        (i for i, row in enumerate(doc_chunks) if row.id == base_chunk.chunk_id),
                        None,
                    )
                    if pos is None:
                        continue
                    lo = max(0, pos - neighbor_window)
                    hi = min(len(doc_chunks), pos + neighbor_window + 1)
                    for row in doc_chunks[lo:hi]:
                        if row.id != base_chunk.chunk_id:
                            metadata = row.chunk_metadata or {}
                            neighbor_chunks.append(
                                RetrievedChunk(
                                    document_id=base_chunk.document_id,
                                    chunk_id=row.id,
                                    filename=base_chunk.filename,
                                    content=row.content,
                                    similarity_score=base_chunk.similarity_score * 0.95,
                                    source_type=base_chunk.source_type,
                                    section_header=metadata.get("header_1")
                                    or metadata.get("header_2"),
                                    page_number=metadata.get(
                                        "page_number", (row.chunk_index // 4) + 1
                                    ),
                                )
                            )
            combined = [*selected, *neighbor_chunks]
            content = "\n\n".join(
                f"[chunk_id={chunk.chunk_id} doc_id={chunk.document_id} page={chunk.page_number}] "
                f"{chunk.filename}: {chunk.content[:3000]}"
                for chunk in combined
            )
            return content[:MAX_QUERY_RAG_CONTEXT_CHARS], neighbor_chunks, current_depth

        if tool_name == "read_document_pages":
            doc, err = self._resolve_authorized_document(
                auth=auth,
                raw_document_id=arguments.get("document_id"),
                document_ids=document_ids,
            )
            if err or doc is None:
                return err or "Document unavailable.", [], current_depth
            page_start = arguments.get("page_start")
            if not isinstance(page_start, int) or page_start < 1:
                return "Invalid page_start.", [], current_depth
            raw_page_end = arguments.get("page_end", page_start)
            page_end = (
                raw_page_end
                if isinstance(raw_page_end, int) and raw_page_end >= page_start
                else page_start
            )
            page_end = min(page_end, page_start + 5)
            page_rows = ChunksRepository(self.db).get_all_by_document_id(
                tenant_id=auth.tenant_id,
                document_id=doc.id,
            )
            matched_rows = [
                row
                for row in page_rows
                if isinstance((row.chunk_metadata or {}).get("page_number"), int)
                and page_start <= int((row.chunk_metadata or {})["page_number"]) <= page_end
            ]
            if not matched_rows:
                return (
                    f"No chunks with page_number in [{page_start}, {page_end}] for {doc.filename}.",
                    [],
                    current_depth,
                )
            page_chunks = [
                RetrievedChunk(
                    document_id=doc.id,
                    chunk_id=row.id,
                    filename=doc.filename,
                    content=row.content,
                    similarity_score=0.9,
                    source_type="text",
                    section_header=(row.chunk_metadata or {}).get("section_header"),
                    page_number=(row.chunk_metadata or {}).get("page_number"),
                )
                for row in matched_rows[:12]
            ]
            formatted = "\n\n".join(
                f"[chunk_id={c.chunk_id} doc_id={c.document_id} page={c.page_number}] "
                f"{c.filename}: {c.content[:2500]}"
                for c in page_chunks
            )
            return formatted[:MAX_QUERY_RAG_CONTEXT_CHARS], page_chunks, current_depth

        if tool_name in {"inspect_dataset_schema", "analyze_dataset"}:
            doc, err = self._resolve_authorized_document(
                auth=auth,
                raw_document_id=arguments.get("document_id"),
                document_ids=document_ids,
            )
            if err or doc is None:
                return err or "Dataset document unavailable.", [], current_depth
            if not is_tabular_document(doc):
                return f"{doc.filename} is not a CSV/TSV tabular dataset.", [], current_depth
            index_service = QueryDatasetIndexService(db=self.db, settings=self.settings)
            profile, derivative = index_service.derivative_profile(
                tenant_id=auth.tenant_id,
                document_id=doc.id,
            )
            if tool_name == "inspect_dataset_schema":
                summary = {
                    "document_id": str(doc.id),
                    "filename": profile.get("filename", doc.filename),
                    "row_count": profile.get("row_count", 0),
                    "columns": profile.get("columns", []),
                }
                return (
                    (
                        f"Dataset {doc.filename}: {summary['row_count']} rows, "
                        f"{len(summary['columns'])} columns.\n"
                        + json.dumps(summary, ensure_ascii=False, default=str)
                    )[:MAX_QUERY_RAG_CONTEXT_CHARS],
                    [],
                    current_depth,
                )

            operation = arguments.get("operation", "filter_rows")
            action = "rows" if operation in {"filter_rows", "rank_rows"} else "aggregate"
            plan: dict[str, Any] = {
                "action": action,
                "filters": arguments.get("filters") or [],
                "limit": (
                    min(50, max(1, int(arguments.get("limit", 20))))
                    if isinstance(arguments.get("limit"), int)
                    else 20
                ),
            }
            if isinstance(arguments.get("columns"), list):
                plan["columns"] = arguments["columns"]
            if isinstance(arguments.get("group_by"), str) and arguments["group_by"].strip():
                plan["group_by"] = [arguments["group_by"].strip()]
            if action == "aggregate":
                metric = arguments.get("metric", "count")
                agg_entry: dict[str, Any] = {"op": metric, "as": "value"}
                if (
                    isinstance(arguments.get("metric_column"), str)
                    and arguments["metric_column"].strip()
                ):
                    agg_entry["column"] = arguments["metric_column"].strip()
                plan["aggregates"] = [agg_entry]
            if operation == "rank_rows" and isinstance(arguments.get("metric_column"), str):
                plan["order_by"] = [
                    {
                        "column": arguments["metric_column"].strip(),
                        "direction": arguments.get("order", "desc"),
                    }
                ]
            exact_result = execute_dataset_plan(
                derivative_payload=derivative,
                profile=profile,
                plan=plan,
            )
            matched = int(exact_result["matched_row_count"])
            source_rows = [int(v) for v in exact_result["source_row_numbers"][:20]]
            detail = (
                f"Analyzed {doc.filename}: matched {matched} row(s).\n"
                f"Rows: {json.dumps(exact_result['rows'], ensure_ascii=False, default=str)[:8000]}\n"
                f"Source rows: {source_rows}"
            )
            stable_key = json.dumps({"plan": plan, "matched": matched}, sort_keys=True, default=str)
            dataset_chunk = RetrievedChunk(
                document_id=doc.id,
                chunk_id=uuid.uuid5(doc.id, stable_key),
                filename=doc.filename,
                content=detail,
                similarity_score=0.98,
                source_type="dataset",
                source_row_numbers=source_rows,
                matched_row_count=matched,
            )
            return detail[:MAX_QUERY_RAG_CONTEXT_CHARS], [dataset_chunk], current_depth

        return "Unknown Query RAG tool.", [], current_depth

    def _query_search_cache_key(
        self,
        *,
        tool_name: Any,
        arguments: dict[str, Any],
        default_search_mode: str,
        current_depth: str,
        maximum_depth: str,
    ) -> tuple[str, str, str] | None:
        """Return a turn-local key for an identical, read-only search request."""

        if not isinstance(tool_name, str) or tool_name not in {
            "search_documents",
            "search_bm25_keyword",
            "search_semantic_vector",
        }:
            return None
        query = arguments.get("query")
        if not isinstance(query, str) or not query.strip():
            return None
        if tool_name == "search_bm25_keyword":
            mode = "keyword"
        elif tool_name == "search_semantic_vector":
            mode = "semantic"
        else:
            mode = arguments.get("mode", default_search_mode)
            if not isinstance(mode, str) or mode not in {"semantic", "keyword", "hybrid"}:
                mode = default_search_mode
        requested_depth = arguments.get("depth", current_depth)
        depth = (
            self._bounded_retrieval_depth(requested_depth, maximum_depth)
            if isinstance(requested_depth, str)
            and requested_depth in {"quick", "standard", "deep", "ultra"}
            else current_depth
        )
        return (self.normalize_query(query).casefold(), str(mode), depth)

    @staticmethod
    def _matching_search_cache_key(
        key: tuple[str, str, str] | None,
        cache: dict[tuple[str, str, str], tuple[str, list[RetrievedChunk], str]],
    ) -> tuple[str, str, str] | None:
        """Find an identical or conservative lexical near-duplicate request."""
        if key is None:
            return None
        if key in cache:
            return key
        for cached_key in cache:
            if cached_key[1:] == key[1:] and near_duplicate_search(cached_key[0], key[0]):
                return cached_key
        return None

    def _parallel_query_search_specs(
        self,
        calls: list[dict[str, Any]],
        *,
        current_depth: str,
        maximum_depth: str,
        default_search_mode: str,
    ) -> list[tuple[str, str, dict[str, Any]]]:
        """Select only independent, same-depth read-only searches for concurrency.

        Results still enter the planner transcript in its original call order.
        Mixed batches, duplicate searches, and calls that can mutate depth or
        depend on previously retrieved evidence remain sequential.
        """

        if len(calls) < 2:
            return []

        specs: list[tuple[str, str, dict[str, Any]]] = []
        search_keys: set[tuple[str, str, str]] = set()
        normalized_queries: set[str] = set()
        effective_depths: set[str] = set()
        for call in calls:
            function = call.get("function") if isinstance(call, dict) else None
            if not isinstance(function, dict):
                return []
            name = function.get("name")
            if not isinstance(name, str) or name not in {
                "search_documents",
                "search_bm25_keyword",
                "search_semantic_vector",
            }:
                return []
            raw_arguments = function.get("arguments", "{}")
            try:
                arguments = (
                    json.loads(raw_arguments) if isinstance(raw_arguments, str) else raw_arguments
                )
            except (TypeError, json.JSONDecodeError):
                return []
            if not isinstance(arguments, dict):
                return []
            key = self._query_search_cache_key(
                tool_name=name,
                arguments=arguments,
                default_search_mode=default_search_mode,
                current_depth=current_depth,
                maximum_depth=maximum_depth,
            )
            if (
                key is None
                or key in search_keys
                or key[0] in normalized_queries
                or any(
                    existing[1:] == key[1:] and near_duplicate_search(existing[0], key[0])
                    for existing in search_keys
                )
            ):
                return []
            search_keys.add(key)
            normalized_queries.add(key[0])
            effective_depths.add(key[2])
            call_id = str(call.get("id") or "")
            if not call_id:
                return []
            specs.append((call_id, str(name), arguments))

        return specs if len(effective_depths) == 1 else []

    @staticmethod
    def _start_parallel_query_search_tasks(
        specs: list[tuple[str, str, dict[str, Any]]],
        *,
        task_factory: Callable[[str, dict[str, Any]], Any],
    ) -> dict[str, asyncio.Task[Any]]:
        """Start a validated planner batch while retaining its stable call IDs."""

        return {
            call_id: asyncio.create_task(task_factory(name, arguments))
            for call_id, name, arguments in specs
        }

    @staticmethod
    def _ensure_unique_query_tool_call_ids(
        calls: list[Any], *, namespace: str, seen_ids: set[str]
    ) -> list[dict[str, Any]]:
        """Repair missing or repeated provider call IDs before building tool transcripts."""

        normalized: list[dict[str, Any]] = []
        for index, raw_call in enumerate(calls):
            if not isinstance(raw_call, dict):
                continue
            call = dict(raw_call)
            call_id = call.get("id")
            call_id = call_id.strip() if isinstance(call_id, str) else ""
            if not call_id or call_id in seen_ids:
                call_id = f"query_{namespace}_{index}_{uuid.uuid4().hex}"
            seen_ids.add(call_id)
            call["id"] = call_id
            normalized.append(call)
        return normalized

    @staticmethod
    def _format_query_tool_context(chunks: list[RetrievedChunk]) -> str:
        content = "\n\n".join(
            f"[{chunk.chunk_id}] {chunk.filename}: {chunk.content[:900]}" for chunk in chunks[:12]
        )
        return content[:MAX_QUERY_RAG_CONTEXT_CHARS] or "No chunks were retrieved."

    def _depth_top_k(self, top_k: int, retrieval_depth: str) -> int:
        multipliers = {
            "quick": 0.6,
            "adaptive": 1.0,
            "standard": 1.0,
            "deep": 2.0,
            "ultra": 3.0,
        }
        multiplier = multipliers.get(retrieval_depth, 1.0)
        return max(
            self.settings.query_top_k_min,
            min(self.settings.query_top_k_max, round(top_k * multiplier)),
        )

    @staticmethod
    def _bounded_retrieval_depth(requested: str, maximum: str) -> str:
        order = {"quick": 0, "standard": 1, "deep": 2, "ultra": 3}
        requested = requested if requested in order else "standard"
        maximum = maximum if maximum in order else "standard"
        return requested if order[requested] <= order[maximum] else maximum
