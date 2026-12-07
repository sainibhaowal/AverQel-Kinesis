# 04. Query tools and agent routing

## Use case

Use this chapter when adding a model-callable Query action, changing the tool-selection guide,
changing the research-subagent allowlist, or diagnosing why the timeline shows repeated searches.

## Why it matters

The model proposes a tool name and JSON arguments. Query owns the tool schemas, capability filtering,
authorization, execution, result bounds, budgets, and event recording. A tool description alone does
not implement a tool or authorize its arguments.

## How it works

### Tool-call path

1. `rag_tools.py` defines provider-native function schemas.
2. `_query_rag_tool_schemas` filters tools for the current round. Delegation depends on the
   investigation budget; verification is exposed after retrieved evidence exists; standalone
   reranking is hidden when reranking is disabled.
3. `query_rag_tool_selection_guidance` receives the names in that round's schemas and adds routing
   instructions only for tools actually exposed.
4. The provider returns a tool call. Query parses its arguments, applies call budgets, and invokes
   `_execute_query_rag_tool` or the isolated child path.
5. Query passes the authenticated scope and allowed filters to the executor, bounds the serialized
   result, records the tool request/result event, then returns the result to the planner.

The schemas are an LLM-facing contract, not the authorization boundary. Each dispatcher branch must
still validate IDs, scope, lengths, enum values, and provider availability.

### Safe same-round concurrency

Query can run a planner round concurrently only when the full selected batch contains distinct calls
to `search_documents`, `search_bm25_keyword`, or `search_semantic_vector`, all resolve to the same
effective depth, and the batch fits the active parallel-call budget. Search executors use separate
authenticated tenant-scoped sessions. Query awaits their results and writes tool results to the
planner transcript in original call order. Duplicate searches, mixed tool batches, invalid search
arguments, different depths, and evidence/depth-changing tools stay sequential. Concurrency never
widens the request's authorized document scope.

### Tool routing reference

The registry defines 15 Query tool schemas. The lead model does not receive all 15 on every
planner call: Query filters the schemas by turn phase, evidence availability, provider capability,
and the active investigation budget. A provider without native tool calling uses the bounded
retrieval fallback instead of this planner loop. Child researchers receive a smaller read-only
allowlist and cannot create/audit the lead plan, delegate, or change retrieval depth.

| Tool | Use it for | Important execution rule |
|---|---|---|
| `create_evidence_plan` | Break the user request into bounded facts or subquestions before research. | Lead planner only; one plan per turn, with up to eight tasks. |
| `audit_evidence_plan` | Assess every planned task and each material answer claim before a normal stop. | Lead planner only; validates coverage, source ownership, and exact quotes, not semantic entailment. |
| `list_scope_documents` | User asks what files are in the authorized scope. | It is not a search precursor. |
| `get_document_outline` | Headings, sections, or a table of contents. | Resolve the requested document inside scope. |
| `search_documents` | Normal document-content questions. | Defaults to the request's search mode and assigned depth; hybrid is the ordinary path. |
| `search_bm25_keyword` | Targeted exact IDs, codes, names, or phrases missed by the first search. | BM25-only search; result trace reports actual work. |
| `search_semantic_vector` | Targeted conceptual/paraphrased follow-up when hybrid misses a concept. | Vector-only mode; retrieval backend may record a fallback. |
| `rerank_candidates` | Re-rank already retrieved chunks for a focused sub-question or merged candidate set. | Only current-turn chunk IDs are eligible; hybrid already invokes the configured reranker when available. |
| `read_retrieved_chunks` | Full passage text or neighboring context. | Chunk IDs must be in current-turn evidence. |
| `read_document_pages` | A user-requested page/range. | Resolve the document in scope and cap the range. |
| `inspect_dataset_schema` | Understand CSV/TSV columns and row count. | Call before table calculations; document must be an authorized indexed dataset. |
| `analyze_dataset` | Deterministic filters, counts, aggregates, groups, or rankings. | Use exact schema column names and the bounded table operation contract. |
| `verify_claim_evidence` | Check that citation IDs refer to this turn's retrieved passages. | It audits references and hashes; it does not determine entailment. |
| `delegate_research` | Parallel, independent evidence questions. | Bounded children inherit the same authorized scope and cannot delegate again. |
| `set_retrieval_depth` | Lower the remaining search budget. | The user's selected profile is a hard ceiling. |
| `web_search` | Live public web search when local Documents Hub evidence is insufficient. | Exposed only when `web_search_enabled=true` (toggled via **Web On/Off** in Query composer). |

### Planner and researcher prompts

The lead prompt separates inventory, outline, content search, table analysis, page reads, and
evidence verification. Its per-round routing guide states that hybrid search is the normal document
path; targeted BM25/vector searches are follow-ups; table questions inspect schema first; and
unchanged/paraphrase duplicate searches should be avoided.

For streamed turns with native tool calling, Query records a one-turn evidence plan before any
substantive tool work. Search calls must identify a task from that plan. A normal planner stop
triggers a task and material-claim audit; Query checks that all planned tasks are represented and
that each supported claim points to a source returned during this turn with an exact quote. Invalid
or missing audits trigger another bounded planner round when budget remains. Added retrieval evidence
invalidates an earlier audit. If the model never creates a plan, Query records a one-task server
fallback and directs synthesis not to claim exhaustive decomposition. The audit checks structure,
scope, and quote presence; it cannot prove that a passage entails the model's claim.

Repeated read-only searches are cached by normalized query, search mode, and depth. A conservative
lexical similarity check also reuses high-overlap searches within that same scope key. This avoids
some paraphrase repeats without suppressing genuinely different mode/depth requests. It is not a
semantic equivalence detector; the task plan and per-round routing guide remain responsible for
avoiding broader redundant searches.

Subagents receive `QUERY_RESEARCH_TOOL_NAMES`: inventory, outline, search, rerank, page/chunk reads,
dataset schema/analysis, and conditional claim verification. They do not receive delegation or
retrieval-depth controls. Their prompt and schema list should remain in sync when this allowlist
changes.

### Subagent evidence merge

`delegate_research` creates up to the tool/schema and budget limits. Each child has its own bounded
planner loop and authorized database session. Returned evidence is merged into the lead's current
turn with chunk-ID deduplication. The lead model is responsible for combining independent findings
and writing the final answer. The per-profile total child cap is enforced by the shared turn budget
and is listed in [the request lifecycle chapter](02-request-lifecycle.md). Each child uses the
selected chat-model provider, shares the parent tool-call budget, and cannot delegate further.

## What to watch for

- Do not describe a hybrid search as several model tool calls. One `search_documents` call can
  perform embedding, vector search, BM25, RRF, and reranking internally.
- A repeated search tool event is another planner choice. Identical and high lexical-overlap
  read-only searches can be reused within the same mode/depth, but the detector does not recognize
  every semantic paraphrase.
- Keep subagent tool names and instructions aligned. A tool named in a prompt but absent from the
  current schema cannot be called.
- Preserve event redaction and bounded input/output serialization. Never add provider credentials
  to tool arguments, status text, or persisted event payloads.
- Add unit coverage for schema filtering, dispatcher validation, scope denial, and the expected
  result summary when tool behavior changes.
