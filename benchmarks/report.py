"""JSON and Markdown benchmark reports; never serializes document or query text."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def write_report(output_dir: Path, payload: dict[str, Any]) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    json_path = output_dir / "report.json"
    md_path = output_dir / "report.md"
    # Explicitly whitelist aggregate report sections. If a caller accidentally
    # passes a raw query, document record, or other unreviewed field, it cannot
    # leak into the durable result file.
    allowed = (
        "run_id",
        "configuration",
        "corpus",
        "documents_hub",
        "retrieval",
        "ann_exact_comparison",
        "performance",
        "limitations",
        "reproduction_command",
        "workspace_path",
    )
    json_payload = {"generated_at_utc": datetime.now(UTC).isoformat()}
    json_payload.update({key: payload[key] for key in allowed if key in payload})
    json_path.write_text(
        json.dumps(json_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    try:
        json_path.chmod(0o600)
    except OSError:
        pass

    lines = [
        f"# Local RAG benchmark — {payload.get('run_id', 'run')}",
        "",
        f"Generated (UTC): {json_payload['generated_at_utc']}",
        "",
        "> This report contains aggregate metrics only. It does not include corpus text, query text, credentials, or user document content.",
        "",
        "## Run configuration",
        "",
    ]
    for key, value in payload.get("configuration", {}).items():
        lines.append(f"- **{key.replace('_', ' ').title()}:** {value}")
    lines.extend(["", "## Corpus and coverage", ""])
    for key, value in payload.get("corpus", {}).items():
        lines.append(f"- **{key.replace('_', ' ').title()}:** {value}")
    lines.extend(["", "## Documents Hub pipeline", ""])
    for key, value in payload.get("documents_hub", {}).items():
        lines.append(f"- **{key.replace('_', ' ').title()}:** {value}")
    retrieval = payload.get("retrieval", {})
    performance = payload.get("performance", {})
    ann = payload.get("ann_exact_comparison", {})
    lines.extend(
        [
            "",
            "## At-a-glance retrieval results",
            "",
            "| Retrieval mode | nDCG@5 | Recall@10 | Hit rate@10 | Query latency p50 / p95 |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    mode_order = {"keyword": 0, "semantic": 1, "hybrid": 2}
    for mode in sorted(retrieval, key=lambda value: (mode_order.get(value, 3), value)):
        metrics = retrieval[mode]
        quality = metrics.get("quality", {})
        stats = performance.get(f"query_{mode}", {})
        if not isinstance(stats, dict):
            stats = {}
        label = _retrieval_mode_label(mode, metrics, ann)
        ndcg = _format_score(quality.get("ndcg@5"))
        recall = _format_score(quality.get("recall@10"))
        hit_rate = _format_score(quality.get("hit_rate@10"))
        p50 = _format_milliseconds(stats.get("p50_ms"))
        p95 = _format_milliseconds(stats.get("p95_ms"))
        lines.append(f"| {label} | {ndcg} | {recall} | {hit_rate} | {p50} / {p95} ms |")
    lines.extend(
        [
            "",
            "Quality values are qrel-based retrieval metrics. Query latency includes local embedding and any reranking applied by the service.",
        ]
    )
    lines.extend(
        [
            "",
            "## Query retrieval quality",
            "",
            "| Mode | Metric | Value |",
            "|---|---|---:|",
        ]
    )
    for mode, metrics in payload.get("retrieval", {}).items():
        for metric, value in metrics.get("quality", {}).items():
            if isinstance(value, float):
                value = f"{value:.4f}"
            lines.append(f"| {mode} | {metric} | {value} |")
    lines.extend(
        [
            "",
            "## Retrieval backends observed",
            "",
            "| Mode | Query traces counted | Backend and reranker trace counts |",
            "|---|---:|---|",
        ]
    )
    for mode, metrics in payload.get("retrieval", {}).items():
        counts = metrics.get("trace_backend_counts", {})
        summary = (
            ", ".join(f"`{key}`: {value}" for key, value in sorted(counts.items()))
            or "No backend metadata returned"
        )
        lines.append(
            f"| {mode} | {metrics.get('trace_queries_counted', 0)} | {summary} |"
        )
    if ann:
        lines.extend(
            [
                "",
                "## ANN versus exact KNN",
                "",
                f"- **Status:** {ann.get('status', 'not reported')}",
                f"- **Queries compared:** {ann.get('queries_compared', 0)}",
                f"- **Edge search algorithm:** {ann.get('edge_algorithm_counts', {})}",
                f"- **ANN Recall@k:** {ann.get('ann_recall_at_k', {})}",
                f"- **Unavailable reason:** {ann.get('unavailable_reason') or 'none'}",
                f"- **Interpretation:** {ann.get('interpretation', '')}",
            ]
        )
    lines.extend(
        [
            "",
            "## Latency and throughput",
            "",
            "| Stage / mode | p50 ms | p95 ms | p99 ms | throughput/s |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for name, stats in payload.get("performance", {}).items():
        if isinstance(stats, dict) and {
            "upload_ms",
            "processing_ms",
            "end_to_end_ms",
        }.issubset(stats):
            detail = (
                f"upload {stats['upload_ms']} ms; processing {stats['processing_ms']} ms; "
                f"total {stats['end_to_end_ms']} ms"
            )
            lines.append(f"| {name} | {detail} | n/a | n/a | n/a |")
            continue
        if not isinstance(stats, dict):
            lines.append(
                f"| {name} | {stats if stats is not None else 'n/a'} | n/a | n/a | n/a |"
            )
            continue
        lines.append(
            f"| {name} | {stats.get('p50_ms', 'n/a')} | {stats.get('p95_ms', 'n/a')} | "
            f"{stats.get('p99_ms', 'n/a')} | {stats.get('throughput_per_second', 'n/a')} |"
        )
    lines.extend(["", "## Limitations and interpretation", ""])
    for item in payload.get("limitations", []):
        lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "## Reproduction",
            "",
            f"```bash\n{payload.get('reproduction_command', 'python -m benchmarks.run --help')}\n```",
            "",
        ]
    )
    md_path.write_text("\n".join(lines), encoding="utf-8")
    try:
        md_path.chmod(0o600)
    except OSError:
        pass
    return json_path, md_path


def _retrieval_mode_label(
    mode: str, metrics: dict[str, Any], ann: dict[str, Any]
) -> str:
    """Describe the observed backend beside a familiar retrieval mode."""
    title = mode.replace("_", " ").title()
    counts = metrics.get("trace_backend_counts", {})
    if mode == "keyword" and counts.get("bm25_backend=fts5", 0):
        return "Keyword (FTS5)"
    if mode == "semantic" and counts.get("vector_search_backend=qdrant_edge", 0):
        algorithms = ann.get("edge_algorithm_counts", {})
        if algorithms.get("hnsw_available", 0):
            return "Semantic (Edge HNSW)"
        return "Semantic (Edge)"
    return title


def _format_score(value: Any) -> str:
    return f"{value:.4f}" if isinstance(value, (int, float)) else "n/a"


def _format_milliseconds(value: Any) -> str:
    return f"{value:,.0f}" if isinstance(value, (int, float)) else "n/a"
