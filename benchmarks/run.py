"""Run an isolated Documents Hub and Query benchmark against a pinned BEIR stream.

This process deliberately creates its own SQLite database and local storage.
It never calls the HTTP API, Redis, a remote vector store, or a hosted model.
"""

from __future__ import annotations

import argparse
import atexit
import hashlib
import os
import platform
import shutil
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from benchmarks.hf_beir import DATASETS, load_beir_streaming
from benchmarks.metrics import candidate_recall, evaluate_ranking, percentile
from benchmarks.report import write_report


def _bytes_to_text(row: dict[str, Any]) -> str:
    title = str(row.get("title", "")).strip()
    body = str(row.get("text", row.get("contents", ""))).strip()
    return "\n\n".join(part for part in (title, body) if part)


def _safe_id(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:20]


def _canonicalize_qrels(
    qrels: dict[str, dict[str, int]], doc_to_app_id: dict[str, Any]
) -> tuple[dict[str, dict[str, int]], dict[Any, str]]:
    """Collapse qrel IDs that content-hash dedup maps to one Documents Hub item.

    Unloaded qrel IDs stay unique unretrievable labels, preserving conservative
    recall for a document-capped run.
    """
    canonical_by_app_id: dict[Any, str] = {}
    for source_id, app_id in doc_to_app_id.items():
        canonical_by_app_id.setdefault(app_id, source_id)
    mapped: dict[str, dict[str, int]] = {}
    for query_id, labels in qrels.items():
        target = mapped.setdefault(query_id, {})
        for source_id, score in labels.items():
            app_id = doc_to_app_id.get(source_id)
            canonical_id = (
                canonical_by_app_id[app_id]
                if app_id is not None
                else f"unloaded:{source_id}"
            )
            target[canonical_id] = max(target.get(canonical_id, 0), int(score))
    return mapped, canonical_by_app_id


def _ms(values: list[float]) -> dict[str, float | None]:
    total_s = sum(values) / 1000
    return {
        "p50_ms": percentile(values, 50),
        "p95_ms": percentile(values, 95),
        "p99_ms": percentile(values, 99),
        "throughput_per_second": (len(values) / total_s if total_s > 0 else None),
    }


def _prepare_isolated_home(root: Path, models_dir: Path) -> None:
    """Set the app home before backend imports and expose installed models read-only."""
    home = root / "home"
    home.mkdir(parents=True, mode=0o700)
    (home / "models").mkdir(mode=0o700)
    for model_group in ("embeddings", "rerankers", "ocr"):
        source = models_dir / model_group
        if source.exists():
            target = home / "models" / model_group
            target.symlink_to(source.resolve(), target_is_directory=True)
    os.environ["AVERQEL_HOME"] = str(home)
    os.environ["AVERQEL_DESKTOP_LOCAL_RUNTIME"] = "1"
    os.environ["AKS_DATABASE_URL"] = f"sqlite:///{root / 'db' / 'benchmark.db'}"
    os.environ["AKS_STORAGE_BACKEND"] = "local"


