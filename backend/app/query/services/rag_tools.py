"""Provider-native tool contract for Query's bounded, scope-safe RAG agents.

Each tool schema follows OpenAI function calling format with strict JSON Schema validation.
All tools are read-only, tenant-scoped, and authorization-checked at execution time.
"""

QUERY_RAG_TOOLS: list[dict[str, object]] = [
    {
        "type": "function",
        "function": {
            "name": "create_evidence_plan",
            "description": (
                "Create the structured checklist for this user request before searching. Use one task "
                "for a simple question and one task for each separately requested fact, comparison side, "
                "or conclusion for a compound question. Keep tasks independently answerable and bounded. "
                "Do not add tasks the user did not ask for."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "properties": {
                                "task_id": {
                                    "type": "string",
                                    "pattern": "^[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}$",
                                },
                                "question": {"type": "string", "minLength": 1, "maxLength": 500},
                                "evidence_target": {"type": "string", "maxLength": 300},
                            },
                            "required": ["task_id", "question", "evidence_target"],
                            "additionalProperties": False,
                        },
                    }
                },
                "required": ["items"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "audit_evidence_plan",
            "description": (
                "Required completion check after research and before the final answer. Assess every "
                "task in the recorded plan exactly once as supported, partial, or not_found. For each "
                "supported or partial task, enumerate every material factual claim and assess it as "
                "supported, partial, or unsupported. Include current-turn chunk IDs and short verbatim "
                "quotes for chunk evidence; for inventory/table tools, include the current-turn "
                "tool_call_id and an exact quote from that tool result. For not_found tasks or unsupported claims, state "
                "what is missing. This tool validates task coverage, chunk ownership, and exact quote "
                "presence; you still judge whether each passage entails each claim. If a task is partial "
                "or missing, do targeted research when useful, then audit again before answering."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "properties": {
                                "task_id": {"type": "string", "minLength": 1, "maxLength": 32},
                                "status": {
                                    "type": "string",
                                    "enum": ["supported", "partial", "not_found"],
                                },
                                "reason": {"type": "string", "maxLength": 500},
                                "claims": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "claim": {
                                                "type": "string",
                                                "minLength": 1,
                                                "maxLength": 500,
                                            },
                                            "status": {
                                                "type": "string",
                                                "enum": ["supported", "partial", "unsupported"],
                                            },
                                            "reason": {"type": "string", "maxLength": 300},
                                            "evidence": {
                                                "type": "array",
                                                "items": {
                                                    "type": "object",
                                                    "properties": {
                                                        "chunk_id": {
                                                            "type": "string",
                                                            "maxLength": 120,
                                                        },
                                                        "tool_call_id": {
                                                            "type": "string",
                                                            "maxLength": 120,
                                                            "description": "Use instead of chunk_id for authorized inventory/table tool output.",
                                                        },
                                                        "quote": {
                                                            "type": "string",
                                                            "minLength": 1,
                                                            "maxLength": 500,
                                                        },
                                                    },
                                                    "required": ["quote"],
                                                    "additionalProperties": False,
                                                },
                                            },
                                        },
                                        "required": ["claim", "status", "reason", "evidence"],
                                        "additionalProperties": False,
                                    },
                                },
                            },
                            "required": ["task_id", "status", "reason", "claims"],
                            "additionalProperties": False,
                        },
                    }
                },
                "required": ["items"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delegate_research",
            "description": (
                "Spawn parallel read-only subagents for GENUINELY INDEPENDENT research questions. "
                "Each subagent receives the same authorized document scope and its own read-only tool loop "
                "(inventory, outline, search, read, tabular analysis, and verification only — no further "
                "delegation), and returns source-linked evidence. "
                "Use ONLY when sub-questions can be answered in parallel without shared context. "
                'Example: "Compare marketing spend in Q3 vs Q4" → two delegates (Q3, Q4). '
                "Do NOT use for follow-ups, clarifications, or sequential steps."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "tasks": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "question": {
                                    "type": "string",
                                    "minLength": 1,
                                    "maxLength": 1000,
                                    "description": "A self-contained research question the subagent can answer independently.",
                                },
                                "focus": {
                                    "type": "string",
                                    "maxLength": 300,
                                    "description": "Optional focus hint (e.g., 'Q4 only', 'US region', 'marketing line items').",
                                },
                            },
                            "required": ["question"],
                            "additionalProperties": False,
                        },
                        "minItems": 1,
                        "description": "Independent research tasks. Each spawns one subagent; delegate only work that benefits from parallel investigation.",
                    },
                },
                "required": ["tasks"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verify_claim_evidence",
            "description": (
                "Optional targeted reference lookup for a specific factual claim. "
                "Given a claim and the chunk_ids you believe support it, returns the EXACT authorized "
                "passages for each valid chunk_id and reports missing/out-of-scope IDs. "
                "It does NOT judge entailment — you must read the returned passages and decide if they "
                "support the claim. For the required final task/claim audit, use `audit_evidence_plan`. "
                "If a targeted reference is unsupported: search again or weaken the claim."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "claims": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "claim": {
                                    "type": "string",
                                    "minLength": 1,
                                    "maxLength": 500,
                                    "description": "The exact factual claim you intend to make (one sentence).",
                                },
                                "chunk_ids": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "minItems": 1,
                                    "maxItems": 4,
                                    "description": "Chunk IDs from this turn's retrieval that you believe support the claim.",
                                },
                            },
                            "required": ["claim", "chunk_ids"],
                            "additionalProperties": False,
                        },
                        "minItems": 1,
                        "maxItems": 8,
                        "description": "Verify 1-8 claims per call. Each claim needs 1-4 supporting chunk_ids.",
                    },
                },
                "required": ["claims"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_scope_documents",
            "description": (
                "List ALL authorized documents in the current Query scope. Returns: document_id, filename, "
                "mime_type, status (indexed/processing/failed), chunk_count, tabular_dataset_available. "
                'Use ONLY when the user asks "what documents do I have?" or needs a scope inventory. '
                "Do NOT use as a search precursor."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 50},
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_document_outline",
            "description": (
                "Return the title, section headings (h1-h3), and page span for an authorized document_id. "
                'Use for outline/TOC/"what sections" questions. Do NOT guess from keyword search. '
                "Requires exact document_id (from list_scope_documents or user reference)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {"type": "string", "minLength": 1, "maxLength": 120},
                },
                "required": ["document_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_documents",
            "description": (
                "PRIMARY SEARCH TOOL. Runs hybrid retrieval (BM25 + semantic vector + RRF fusion) with "
                "the configured reranker when available over the authorized document scope. Default "
                "mode=hybrid; omitted depth uses the Query-assigned retrieval profile. Start here for "
                "document content questions. "
                "Returns: ranked chunks with filename, page, section, score, text preview. "
                "Do NOT chain granular tools (bm25/semantic/rerank/read) unless this demonstrably fails."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 1000,
                        "description": "Natural language question or keywords.",
                    },
                    "mode": {
                        "type": "string",
                        "enum": ["semantic", "keyword", "hybrid"],
                        "default": "hybrid",
                        "description": "hybrid=BM25+vector+RRF+rerank (default). keyword=BM25 only. semantic=vector only.",
                    },
                    "depth": {
                        "type": "string",
                        "enum": ["quick", "standard", "deep", "ultra"],
                        "description": "Optional retrieval breadth. If omitted, uses the current Query depth; supported range is quick through ultra.",
                    },
                    "task_id": {
                        "type": "string",
                        "maxLength": 32,
                        "description": "The matching task_id from create_evidence_plan.",
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_bm25_keyword",
            "description": (
                "Deterministic BM25 lexical search for EXACT term matching (IDs, codes, section titles, "
                "proper nouns). Use when hybrid search misses exact strings. Does not rerank. "
                "Returns: chunks ranked by BM25 score with text preview."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 1000,
                        "description": 'Exact terms to match (e.g., "INV-2026", "Section 4.2").',
                    },
                    "depth": {
                        "type": "string",
                        "enum": ["quick", "standard", "deep", "ultra"],
                        "default": "standard",
                    },
                    "task_id": {
                        "type": "string",
                        "maxLength": 32,
                        "description": "The matching task_id from create_evidence_plan.",
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_semantic_vector",
            "description": (
                "Dense vector similarity search for CONCEPTUAL/PARAPHRASED matches. Use when the question "
                "uses different vocabulary than the documents. Does not rerank. "
                "Returns: chunks ranked by cosine similarity with text preview."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 1000,
                        "description": 'Conceptual query (e.g., "revenue trends" vs "sales growth").',
                    },
                    "depth": {
                        "type": "string",
                        "enum": ["quick", "standard", "deep", "ultra"],
                        "default": "standard",
                    },
                    "task_id": {
                        "type": "string",
                        "maxLength": 32,
                        "description": "The matching task_id from create_evidence_plan.",
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "rerank_candidates",
            "description": (
                "Re-score a specific set of chunk_ids against a focused sub-query using the configured "
                "cross-encoder reranker. Use when you have candidate chunks from multiple searches and need "
                "precision ranking. Returns: exact ranked scores for the provided chunk_ids."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 1000,
                        "description": "Focused sub-query for re-scoring.",
                    },
                    "chunk_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                        "maxItems": 20,
                        "description": "Candidate chunk IDs from this turn's retrieval.",
                    },
                    "top_n": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 12,
                        "default": 10,
                        "description": "How many top results to return.",
                    },
                },
                "required": ["query", "chunk_ids"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_retrieved_chunks",
            "description": (
                "Read FULL TEXT of specific chunks by chunk_id (including headers, page numbers). "
                "Optionally includes neighbor chunks (±window) from the same document for context. "
                "Use when search previews are insufficient and you need the complete passage."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "chunk_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                        "maxItems": 8,
                        "description": "Exact chunk_ids from this turn's search results.",
                    },
                    "neighbor_window": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 2,
                        "default": 0,
                        "description": "Include N chunks before/after each target in the same document.",
                    },
                },
                "required": ["chunk_ids"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_document_pages",
            "description": (
                "Read extracted text for a specific PAGE RANGE of an authorized document. "
                'Use when the user asks for a specific page (e.g., "page 12 of budget.pdf"). '
                "Requires document_id (from outline or search results) and page_start. page_end optional."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 120,
                        "description": "Authorized document_id.",
                    },
                    "page_start": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 10000,
                        "description": "First page to read (1-indexed).",
                    },
                    "page_end": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 10000,
                        "description": "Last page to read (inclusive). Defaults to page_start.",
                    },
                },
                "required": ["document_id", "page_start"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_dataset_schema",
            "description": (
                "Inspect column names, data types, row count, and 3 sample rows for an authorized "
                "CSV/TSV dataset. ALWAYS call this FIRST for tabular questions before analyze_dataset. "
                "Returns: columns[], row_count, sample_rows[]."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 120,
                        "description": "Authorized tabular document_id.",
                    },
                },
                "required": ["document_id"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_dataset",
            "description": (
                "Run a DETERMINISTIC tabular query against an authorized CSV/TSV dataset. "
                "Operations:\n"
                "- filter_rows: return rows matching filters (with columns, limit)\n"
                "- count_rows: return row count matching filters\n"
                "- aggregate: compute metric (sum/avg/min/max/count) on metric_column, optionally grouped by group_by\n"
                "- group_by: group rows by column, return aggregates per group\n"
                "- rank_rows: sort by column, return top/bottom N\n"
                "All operations respect filters, columns, and limit. Returns exact computed results."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 120,
                        "description": "Authorized tabular document_id.",
                    },
                    "operation": {
                        "type": "string",
                        "enum": ["filter_rows", "count_rows", "aggregate", "group_by", "rank_rows"],
                        "description": "Tabular operation to perform.",
                    },
                    "columns": {
                        "type": "array",
                        "items": {"type": "string"},
                        "maxItems": 12,
                        "description": "Columns to return (filter_rows/rank_rows) or include in output.",
                    },
                    "filters": {
                        "type": "array",
                        "items": {"type": "object"},
                        "maxItems": 8,
                        "description": 'Filter conditions: [{"column": "Region", "operator": "eq", "value": "US"}].',
                    },
                    "metric": {
                        "type": "string",
                        "enum": ["count", "sum", "avg", "min", "max"],
                        "description": "Aggregate metric (aggregate operation).",
                    },
                    "metric_column": {
                        "type": "string",
                        "description": "Column to aggregate (aggregate operation).",
                    },
                    "group_by": {
                        "type": "string",
                        "description": "Column to group by (aggregate/group_by operations).",
                    },
                    "order": {
                        "type": "string",
                        "enum": ["asc", "desc"],
                        "default": "desc",
                        "description": "Sort order (rank_rows/aggregate).",
                    },
                    "limit": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 50,
                        "default": 20,
                        "description": "Max rows to return.",
                    },
                },
                "required": ["document_id", "operation"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_retrieval_depth",
            "description": (
                "Choose the retrieval breadth for subsequent searches (quick/standard/deep/ultra). "
                "The user-selected effort profile guides how thoroughly to investigate; it does not "
                "limit tool calls or prohibit deeper retrieval. Raise or lower depth when evidence needs change."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "depth": {
                        "type": "string",
                        "enum": ["quick", "standard", "deep", "ultra"],
                        "description": "New retrieval breadth for remaining searches in this turn.",
                    },
                },
                "required": ["depth"],
                "additionalProperties": False,
            },
        },
    },
]

