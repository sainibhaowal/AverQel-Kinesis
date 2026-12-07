# Local Query and Documents Hub benchmark suite

This benchmark suite measures one AverQel Kinesis instance on one workstation.
It is a local engineering measurement, not a hosted service or a multi-user
capacity claim. The default corpus is BEIR/NFCorpus, streamed from pinned
Hugging Face revisions. The suite also supports BEIR/NQ for explicit scale
experiments with a document cap. It uses Hugging Face's
[dataset streaming interface](https://huggingface.co/docs/datasets/stream),
[BEIR/NFCorpus](https://huggingface.co/datasets/BeIR/nfcorpus), and
[BEIR/NQ](https://huggingface.co/datasets/BeIR/nq). The retrieval metric set
follows the heterogeneous retrieval evaluation approach described in the
[BEIR paper](https://arxiv.org/abs/2104.08663).

## What it measures

| Area | Measured path | Evidence |
|---|---|---|
| Documents Hub | Real `IngestionService.upload_document` followed by `process_ingestion_job` for each public corpus text record | Upload plus extraction/chunking/embedding/storage/indexing latency, docs/sec, chunks and bytes |
| Query retrieval | Real `SQLiteQueryRetrievalService.retrieve` over the resulting canonical SQLite records | Keyword/BM25, semantic, and hybrid ranking quality against BEIR qrels; p50/p95/p99 and queries/sec |
| Local vector execution | The service's configured local vector candidate path | Trace-observed backend counts, such as Qdrant Edge ANN, sqlite-vec exact KNN, exact Python fallback, or semantic-to-keyword fallback |
| ANN fidelity (when Qdrant Edge is installed) | Same query vector and authorized chunk scope sent to Edge and sqlite-vec exact KNN | Candidate Recall@5/10/20 plus separate index-search latency; unavailable paths are reported as unavailable |
| Relevance | Test-split BEIR qrels | nDCG@5/10/20, Recall@5/10/20, Precision@k, HitRate@k, and MRR@k |
| Workstation | Current process and host metadata | Logical CPU count and peak process RSS; one worker by default |

## Surface coverage

| System surface | Status in this suite |
|---|---|
| Documents Hub upload validation, content hash deduplication, tenant ownership, local storage, extraction, chunking, local embedding, canonical persistence and indexed state | Executed through the real service/worker methods with one isolated tenant |
| Documents Hub malware scan timing and malware-block behavior | Not measured; the public-data run disables ClamAV and existing focused tests remain the behavior evidence |
| OCR, PDF/Office parsers, versioning, retries, deletion, lifecycle retention, sharing and collection permissions | Not represented by NFCorpus text payloads; use dedicated service tests or format-specific benchmark fixtures before making claims about these paths |
| Query keyword/BM25, semantic embedding, hybrid fusion, local vector index and reranker | Executed through `SQLiteQueryRetrievalService`; per-query trace reports actual paths |
| Planner evidence-plan contract | Focused `unit_no_db` tests validate task shape, required coverage audit, quote/reference checks, source redaction, and adaptive budgets; these do not measure live-model plan quality |
| Query planner/tool selection, authenticated HTTP/SSE streaming, answer generation, citations/faithfulness, conversation persistence and hosted providers | Not measured by this corpus runner; it does not issue chat or HTTP requests |
| Tenant isolation | Isolated user and tenant are used end-to-end for documents and retrieval; this is not a cross-tenant security test |

The runner does not call the Query HTTP endpoint or stream planner-generated
answers. It benchmarks the underlying canonical retrieval service. Planner
contract behavior has focused offline tests, but live-model plan decomposition,
tool choice, HTTP/SSE streaming, answer quality, and citation entailment are not
measured by the corpus run. OCR and office format extraction, ClamAV scan time,
and multi-user capacity are also outside its measured scope. Do not infer these
results from retrieval scores.

## Safe setup

Run from the repository root with the backend's supported Python environment
(`backend/.venv/bin/python` on Linux/macOS, or the equivalent venv interpreter
on Windows).
The optional Hugging Face dependency is isolated from the app runtime:

```bash
backend/.venv/bin/python -m pip install -r benchmarks/requirements.txt
```

The default benchmark requires the installed local CPU Qwen3 embedding model
under `~/.averqel-harness/models/embeddings/Qwen--Qwen3-Embedding-0.6B`.
It does not download model weights. If the model is elsewhere, pass
`--models-dir`. Reranking is opt-in and requires its local model and provider
assignment to be available in the isolated app configuration; the report
records whether reranking was requested and what execution traces observed.

## Run

The full quality profile streams the NFCorpus corpus, test queries, and test
qrels. It processes one document at a time with one worker and runs all
eligible test queries in keyword, semantic, and hybrid modes:

```bash
python -m benchmarks.run --corpus nfcorpus
```

For a bounded smoke run:

```bash
python -m benchmarks.run --corpus nfcorpus --max-documents 100 --max-queries 20
```

For a larger streaming workload, select Natural Questions and set an explicit
single-machine corpus cap. Qrel coverage is shown so a truncated corpus cannot
be mistaken for a full quality evaluation:

```bash
python -m benchmarks.run --corpus nq --max-documents 10000 --max-queries 100
```

BEIR/NQ is rejected without `--max-documents`; all runs also stop before
writing beyond the default 5 GiB raw-payload budget and require at least 2 GiB
free on the scratch filesystem. Adjust `--max-bytes` or `--min-free-gb`
explicitly when the workstation has more capacity.

Add `--include-reranker` to seed a benchmark-only local provider assignment and
run the installed Qwen3 reranker through the production `RerankerService`.
The report includes trace evidence of whether it applied; a requested model
that fails to load aborts the run instead of silently reporting reranked
quality.
Use `--keep-workspace` only when inspecting the disposable SQLite database and
storage files is necessary. Otherwise, scratch data is deleted when the report
is written. Results are saved under `benchmarks/results/<run-id>/` as
`report.md` and `report.json`; reports contain aggregate measurements, never
document text, query text, credentials, or document names.

## Isolation and data handling

- Every run creates a fresh temporary SQLite database, filesystem storage,
  app home, tenant and user. It never opens the configured application DB.
- The upload and ingestion service path is used, but the queue and status event
  boundaries are replaced in-process so no Redis/Celery service is contacted.
- The benchmark disables malware scanning for its public text fixtures; scan
  performance is therefore not measured. It uses no OCR and does not submit
  content to hosted models or external APIs.
- Installed local model files are read through temporary-home symlinks. Model
  weights remain unchanged; all app writes go to the disposable workspace.
- Hugging Face dataset streams require network access unless the datasets are
  already cached. The selected datasets are public CC BY-SA 4.0 sources. Keep
  attribution and the license with any derived dataset redistribution.
- The report is created with user-only permissions where the filesystem
  supports them. No raw corpus records are copied into result files.
- Content-hash duplicates are handled by the normal Documents Hub dedup path.
  The evaluator maps duplicate qrels to their canonical stored document and
  reports the number of collapsed corpus records.

## Reading the results

Every generated Markdown report starts with an **At-a-glance retrieval
results** table. The report generator builds it from the run's qrel metrics,
observed retrieval backends, and measured per-mode query latency; unavailable
metrics are shown as `n/a`.

Ranking metrics average only qrel queries with at least one positive label.
Recall denominators include every positive qrel for that query. With a corpus
cap, missing relevant documents remain in that denominator, so recall is
conservative; the report separately gives positive-qrel document coverage.
The report's `queries_run` count is the number of queries actually sent to the
retriever; a query with no positive document in the partial corpus is still
included in the qrel-based metric denominator with an empty result.
Latency percentiles measure each completed service invocation, including local
embedding and any reranking actually selected by that service. Ingestion
throughput includes upload plus synchronous processing and is not an isolated
embedding-only rate.

The vector trace counts are the evidence for which local path ran. An
installation may use ANN for eligible unfiltered searches and exact KNN or
fallback for others. If a backend is absent from the trace report, do not claim
that it was benchmarked. Compare runs only when corpus revision, document and
query coverage, model files, settings, hardware, and search configuration are
equivalent.

When Edge is installed, ANN Recall@k compares returned chunk IDs with the
sqlite-vec exact top-k on the same tenant scope and embedding. This measures
candidate fidelity only; it does not establish answer correctness or final
reranked quality. If Edge is not installed or exact KNN is unavailable, the
report says so and gives no recall score.

## Recorded full-corpus run

The latest recorded full run is the pinned NFCorpus test split, streamed to
completion: 3,633 source records, 3,593 deduplicated documents, 9,481 indexed
chunks, and all 323 judged queries. It used the real Documents Hub ingestion
services, local CPU Qwen3 embeddings, FTS5, Edge HNSW, and the local Qwen3
reranker. The summary below is single-user retrieval evidence for this machine;
latency includes embedding and reranking when the service applied reranking.

| Retrieval mode | nDCG@5 | Recall@10 | Hit rate@10 | Query latency p50 / p95 |
|---|---:|---:|---:|---:|
| Keyword (FTS5) | 0.3526 | 0.1240 | 0.6378 | 2,768 / 3,489 ms |
| Semantic (Edge HNSW) | 0.3645 | 0.1289 | 0.6718 | 2,932 / 3,568 ms |
| Hybrid | **0.3854** | **0.1366** | **0.6873** | 3,034 / 4,093 ms |

See the [full Markdown report](results/nfcorpus-full-20261206-real/report.md)
and [aggregate JSON](results/nfcorpus-full-20261206-real/report.json) for
dataset and qrels revisions, all ranking metrics, latency distributions,
backend/reranker trace counts, ANN-versus-exact comparison, and limitations.
The Edge ANN candidate recall matched exact top-k on the 323 evaluated queries;
this measures vector-neighbor fidelity, not answer correctness. Ingestion
latency was not recorded because the original runner stopped after ingestion
before it could write its report; retrieval was resumed and completed from the
isolated corpus database. The report explicitly excludes planner, HTTP/SSE,
answer/citation quality, OCR/Office, malware scanning, lifecycle, sharing, and
external-provider coverage.

An earlier [bounded smoke run](results/nfcorpus-bounded-25-20261206-verified/report.md)
used only 25 corpus records and 3 queries. Keep it as a historical execution
smoke signal; do not compare its quality scores with the full-corpus result.

## Implementation map

- `hf_beir.py`: pinned streaming loaders and test-split qrels.
- `run.py`: disposable app home/database, Documents Hub ingestion, Query
  retrieval, latency/resource collection, and backend trace summary.
- `metrics.py`: qrel-aware metrics and deterministic percentiles.
- `report.py`: aggregate-only Markdown and JSON output.
- `tests/`: offline unit coverage for ranking metrics, stream loading, and
  report privacy.
- [`../backend/docs/query/09-benchmarking.md`](../backend/docs/query/09-benchmarking.md):
  Query architecture scope and detailed operational guidance.
