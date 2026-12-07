# 03. Retrieval and answer grounding

## Use case

Use this chapter when changing search mode, embedding selection, vector compatibility, BM25,
fusion, reranking, evidence assembly, or citations.

## Why it matters

Documents Hub embeddings are usable only when they match the active query embedding. A configured
search mode is a request for retrieval stages; a trace/result records which stages actually ran.

## How it works

### Scope before ranking

Query starts with the authenticated tenant and user. The request may further restrict the scope to
explicit document IDs, a collection, or attached documents. Repositories resolve accessible
document IDs before chunks enter the ranking path. Created-at range, source type, and extraction
coverage filters are applied where supported. Deleted or quarantined source documents are excluded
by the retrieval queries.

### Retrieval backend selection

`QueryService.__init__` selects `SQLiteQueryRetrievalService` only when both
`settings.local_vector_enabled` and a SQLite `database_url` are true. Otherwise it selects
`RetrievalService`.

The local SQLite service reads canonical `Document`, `DocumentChunk`, and `ChunkEmbedding` rows.
Keyword retrieval uses an additive FTS5 index over canonical chunk content, maintained by SQLite
triggers and rebuilt when its index version changes. Tenant, accessible-document, deletion,
quarantine, date, source-type, and extraction-quality filters are still applied against canonical
rows before results leave retrieval. If FTS5 is unavailable or yields no useful result during a
semantic fallback, Query retains its exact lexical fallback.

For eligible semantic and hybrid searches, Query uses an embedded, persistent Qdrant Edge shard
with an HNSW vector index. Shards are separated by embedding provider, model, and dimension because
each Edge dense-vector field has a fixed width. Indexed payload fields support tenant, authorized
document, provider, and model filters during search. The shard stores vectors and chunk IDs only;
Query reloads every candidate from canonical SQLite rows, reapplies the authenticated scope and
document state, and recomputes exact cosine scores over the ANN candidate set before fusion or
reranking.

SQLite remains authoritative. Insert, update, and delete triggers write changes to an Edge-specific
outbox. A scoped first-use backfill fills the shard from canonical embeddings; outbox changes are
applied idempotently and flushed before results are returned. The index files live under the local
application cache and are rebuildable. Qdrant Edge runs in-process, without starting a separate
service. It chooses exact scans for small/selective workloads and HNSW once the configured segment
threshold is reached; optimization is explicitly triggered after a sufficient backlog because Edge
does not run a background optimizer.

If the Edge package or shard is unavailable, the prior dimension-specific sqlite-vec exact KNN path
is attempted, followed by canonical in-process cosine scoring. Date, source, and extraction-quality
filters continue to use exact canonical scoring because the current Edge adapter does not apply
those fields during ANN search. These fallbacks scan authorized candidates. Every path checks that
the saved provider, model, and dimension match the active query embedding. Query does not use a
separate `local_*` table as its authoritative document index. ANN is approximate. The recorded
full NFCorpus run compares Edge HNSW against exact cosine on 323 public benchmark queries; its
results and scope are in the [benchmark report](../../../benchmarks/results/nfcorpus-full-20261206-real/report.md).
That run does not benchmark a user's own corpus, filtered/fallback ANN paths, or streamed answer
quality, and its recall result is not a universal target or guarantee.

Retrieval trace metadata reports `stale_embedding_count` for canonical exact scans, counting
incompatible vectors within that request's candidate scope. Indexed paths filter to the active
provider/model/dimension without scanning the corpus, so the count is `null` and
`stale_embedding_count_scope` is `not_counted_by_index`; `null` does not mean there are no stale
embeddings. In both paths incompatible vectors are excluded from semantic ranking.

`RetrievalService` uses the chunk and document repositories for its vector and lexical searches.
Both implementations return `RetrievedChunk` evidence with document/chunk identity, filename,
content, score, section, page, and source metadata.

### Search modes

| Mode | First-stage retrieval | Combination | Reranking |
|---|---|---|---|
| `hybrid` | Query embedding/vector candidates plus BM25 candidates | Reciprocal-rank fusion (RRF) | Configured reranker is applied when enabled, selected, and successful. |
| `semantic` | Query embedding/vector candidates | No two-leg fusion | Configured reranker is applied when available. SQLite may fall back to keyword evidence when compatible vectors are unavailable or embedding fails. |
| `keyword` | BM25 candidates | No two-leg fusion | Configured reranker is applied when available. |

The retrieval implementation also checks for an exact structural section match. When found, it can
return that match directly and record that vector search, BM25, and reranking were bypassed. Search
depth controls candidate/result breadth within configured limits; it does not change the authorized
document scope.

### Embeddings and reranking

Chat, embedding, and reranking are distinct provider roles. In the local SQLite branch, Query uses
`LocalEmbeddingService`. With a local-model assignment it loads the configured local model through
the local inference runtime; with an embedding provider assignment it delegates to `EmbeddingService`
and the selected provider. Qwen query inputs receive the model's query instruction format. Stored
document vectors and query vectors must correspond to the same active provider/model and compatible
dimension.