def run(args: argparse.Namespace) -> dict[str, Any]:
    if args.max_documents is not None and args.max_documents <= 0:
        raise ValueError("--max-documents must be greater than zero")
    if args.max_queries is not None and args.max_queries <= 0:
        raise ValueError("--max-queries must be greater than zero")
    if args.max_bytes <= 0:
        raise ValueError("--max-bytes must be greater than zero")
    if args.min_free_gb < 0:
        raise ValueError("--min-free-gb cannot be negative")
    if args.corpus == "nq" and args.max_documents is None:
        raise ValueError(
            "BEIR/NQ is too large for an unbounded desktop run; set --max-documents explicitly"
        )
    if args.top_k <= 0:
        raise ValueError("--top-k must be greater than zero")

    repo_root = Path(__file__).resolve().parents[1]
    result_dir = Path(args.output_dir).expanduser().resolve()
    result_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    run_id = args.run_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    output_dir = result_dir / run_id
    if output_dir.exists():
        raise FileExistsError(f"Report output already exists: {output_dir}")
    output_dir.mkdir(parents=True, mode=0o700)

    scratch = Path(tempfile.mkdtemp(prefix="averqel-benchmark-"))
    keep_scratch = bool(args.keep_workspace)
    if not keep_scratch:
        atexit.register(shutil.rmtree, scratch, ignore_errors=True)
    model_dir = Path(args.models_dir).expanduser().resolve()
    if shutil.disk_usage(scratch).free < args.min_free_gb * 1024**3:
        raise RuntimeError(
            f"Insufficient free disk space: require at least {args.min_free_gb} GiB before benchmarking"
        )
    _prepare_isolated_home(scratch, model_dir)

    # Backend imports occur only after AVERQEL_HOME is redirected to a fresh
    # directory. Models are read via symlinks; app writes stay under scratch.
    sys.path.insert(0, str(repo_root / "backend"))
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import Session

    import app.main  # noqa: F401 - imports all ORM tables into Base.metadata
    from app.auth.dependencies import AuthContext
    from app.auth.models.tenant import Tenant
    from app.auth.models.user import User
    from app.core.config import Settings
    from app.documents.models.document import Document
    from app.documents.models.document_chunk import DocumentChunk
    from app.platform.database.base import Base
    from app.platform.database.session import _set_sqlite_pragma
    from app.platform.database.sqlite_compat import sanitize_metadata_for_sqlite
    from app.query.services.edge_vector_index import CanonicalEdgeVectorIndex
    from app.query.services.sqlite_retrieval import SQLiteQueryRetrievalService
    from app.query.services.sqlite_vector_index import CanonicalSQLiteVectorIndex
    from app.query.services.trace_service import TraceCollector
    from app.ingestion.services.ingestion_service import IngestionService
    from app.local_vector.services import (
        _resolve_embedding_model_path,
        _resolve_reranker_model_path,
    )
    from app.providers.models.provider_config import ProviderConfig

    if _resolve_embedding_model_path("Qwen/Qwen3-Embedding-0.6B") is None:
        raise RuntimeError(
            "The local Qwen3 embedding model is not installed under --models-dir; "
            "install it in AverQel settings or pass the correct models directory."
        )
    if (
        args.include_reranker
        and _resolve_reranker_model_path("Qwen/Qwen3-Reranker-0.6B") is None
    ):
        raise RuntimeError(
            "The local Qwen3 reranker is not installed under --models-dir; "
            "install it in AverQel settings or omit --include-reranker."
        )

    dataset = load_beir_streaming(args.corpus, max_queries=args.max_queries)
    db_path = scratch / "db" / "benchmark.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{db_path}", connect_args={"check_same_thread": False}
    )
    event.listen(engine, "connect", _set_sqlite_pragma)
    sanitize_metadata_for_sqlite(Base.metadata)
    Base.metadata.create_all(engine)
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{db_path}",
        storage_backend="local",
        local_storage_path=str(scratch / "storage"),
        redis_url="redis://127.0.0.1:6399/15",
        local_vector_enabled=True,
        local_vector_dimension=1024,
        embedding_dimension=1024,
        embedding_provider="sentence-transformers",
        embedding_model="Qwen/Qwen3-Embedding-0.6B",
        local_models_root=str(model_dir / "embeddings"),
        reranking_enabled=args.include_reranker,
        reranking_provider="sentence-transformers"
        if args.include_reranker
        else "disabled",
        reranking_model="Qwen/Qwen3-Reranker-0.6B",
        malware_scan_enabled=False,
        malware_scan_required=False,
        llm_provider="disabled",
        storage_quota_enabled=False,
    )

    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    with Session(engine, expire_on_commit=False) as db:
        db.add(Tenant(id=tenant_id, name="Isolated benchmark tenant"))
        db.add(
            User(
                id=user_id,
                tenant_id=tenant_id,
                email="benchmark.invalid@example.invalid",
                display_name="Benchmark",
                collection_code=f"b{uuid.uuid4().hex[:12]}",
                password_hash="not-a-login-credential",
            )
        )
        if args.include_reranker:
            db.add(
                ProviderConfig(
                    id=uuid.uuid4(),
                    tenant_id=tenant_id,
                    owner_user_id=user_id,
                    visibility_scope="tenant",
                    provider_type="sentence-transformers",
                    display_name="Isolated benchmark local reranker",
                    auth_mode="none",
                    enabled=True,
                    is_local=True,
                    supports_reranking=True,
                    default_reranker_model="Qwen/Qwen3-Reranker-0.6B",
                )
            )
        db.commit()
        auth = AuthContext(
            user_id=user_id,
            tenant_id=tenant_id,
            roles=frozenset({"owner"}),
            token_id="benchmark-only",
        )
        ingestion = IngestionService(db, settings)
        # Keep the real service flow, but replace only external queue/event
        # boundaries so no Redis/Celery process is contacted.
        ingestion._enqueue_ingestion = lambda **_kwargs: None
        ingestion._publish_update = lambda *_args, **_kwargs: None
        ingestion.storage_quota = None

        doc_to_app_id: dict[str, uuid.UUID] = {}
        upload_ms: list[float] = []
        processing_ms: list[float] = []
        end_to_end_document_ms: list[float] = []
        doc_count = 0
        byte_count = 0
        stop_reason = "stream_exhausted"
        corpus_start = time.perf_counter()
        for row in dataset.documents:
            if args.max_documents is not None and doc_count >= args.max_documents:
                stop_reason = "max_documents"
                break
            source_id = str(row.get("_id", row.get("id", "")))
            content = _bytes_to_text(row)
            if not source_id or not content:
                continue
            payload = content.encode("utf-8")
            if byte_count + len(payload) > args.max_bytes:
                print("stopping at --max-bytes workspace budget", flush=True)
                stop_reason = "max_bytes"
                break
            if shutil.disk_usage(scratch).free < args.min_free_gb * 1024**3:
                print("stopping at --min-free-gb workspace reserve", flush=True)
                stop_reason = "minimum_free_space_reserve"
                break
            filename = f"beir-{_safe_id(source_id)}.txt"
            started = time.perf_counter()
            upload_started = time.perf_counter()
            uploaded = ingestion.upload_document(
                auth=auth,
                idempotency_key=f"hf-beir:{args.corpus}:{source_id}",
                filename=filename,
                content_type="text/plain",
                payload=payload,
            )
            upload_ms.append((time.perf_counter() - upload_started) * 1000)
            if uploaded.ingestion_job_id is None:
                raise RuntimeError(
                    f"Document Hub did not create an ingestion job for item {doc_count}"
                )
            process_started = time.perf_counter()
            ingestion.process_ingestion_job(
                tenant_id=tenant_id, job_id=uploaded.ingestion_job_id
            )
            processing_ms.append((time.perf_counter() - process_started) * 1000)
            doc = db.get(Document, uploaded.document_id)
            if doc is None or doc.status != "indexed":
                raise RuntimeError(
                    f"Document Hub ingestion failed for item {doc_count}: {getattr(doc, 'status', None)}"
                )
            doc_to_app_id[source_id] = uploaded.document_id
            end_to_end_document_ms.append((time.perf_counter() - started) * 1000)
            byte_count += len(payload)
            doc_count += 1
            if doc_count % args.progress_every == 0:
                print(f"ingested {doc_count} documents", flush=True)

        chunk_count = (
            db.query(DocumentChunk).filter(DocumentChunk.tenant_id == tenant_id).count()
        )
        unique_documents = len(set(doc_to_app_id.values()))
        duplicate_records = max(0, doc_count - unique_documents)
        evaluation_qrels, canonical_by_app_id = _canonicalize_qrels(
            dataset.qrels, doc_to_app_id
        )
        ingest_elapsed = time.perf_counter() - corpus_start

        # Only evaluate queries whose qrel positive set is represented in the
        # ingested corpus. Keep all original labels in recall denominators for
        # honest, conservative recall when a partial corpus was requested.
        eval_queries = {
            qid: query
            for qid, query in dataset.queries.items()
            if any(
                docid in doc_to_app_id
                for docid, score in dataset.qrels.get(qid, {}).items()
                if score > 0
            )
        }
        modes = ("keyword", "semantic", "hybrid")
        retrieval: dict[str, dict[str, Any]] = {}
        performance: dict[str, Any] = {
            "documents_hub_upload_validation_scan_storage": _ms(upload_ms),
            "documents_hub_extraction_chunk_embedding_index": _ms(processing_ms),
            "documents_hub_upload_plus_ingestion": _ms(end_to_end_document_ms),
            "documents_hub_first_record_cold_start": {
                "upload_ms": upload_ms[0] if upload_ms else None,
                "processing_ms": processing_ms[0] if processing_ms else None,
                "end_to_end_ms": end_to_end_document_ms[0]
                if end_to_end_document_ms
                else None,
            },
            "documents_hub_steady_state_upload": _ms(upload_ms[1:]),
            "documents_hub_steady_state_processing": _ms(processing_ms[1:]),
        }
        query_engine = SQLiteQueryRetrievalService(db, settings)
        embedding_cache = _QueryEmbeddingCache(query_engine.embeddings)
        query_engine.embeddings = embedding_cache
        query_ms: dict[str, list[float]] = {mode: [] for mode in modes}
        rankings: dict[str, dict[str, list[str]]] = {mode: {} for mode in modes}
        trace_counts: dict[str, dict[str, int]] = {mode: {} for mode in modes}
        ann_recall: dict[int, list[float]] = {k: [] for k in (5, 10, 20)}
        ann_search_ms: list[float] = []
        exact_index_ms: list[float] = []
        ann_algorithm_counts: dict[str, int] = {}
        ann_unavailable_reason: str | None = None

        for qid, query in eval_queries.items():
            for mode in modes:
                trace = TraceCollector(search_strategy=mode)
                started = time.perf_counter()
                results = query_engine.retrieve(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    query=query,
                    top_k=args.top_k,
                    document_ids=None,
                    created_at_from=None,
                    created_at_to=None,
                    source_types=None,
                    min_extraction_coverage=None,
                    max_extraction_coverage=None,
                    search_mode=mode,
                    trace=trace,
                )
                query_ms[mode].append((time.perf_counter() - started) * 1000)
                seen: set[str] = set()
                ranked_ids: list[str] = []
                for chunk in results:
                    source_id = canonical_by_app_id.get(chunk.document_id)
                    if source_id is not None and source_id not in seen:
                        seen.add(source_id)
                        ranked_ids.append(source_id)
                rankings[mode][qid] = ranked_ids
                for key, value in _trace_backend_counts([trace.to_dict()]).items():
                    trace_counts[mode][key] = trace_counts[mode].get(key, 0) + value

            embedded_query = embedding_cache.query_results.get(query)
            if embedded_query is not None:
                query_vector = embedded_query.vectors[0]
                provider = embedded_query.metadata.provider
                model = embedded_query.metadata.model
                scoped_ids = query_engine.documents.get_accessible_document_ids(
                    tenant_id=tenant_id,
                    user_id=user_id,
                )
                started = time.perf_counter()
                ann_result = CanonicalEdgeVectorIndex(db).search(
                    tenant_id=tenant_id,
                    document_ids=scoped_ids,
                    query_vector=query_vector,
                    provider=provider,
                    model=model,
                    top_k=20,
                )
                ann_search_ms.append((time.perf_counter() - started) * 1000)
                if ann_result is None:
                    ann_unavailable_reason = (
                        "Qdrant Edge ANN index unavailable in this environment"
                    )
                else:
                    ann_algorithm_counts[ann_result.algorithm] = (
                        ann_algorithm_counts.get(ann_result.algorithm, 0) + 1
                    )
                    if ann_result.algorithm != "hnsw_available":
                        ann_unavailable_reason = "Qdrant Edge used exact_small_index; the corpus is below the HNSW indexing threshold"
                        continue
                    started = time.perf_counter()
                    exact_result = CanonicalSQLiteVectorIndex(db).search(
                        tenant_id=tenant_id,
                        document_ids=scoped_ids,
                        query_vector=query_vector,
                        provider=provider,
                        model=model,
                        top_k=20,
                    )
                    exact_index_ms.append((time.perf_counter() - started) * 1000)
                    if exact_result is None:
                        ann_unavailable_reason = (
                            "sqlite-vec exact KNN baseline unavailable"
                        )
                    else:
                        ann_ids = [str(item[0]) for item in ann_result.hits]
                        exact_ids = [str(item[0]) for item in exact_result]
                        for k in ann_recall:
                            value = candidate_recall(ann_ids, exact_ids, k=k)
                            if value is not None:
                                ann_recall[k].append(value)

        for mode in modes:
            quality = evaluate_ranking(
                rankings[mode], evaluation_qrels, k_values=(5, 10, 20)
            )
            retrieval[mode] = {
                "quality": quality,
                "queries_run": len(query_ms[mode]),
                "trace_queries_counted": len(query_ms[mode]),
                "trace_backend_counts": trace_counts[mode],
                "reranker_requested": bool(args.include_reranker),
            }
            performance[f"query_{mode}"] = _ms(query_ms[mode])
            performance[f"query_{mode}_first_request_cold_start_ms"] = (
                query_ms[mode][0] if query_ms[mode] else None
            )
            performance[f"query_{mode}_steady_state"] = _ms(query_ms[mode][1:])

        ann_comparison = {
            "status": "measured" if any(ann_recall.values()) else "unavailable",
            "queries_compared": max(
                (len(values) for values in ann_recall.values()), default=0
            ),
            "ann_recall_at_k": {
                str(k): (sum(values) / len(values) if values else None)
                for k, values in ann_recall.items()
            },
            "ann_search_latency": _ms(ann_search_ms),
            "exact_knn_search_latency": _ms(exact_index_ms),
            "edge_algorithm_counts": ann_algorithm_counts,
            "unavailable_reason": ann_unavailable_reason
            or (
                None
                if any(ann_recall.values())
                else "No comparable ANN/exact results were produced in this run"
            ),
            "interpretation": (
                "ANN candidate recall compares chunk IDs against sqlite-vec exact top-k; "
                "it does not measure final reranked answer quality."
            ),
        }

    try:
        import resource

        peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak_rss_divisor = 1024 * 1024 if platform.system() == "Darwin" else 1024
        peak_rss_mb = round(peak_rss / peak_rss_divisor, 1)
    except Exception:
        peak_rss_mb = None
    report = {
        "run_id": run_id,
        "configuration": {
            "computer": f"{platform.system()} {platform.machine()}",
            "cpu_count_logical": os.cpu_count(),
            "cpu_model": platform.processor() or "not reported by operating system",
            "single_user_workers": 1,
            "python": platform.python_version(),
            "database": "temporary SQLite; fresh schema; deleted after run unless --keep-workspace",
            "storage": "temporary local filesystem; deleted after run unless --keep-workspace",
            "workspace_byte_limit": args.max_bytes,
            "minimum_free_disk_required_gb": args.min_free_gb,
            "max_documents": args.max_documents
            if args.max_documents is not None
            else "unbounded",
            "max_queries": args.max_queries
            if args.max_queries is not None
            else "full qrels test set",
            "embedding_provider": settings.embedding_provider,
            "embedding_model": settings.embedding_model,
            "reranker_model": settings.reranking_model
            if args.include_reranker
            else "not requested",
            "reranker_requested": args.include_reranker,
            "malware_scanner": "disabled for public benchmark payloads; scanner performance is not measured",
            "remote_api_calls": "disabled; no API/Redis/Celery/hosted-model endpoints used",
            "peak_process_rss_mb": peak_rss_mb,
        },
        "corpus": {
            **dataset.manifest,
            "corpus_records_processed": doc_count,
            "stop_reason": stop_reason,
            "documents_ingested": unique_documents,
            "content_hash_deduplicated_records": duplicate_records,
            "chunks_indexed": chunk_count,
            "queries_available": len(dataset.queries),
            "queries_run": len(eval_queries),
            "qrels_queries_loaded": len(dataset.qrels),
            "judged_documents_loaded": len(doc_to_app_id),
            "raw_upload_bytes": byte_count,
            "positive_qrel_document_coverage": round(
                sum(
                    1
                    for labels in dataset.qrels.values()
                    for docid, score in labels.items()
                    if score > 0 and docid in doc_to_app_id
                )
                / max(
                    1,
                    sum(
                        1
                        for labels in dataset.qrels.values()
                        for score in labels.values()
                        if score > 0
                    ),
                ),
                6,
            ),
        },
        "documents_hub": {
            "upload_and_ingestion_status": "completed",
            "pipeline": "real IngestionService upload_document + process_ingestion_job",
            "parser_chunker_embedder_storage_indexing": "executed by backend services",
            "idempotency_and_tenant_scope": "real isolated tenant/user and normal service path",
            "corpus_records_per_second": round(doc_count / ingest_elapsed, 4)
            if ingest_elapsed
            else None,
            "unique_documents_per_second": round(unique_documents / ingest_elapsed, 4)
            if ingest_elapsed
            else None,
        },
        "retrieval": retrieval,
        "ann_exact_comparison": ann_comparison,
        "performance": performance,
        "limitations": [
            "NFCorpus is a public BEIR test set and does not represent every user's file type, language, or domain.",
            "This single-user run uses one worker and one local machine; throughput is not a multi-user capacity claim.",
            "The Query benchmark measures the actual SQLiteQueryRetrievalService, not streamed planner generation, answer quality, or chat-provider latency.",
            "Malware scanning is disabled in this isolated public-data run; OCR/office parsing are not represented by the text-only corpus.",
            "If a document/query cap was supplied, qrel document coverage is reported and recall remains conservative against the full loaded qrels.",
            "The local vector index may choose ANN or exact fallback; trace backend counts expose the path observed during this run.",
        ],
        "reproduction_command": _reproduction(args),
        "workspace_path": str(scratch)
        if keep_scratch
        else "removed after report creation",
    }
    write_report(output_dir, report)
    engine.dispose()
    if not keep_scratch:
        shutil.rmtree(scratch, ignore_errors=True)
    return report


