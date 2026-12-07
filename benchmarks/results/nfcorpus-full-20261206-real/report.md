# Local RAG benchmark — nfcorpus-full-20261206-real

Generated (UTC): 2026-12-06T17:18:44.845542+00:00

> This report contains aggregate metrics only. It does not include corpus text, query text, credentials, or user document content.

## Run configuration

- **Computer:** Linux x86_64
- **Cpu Count Logical:** 32
- **Database:** isolated temporary SQLite database; corpus ingestion completed before retrieval resume
- **Embedding Model:** Qwen/Qwen3-Embedding-0.6B
- **Embedding Provider:** sentence-transformers
- **Malware Scanner:** disabled for public text corpus
- **Python:** 3.12.15
- **Remote Api Calls:** none; only public Hugging Face corpus metadata/data was downloaded
- **Reranker Model:** Qwen/Qwen3-Reranker-0.6B
- **Reranker Requested:** True
- **Single User Workers:** 1

## Corpus and coverage

- **Chunks Indexed:** 9481
- **Content Hash Deduplicated Records:** 40
- **Corpus Records Processed:** 3633
- **Corpus Revision:** b5026a0e96e8a7ac4f95f482a596389289d46269
- **Dataset:** BeIR/nfcorpus
- **Documents Ingested:** 3593
- **Judged Documents Loaded:** 3633
- **License:** CC-BY-SA-4.0
- **Positive Qrel Document Coverage:** 1.0
- **Qrels Dataset:** BeIR/nfcorpus-qrels
- **Qrels Queries Loaded:** 323
- **Qrels Revision:** a451b3b26d3ae1358f259c1a3a4dd61fcea35a65
- **Queries Available:** 323
- **Queries Evaluated:** 323
- **Queries Run:** 323
- **Split:** test
- **Stop Reason:** stream_exhausted
- **Streaming:** true

## Documents Hub pipeline

- **Idempotency And Tenant Scope:** real isolated tenant/user and normal service path
- **Ingestion Latency:** not recorded; original runner terminated before report writing
- **Parser Chunker Embedder Storage Indexing:** executed by backend services with local Qwen3 CPU ONNX embeddings
- **Pipeline:** real IngestionService.upload_document + process_ingestion_job
- **Upload And Ingestion Status:** completed

## At-a-glance retrieval results

| Retrieval mode | nDCG@5 | Recall@10 | Hit rate@10 | Query latency p50 / p95 |
|---|---:|---:|---:|---:|
| Keyword (FTS5) | 0.3526 | 0.1240 | 0.6378 | 2,768 / 3,489 ms |
| Semantic (Edge HNSW) | 0.3645 | 0.1289 | 0.6718 | 2,932 / 3,568 ms |
| Hybrid | 0.3854 | 0.1366 | 0.6873 | 3,034 / 4,093 ms |

Quality values are qrel-based retrieval metrics. Query latency includes local embedding and any reranking applied by the service.

## Query retrieval quality

| Mode | Metric | Value |
|---|---|---:|
| hybrid | evaluated_queries | 323 |
| hybrid | hit_rate@10 | 0.6873 |
| hybrid | hit_rate@20 | 0.6873 |
| hybrid | hit_rate@5 | 0.6811 |
| hybrid | mrr@10 | 0.5833 |
| hybrid | mrr@20 | 0.5833 |
| hybrid | mrr@5 | 0.5833 |
| hybrid | ndcg@10 | 0.3014 |
| hybrid | ndcg@20 | 0.2495 |
| hybrid | ndcg@5 | 0.3854 |
| hybrid | precision@10 | 0.1724 |
| hybrid | precision@20 | 0.0862 |
| hybrid | precision@5 | 0.3207 |
| hybrid | qrel_queries | 323 |
| hybrid | recall@10 | 0.1366 |
| hybrid | recall@20 | 0.1366 |
| hybrid | recall@5 | 0.1323 |
| keyword | evaluated_queries | 323 |
| keyword | hit_rate@10 | 0.6378 |
| keyword | hit_rate@20 | 0.6378 |
| keyword | hit_rate@5 | 0.6378 |
| keyword | mrr@10 | 0.5544 |
| keyword | mrr@20 | 0.5544 |
| keyword | mrr@5 | 0.5544 |
| keyword | ndcg@10 | 0.2695 |
| keyword | ndcg@20 | 0.2253 |
| keyword | ndcg@5 | 0.3526 |
| keyword | precision@10 | 0.1393 |
| keyword | precision@20 | 0.0697 |
| keyword | precision@5 | 0.2786 |
| keyword | qrel_queries | 323 |
| keyword | recall@10 | 0.1240 |
| keyword | recall@20 | 0.1240 |
| keyword | recall@5 | 0.1240 |
| semantic | evaluated_queries | 323 |
| semantic | hit_rate@10 | 0.6718 |
| semantic | hit_rate@20 | 0.6718 |
| semantic | hit_rate@5 | 0.6687 |
| semantic | mrr@10 | 0.5478 |
| semantic | mrr@20 | 0.5478 |
| semantic | mrr@5 | 0.5478 |
| semantic | ndcg@10 | 0.2833 |
| semantic | ndcg@20 | 0.2344 |
| semantic | ndcg@5 | 0.3645 |
| semantic | precision@10 | 0.1594 |
| semantic | precision@20 | 0.0797 |
| semantic | precision@5 | 0.3028 |
| semantic | qrel_queries | 323 |
| semantic | recall@10 | 0.1289 |
| semantic | recall@20 | 0.1289 |
| semantic | recall@5 | 0.1256 |

