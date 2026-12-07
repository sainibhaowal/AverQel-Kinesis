# Query and Documents Hub benchmarking

This guide describes the local single-user benchmark suite at
[`benchmarks/`](../../../benchmarks/README.md). It documents what the suite
measures and what cannot be inferred from its results.

## Flow

```mermaid
flowchart LR
    HF[Hugging Face streaming corpus and test qrels] --> UP[IngestionService upload_document]
    UP --> PROC[process_ingestion_job]
    PROC --> STORE[Temporary local storage and SQLite canonical tables]
    STORE --> RET[SQLiteQueryRetrievalService]
    RET --> MODES[Keyword BM25 / Semantic / Hybrid]
    MODES --> METRICS[BEIR nDCG, Recall, MRR, Precision, HitRate]
    RET --> TRACE[ANN / exact / fallback execution traces]
    METRICS --> REPORT[Aggregate Markdown and JSON report]
    TRACE --> REPORT
```

## Exact benchmark boundary

The runner creates a new SQLite file, local storage root, home directory,
tenant, and user for each run. Each public corpus record enters through the
Documents Hub service's upload method and synchronous ingestion worker path.
The service performs its own validation, local storage write, text extraction,
chunking, embedding, and canonical chunk/index persistence. Queue dispatch and
Redis event publication are replaced only inside the benchmark process to
avoid external service contact.

Queries call the production `SQLiteQueryRetrievalService` with the same
isolated user and tenant. Search-mode outputs are evaluated against pinned
BEIR test qrels. Query latency includes model and index work performed by that
service. Trace samples report the actual vector and BM25 backends when exposed
by the retrieval trace.

The suite does not call `/queries/stream` or generate an answer with a planner
and chat model. It therefore does not measure planner tool choice, answer
quality, citation entailment, streamed event latency, or hosted-provider
latency. It does not measure ClamAV because the public-data benchmark disables
the scanner, and the text corpus does not exercise OCR or office parsers.

The planner's evidence-plan state and audit contract have focused offline
`unit_no_db` coverage, including incomplete task sets, out-of-turn references,
exact quote presence, tool-result source references, and quote redaction. These
tests exercise deterministic server checks; they do not prove live-model plan
quality or entailment accuracy.

## Metrics and denominators

The report includes nDCG, Recall, Precision, HitRate, and MRR at the requested
cutoffs. It averages over test queries with at least one positive qrel. Recall
uses all positive qrels per query as its denominator. When `--max-documents`
truncates the corpus, relevant documents outside the local corpus remain
unretrievable; the report shows positive-qrel coverage and the recall metric
is intentionally conservative.

The report records upload-plus-processing latency, per-mode query latency
p50/p95/p99, throughput, document/chunk counts, machine/CPU details, peak
process RSS, models/settings, corpus revisions, and observed retrieval
backends. With `--include-reranker`, the harness adds a benchmark-only local
provider assignment and invokes the production reranker service; the report
shows whether reranking actually applied.

When the Qdrant Edge dependency is available, the harness also sends the cached
query embedding and authorized document scope to Edge and sqlite-vec exact KNN
and reports ANN candidate Recall@5/10/20 and both index-search latencies. This
compares chunk candidate IDs only. If either side is unavailable, no recall
value is reported; observing an ANN trace alone is not a recall measurement.

## Safety and reproducibility

The CLI never reads the configured user database and does not call the HTTP
API, Redis, Celery, hosted models, or remote vector services. It redirects the
app home to a temporary directory before importing backend modules. Installed
model files are accessed read-only. Scratch storage and the benchmark DB are
deleted after report generation unless `--keep-workspace` is explicitly used.
The generated report contains no raw document or query text.

The runner has single-machine guardrails: a default 5 GiB raw-upload budget,
a 2 GiB free-space preflight, one worker, and a required explicit document cap
for BEIR/NQ. Normal Documents Hub content-hash deduplication remains active;
the evaluator maps duplicate qrels to one canonical stored document instead
of pretending those duplicates were separately indexed.

See [`benchmarks/README.md`](../../../benchmarks/README.md) for install/run
commands, corpus revisions, coverage boundaries, and report interpretation.