QUERY_RESEARCH_TOOL_NAMES = frozenset(
    {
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
        "verify_claim_evidence",
    }
)


QUERY_WEB_SEARCH_TOOL: dict[str, object] = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": (
            "Search the live public web when the user enabled Web Search in Query "
            "and local Documents Hub files do not answer the question."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Concise web search query.",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 10,
                    "description": "Maximum number of web results to return (default 5).",
                },
                "task_id": {
                    "type": "string",
                    "description": "Evidence plan task_id when a plan is active.",
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
}


def query_rag_tool_selection_guidance(available_tool_names: set[str]) -> str:
    """Describe when to use only the tools actually exposed for this model call."""

    lines = [
        "## Tool selection (follow the schemas in this request)",
        "Call only tools present in the current tool list. The tool schemas are authoritative.",
        "For greetings or non-document small talk, answer directly without calling tools.",
    ]
    if "create_evidence_plan" in available_tool_names:
        lines.append(
            "Before substantive research, call `create_evidence_plan` with one task per requested "
            "fact or independently answerable part. For simple questions use one task. Do not start "
            "searching until the plan is first in the tool-call order; you may include its independent "
            "search calls after it in the same response, using each task_id."
        )
    if "audit_evidence_plan" in available_tool_names:
        lines.append(
            "Before finalizing, call `audit_evidence_plan` for every task after reviewing the returned "
            "evidence. Enumerate material factual claims, include short exact quotes and current-turn "
            "chunk IDs (or authorized tool_call_id for non-chunk tool data) for each supported/partial claim. The server checks quote "
            "presence and reference ownership; your entailment judgment is still required. If a task "
            "is partial or missing, search for it when useful or report that gap explicitly."
        )
    if "search_documents" in available_tool_names:
        lines.append(
            "For document facts, start with `search_documents` using hybrid mode and the "
            "assigned depth; include the matching plan `task_id`. Hybrid requests BM25 + vector retrieval, rank fusion, and the "
            "configured reranker; the result states which stages actually ran and any fallback."
        )
    if "list_scope_documents" in available_tool_names:
        lines.append("Use `list_scope_documents` only for inventory or file-list questions.")
    if "get_document_outline" in available_tool_names:
        lines.append(
            "Use `get_document_outline` for section, heading, or table-of-contents questions."
        )
    if (
        "inspect_dataset_schema" in available_tool_names
        and "analyze_dataset" in available_tool_names
    ):
        lines.append(
            "For a CSV/TSV calculation or row question, identify the authorized dataset first, "
            "call `inspect_dataset_schema`, then use `analyze_dataset` with its exact column names. "
            "Do not estimate table results from text search."
        )
    if "read_document_pages" in available_tool_names:
        lines.append(
            "Use `read_document_pages` only when the user requests a specific page or page range."
        )
    if "read_retrieved_chunks" in available_tool_names:
        lines.append(
            "Use `read_retrieved_chunks` for full passage or neighboring context only when a search "
            "preview is insufficient; pass chunk IDs returned in this turn."
        )
    if "search_bm25_keyword" in available_tool_names:
        lines.append(
            "Use `search_bm25_keyword` as a focused follow-up for exact IDs, codes, names, or "
            "phrases that hybrid search missed; it is lexical-only."
        )
    if "search_semantic_vector" in available_tool_names:
        lines.append(
            "Use `search_semantic_vector` as a focused follow-up when the question is conceptual "
            "or paraphrased and hybrid search missed it; it is vector-only."
        )
    if "rerank_candidates" in available_tool_names:
        lines.append(
            "Use `rerank_candidates` only on candidate chunk IDs already retrieved in this turn "
            "when combining searches or ranking for a focused sub-question; do not rerank a normal "
            "hybrid result again because its configured reranker already ran when available."
        )
    if "verify_claim_evidence" in available_tool_names:
        lines.append(
            "Use `verify_claim_evidence` as a targeted lookup when you need to inspect a reference. "
            "The required final coverage and claim audit is `audit_evidence_plan`; neither tool "
            "independently proves entailment."
        )
    if "delegate_research" in available_tool_names:
        lines.append(
            "Use `delegate_research` only for genuinely independent sub-questions that can be "
            "researched in parallel; do not delegate sequential follow-ups."
        )
    if "set_retrieval_depth" in available_tool_names:
        lines.append(
            "`set_retrieval_depth` may raise or lower retrieval breadth when the evidence needs "
            "change; the supported range is quick through ultra."
        )
    if "web_search" in available_tool_names:
        lines.append(
            "Use `web_search` when live public web information is needed and local Documents Hub "
            "evidence is insufficient."
        )
    lines.extend(
        [
            "After each search, inspect the returned evidence and pipeline summary. Do not repeat "
            "the same search or send semantically overlapping paraphrases; make another focused "
            "search only to resolve a specific missing fact or distinct plan task.",
            "If no relevant evidence is found after a targeted follow-up, report the gap instead "
            "of guessing. Never claim a retrieval stage ran unless the result confirms it.",
        ]
    )
    return "\n".join(f"- {line}" for line in lines)


MAX_QUERY_RAG_CONTEXT_CHARS = 18_000