def _trace_backend_counts(traces: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for trace in traces:
        metadata = trace.get("metadata", {})
        for key in (
            "vector_search_backend",
            "bm25_backend",
            "reranking_applied",
            "reranker_provider",
            "reranker_model",
            "reranker_failure_reason",
            "semantic_fallback",
        ):
            value = metadata.get(key)
            if value is not None:
                label = f"{key}={value}"
                counts[label] = counts.get(label, 0) + 1
    return counts


class _QueryEmbeddingCache:
    """Memoize real query vectors so each mode and ANN comparison share one call."""

    def __init__(self, delegate: Any) -> None:
        self.delegate = delegate
        self.query_results: dict[str, Any] = {}

    def embed_many_with_metadata(self, texts: list[str], **kwargs: Any) -> Any:
        if kwargs.get("input_type") == "query" and len(texts) == 1:
            query = texts[0]
            if query not in self.query_results:
                self.query_results[query] = self.delegate.embed_many_with_metadata(
                    texts, **kwargs
                )
            return self.query_results[query]
        return self.delegate.embed_many_with_metadata(texts, **kwargs)


def _reproduction(args: argparse.Namespace) -> str:
    parts = ["python -m benchmarks.run", "--corpus", args.corpus]
    if args.max_documents:
        parts += ["--max-documents", str(args.max_documents)]
    if args.max_queries:
        parts += ["--max-queries", str(args.max_queries)]
    if args.max_bytes != 5 * 1024**3:
        parts += ["--max-bytes", str(args.max_bytes)]
    if args.include_reranker:
        parts.append("--include-reranker")
    return " ".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", choices=sorted(DATASETS), default="nfcorpus")
    parser.add_argument(
        "--max-documents",
        type=int,
        help="Stop streaming after this many corpus records",
    )
    parser.add_argument(
        "--max-queries",
        type=int,
        help="Limit streamed test queries; default loads the full test split",
    )
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=5 * 1024**3,
        help="Maximum raw corpus payload bytes written in this run",
    )
    parser.add_argument(
        "--min-free-gb",
        type=float,
        default=2.0,
        help="Refuse to start with less free space on the scratch filesystem",
    )
    parser.add_argument(
        "--include-reranker",
        action="store_true",
        help="Enable the configured local reranker selection",
    )
    parser.add_argument(
        "--models-dir", default=str(Path.home() / ".averqel-harness" / "models")
    )
    parser.add_argument("--output-dir", default=str(Path(__file__).parent / "results"))
    parser.add_argument("--run-id")
    parser.add_argument("--progress-every", type=int, default=100)
    parser.add_argument(
        "--keep-workspace",
        action="store_true",
        help="Keep the generated isolated SQLite/storage workspace for inspection",
    )
    args = parser.parse_args()
    if args.progress_every <= 0:
        parser.error("--progress-every must be greater than zero")
    report = run(args)
    print(f"Completed {report['run_id']}")
    print(f"Report: {Path(args.output_dir).resolve() / report['run_id'] / 'report.md'}")
    print(
        f"Documents: {report['corpus']['documents_ingested']}; chunks: {report['corpus']['chunks_indexed']}; queries: {report['corpus']['queries_run']}"
    )


if __name__ == "__main__":
    main()
