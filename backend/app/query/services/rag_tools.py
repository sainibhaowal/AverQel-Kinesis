"""Provider-native tool contract for Query's bounded, scope-safe RAG agents.

Each tool schema follows OpenAI function calling format with strict JSON Schema validation.
All tools are read-only, tenant-scoped, and authorization-checked at execution time.
"""

QUERY_RAG_TOOLS: list[dict[str, object]] = [
    {
        "type": "function",
        "function": {
            "name": "delegate_research",
            "description": (
                "Spawn parallel read-only subagents for GENUINELY INDEPENDENT research questions. "
                "Each subagent receives the same authorized document scope, its own bounded tool loop "
                "(search/read/verify only — no further delegation), and returns source-linked evidence. "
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
                        "maxItems": 4,
                        "description": "1-4 independent research tasks. Each spawns one subagent.",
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
                "MANDATORY verification step before finalizing any factual claim. "
                "Given a claim and the chunk_ids you believe support it, returns the EXACT authorized "
                "passages for each valid chunk_id and reports missing/out-of-scope IDs. "
                "It does NOT judge entailment — you must read the returned passages and decide if they "
                "support the claim. If unsupported: search again or weaken the claim. "
                "Call this for EVERY key fact in your final answer."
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
                "configured reranking over the authorized document scope. Default mode=hybrid, depth=standard "
                "covers 95% of questions. Start here for ANY document content question. "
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
                        "default": "standard",
                        "description": "Retrieval budget. quick=fast/low recall. standard=balanced. deep=high recall. ultra=exhaustive.",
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
                "Request a LOWER retrieval profile for subsequent searches. The user's requested depth "
                "(quick/standard/deep/ultra) is a HARD CEILING — you may lower it to save budget, "
                "never raise it. Use when early searches are sufficient and you want to conserve budget."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "depth": {
                        "type": "string",
                        "enum": ["quick", "standard", "deep", "ultra"],
                        "description": "New depth ceiling for remaining searches in this turn.",
                    },
                },
                "required": ["depth"],
                "additionalProperties": False,
            },
        },
    },
]

MAX_QUERY_RAG_CONTEXT_CHARS = 18_000