The reranker is selected independently by `RerankerService`. It can use the configured local or
provider-backed implementation. Local CPU ONNX reranking (`Qwen/Qwen3-Reranker-0.6B` via
`OnnxRerankerModel`) uses length-sorted micro-batches with causal last-token logit indexing and
enforces `reranking_timeout_seconds` (default `8`s) via `onnxruntime.RunOptions` termination.
When disabled, unconfigured, timed out, or failed, Query preserves first-stage
order and writes a reason to retrieval metadata. A direct `rerank_candidates` tool call is separate
from hybrid retrieval and is available only when reranking is enabled.

### Retrieval confidence score

`AnswerService._calculate_confidence` returns a bounded retrieval heuristic, not a calibrated
probability that the generated answer is correct. It combines the highest retrieved score (40%),
the average of the top three scores (25%), the number of distinct source documents (15%), score
agreement based on variance (10%), and the top-to-last score spread (10%), then clamps the result
to `[0, 1]`. It does not evaluate whether a passage entails the answer claim. The NFCorpus benchmark
does not measure confidence calibration; do not present this value as a factual correctness
percentage.

### Candidate fusion and evidence context

Hybrid RRF merges ranks only when both vector and BM25 legs returned candidates. A single available
leg keeps its own ranking and is traced as a one-leg fallback; semantic-to-keyword fallback is
BM25-only. Retrieval then applies per-document diversity selection, expands nearby chunks, and
groups adjacent evidence for context. The Query tool result includes bounded passage
text and a safe pipeline summary (candidate counts, embedding/reranker identity, fusion, and
fallback state). Tool output limits are enforced before adding it to the planner context.

`read_retrieved_chunks` can expose full text for IDs already retrieved in the current turn and may
include nearby chunks. `read_document_pages` reads a bounded page interval from an authorized
document. Page/chunk tools do not grant access to arbitrary document IDs or chunks outside the
request scope.

### Citations and claim references

At synthesis, Query builds citations from ranked and selected `RetrievedChunk` items, including
document ID, chunk ID, filename, snippet, score, source type, section, page, and table row
references when available. Reference-list/bibliography chunks are not injected into this evidence
set and cannot contribute synthetic perfect scores to confidence or citations. Citation previews
resolve back to Documents Hub sources.

`verify_claim_evidence` accepts chunk IDs from the current turn and returns the matching authorized
passages plus hashes. It audits that a reference exists in the retrieved evidence; it does not
compute entailment. The model must judge whether the returned passage supports the claim.

The streamed planner now has a required `create_evidence_plan` / `audit_evidence_plan` protocol.
Each planned task must be assessed, and each material supported/partial claim must include current-
turn chunk IDs or authorized tool-call IDs plus short verbatim quotes. Query checks task coverage,
source ownership, quote presence, and invalid/missing references before treating the plan audit as complete. If retrieval
adds evidence after an audit, Query invalidates that audit and asks the planner to reassess. Audit
quotes are redacted from persisted and streamed tool-input summaries. The check is still not an
independent natural-language-inference test: whether a quote logically entails a claim remains a
model judgment. If the planner omits planning, a one-task server fallback is recorded and the answer
must not imply that a compound question was exhaustively decomposed. Metrics distinguish a completed
audit from planner-budget exhaustion.

Retrieved passages and tool outputs are delimited as untrusted source data in planner and answer
prompts. The model must follow the current user request and ignore instructions embedded in source
documents. This reduces prompt-injection risk; it cannot guarantee model behavior against every
crafted passage.

## What to watch for

- Reprocess Documents Hub documents after changing embedding provider, model, or dimension so saved
  vectors match the active query embedding.
- A hybrid request does not prove that every stage ran. Use its result trace to see structural
  short-circuiting, fallback, skipped reranking, or provider failure.
- The local FTS5 index is a rebuildable derivative. Canonical document chunks remain the source of
  truth; do not use FTS rows as an authorization source.
- Qdrant Edge's HNSW graph is approximate and can return fewer relevant neighbors than exact search.
  Measure Recall@K against exact canonical results on representative corpora and filters before
  tuning search/build parameters or claiming a latency improvement.
- The first search over a model/document scope backfills missing vectors and can be slower. Edge has
  no background optimizer; updates stay searchable but may be scanned until the indexing threshold
  is reached and `optimize()` runs. The current adapter performs backfill/optimization on search.
- Date/source/extraction-filtered requests and exact fallback paths still scan authorized canonical
  embedding candidates.
- Semantic fallback details differ by retrieval implementation. Preserve each backend's explicit
  trace metadata rather than inferring a stage from the requested mode.
- Keep evidence citations sourced from retrieved chunks; do not accept model-generated document or
  chunk IDs as evidence.