## Retrieval backends observed

| Mode | Query traces counted | Backend and reranker trace counts |
|---|---:|---|
| hybrid | 323 | `bm25_backend=fts5`: 308, `bm25_backend=python_exact`: 15, `reranker_model=Qwen/Qwen3-Reranker-0.6B`: 323, `reranker_provider=sentence-transformers`: 323, `reranking_applied=True`: 323, `vector_search_backend=qdrant_edge`: 323 |
| keyword | 323 | `bm25_backend=fts5`: 323, `reranker_model=Qwen/Qwen3-Reranker-0.6B`: 308, `reranker_provider=sentence-transformers`: 308, `reranking_applied=True`: 308, `vector_search_backend=not_run`: 323 |
| semantic | 323 | `bm25_backend=none`: 323, `reranker_model=Qwen/Qwen3-Reranker-0.6B`: 323, `reranker_provider=sentence-transformers`: 323, `reranking_applied=True`: 323, `vector_search_backend=qdrant_edge`: 323 |

## ANN versus exact KNN

- **Status:** measured
- **Queries compared:** 323
- **Edge search algorithm:** {'hnsw_available': 323}
- **ANN Recall@k:** {'10': 1.0, '20': 1.0, '5': 1.0}
- **Unavailable reason:** none
- **Interpretation:** HNSW candidate recall versus exact cosine top-k over canonical authorized embeddings; no answer quality claim.

## Latency and throughput

| Stage / mode | p50 ms | p95 ms | p99 ms | throughput/s |
|---|---:|---:|---:|---:|
| query_hybrid | 3034.138154995162 | 4093.476087000454 | 9698.011235013837 | 0.30085470467983383 |
| query_hybrid_first_request_cold_start_ms | 3956.310989015037 | n/a | n/a | n/a |
| query_hybrid_steady_state | 3029.3872480106074 | 4093.476087000454 | 9698.011235013837 | 0.3010325894872813 |
| query_keyword | 2768.4504560020287 | 3488.754653983051 | 4099.148605979281 | 0.39349499046920805 |
| query_keyword_first_request_cold_start_ms | 10300.920528999995 | n/a | n/a | n/a |
| query_keyword_steady_state | 2762.71137301228 | 3467.391380982008 | 3729.4393549964298 | 0.3972620221975873 |
| query_semantic | 2931.7190750152804 | 3567.8626489825547 | 3821.5964369883295 | 0.336474308150445 |
| query_semantic_first_request_cold_start_ms | 16518.595320987515 | n/a | n/a | n/a |
| query_semantic_steady_state | 2928.577293001581 | 3543.472618999658 | 3813.2549959991593 | 0.34130567325586875 |

## Limitations and interpretation

- This benchmark exercises real local ingestion and retrieval on the full pinned NFCorpus text corpus.
- It does not exercise live chat planning, HTTP/SSE streaming, answer/citation quality, OCR, office parsing, malware scanning, lifecycle, sharing, or external provider calls.
- The original runner terminated after ingestion, so per-document ingestion latency samples were not preserved; query latency and quality are measured by the resumed retrieval pass.
- The sqlite-vec comparison path was unavailable in the first attempt; ANN recall here uses exact cosine over canonical stored embeddings when Edge HNSW is available.
- One local single-user machine result is not a multi-user capacity or universal production guarantee.

## Reproduction

```bash
python -m benchmarks.run --corpus nfcorpus --include-reranker
```
