from __future__ import annotations

import json

import pytest

from benchmarks.metrics import candidate_recall, evaluate_ranking, percentile
from benchmarks.report import write_report
from benchmarks.retrieval import TextCorpus, cosine_rank, reciprocal_rank_fusion
from benchmarks.run import _canonicalize_qrels


def test_ranking_metrics_use_all_positive_qrels_as_recall_denominator() -> None:
    result = evaluate_ranking(
        {"q1": ["d2", "d1"]},
        {"q1": {"d1": 2, "d2": 1, "d3": 1}},
        k_values=(1, 2),
    )
    assert result["evaluated_queries"] == 1
    assert result["recall@1"] == pytest.approx(1 / 3)
    assert result["precision@1"] == 1
    assert result["hit_rate@2"] == 1
    assert result["ndcg@1"] == pytest.approx(1 / 3)


def test_ranking_metrics_empty_positive_qrels_report_zero_evaluated() -> None:
    assert evaluate_ranking({"q": ["d"]}, {"q": {"d": 0}}) == {
        "evaluated_queries": 0,
        "qrel_queries": 1,
    }


def test_bm25_and_rrf_return_ranked_unique_documents() -> None:
    corpus = TextCorpus.build(
        [("a", "apple banana fruit"), ("b", "banana fruit"), ("c", "car engine")]
    )
    assert corpus.bm25("apple", top_k=3)[0][0] == "a"
    assert reciprocal_rank_fusion(["a", "b"], ["b", "a"], top_k=2) == ["a", "b"]


def test_cosine_rank_rejects_bad_dimensions() -> None:
    with pytest.raises(ValueError, match="dimensions differ"):
        cosine_rank(["a"], [[0.1]], [0.1, 0.2], top_k=1)


def test_nearest_rank_percentiles_and_empty_input() -> None:
    assert percentile([4, 1, 3, 2], 95) == 4
    assert percentile([], 95) is None
    with pytest.raises(ValueError):
        percentile([1], 0)


def test_ann_candidate_recall_uses_exact_result_set_and_rejects_bad_k() -> None:
    assert candidate_recall(["a", "c"], ["a", "b"], k=2) == pytest.approx(0.5)
    assert candidate_recall([], [], k=5) is None
    with pytest.raises(ValueError):
        candidate_recall([], ["a"], k=0)


def test_qrels_follow_documents_hub_content_hash_dedup_without_losing_unloaded_labels() -> (
    None
):
    qrels, canonical = _canonicalize_qrels(
        {"q": {"duplicate-a": 1, "duplicate-b": 2, "not-loaded": 1}},
        {"duplicate-a": "document-1", "duplicate-b": "document-1"},
    )
    assert canonical == {"document-1": "duplicate-a"}
    assert qrels == {"q": {"duplicate-a": 2, "unloaded:not-loaded": 1}}


def test_report_serializes_aggregate_sections(tmp_path) -> None:
    paths = write_report(
        tmp_path,
        {
            "run_id": "unit",
            "configuration": {"storage": "temporary"},
            "corpus": {"documents_ingested": 1},
            "documents_hub": {},
            "retrieval": {
                "keyword": {
                    "quality": {
                        "ndcg@5": 0.352617,
                        "recall@10": 0.123967,
                        "hit_rate@10": 0.637771,
                    },
                    "trace_backend_counts": {"bm25_backend=fts5": 1},
                },
                "semantic": {
                    "quality": {
                        "ndcg@5": 0.36447,
                        "recall@10": 0.128899,
                        "hit_rate@10": 0.671827,
                    },
                    "trace_backend_counts": {"vector_search_backend=qdrant_edge": 1},
                },
                "hybrid": {
                    "quality": {
                        "ndcg@5": 0.385364,
                        "recall@10": 0.136621,
                        "hit_rate@10": 0.687307,
                    }
                },
            },
            "ann_exact_comparison": {
                "status": "unavailable",
                "queries_compared": 0,
                "ann_recall_at_k": {"10": None},
                "edge_algorithm_counts": {"hnsw_available": 1},
                "unavailable_reason": "not installed",
                "interpretation": "trace only",
            },
            "performance": {
                "cold_start": {
                    "upload_ms": 1.0,
                    "processing_ms": 2.0,
                    "end_to_end_ms": 3.0,
                },
                "first_query_ms": 4.0,
                "query_keyword": {"p50_ms": 2768.45, "p95_ms": 3488.75},
                "query_semantic": {"p50_ms": 2931.72, "p95_ms": 3567.86},
                "query_hybrid": {"p50_ms": 3034.14, "p95_ms": 4093.48},
            },
            "limitations": [],
            "reproduction_command": "python -m benchmarks.run",
            "private_document_body": "must-not-be-emitted-by-the-report-renderer",
        },
    )
    report_json = json.loads(paths[0].read_text(encoding="utf-8"))
    report_md = paths[1].read_text(encoding="utf-8")
    assert "must-not-be-emitted-by-the-report-renderer" not in report_md
    assert "upload 1.0 ms; processing 2.0 ms; total 3.0 ms" in report_md
    assert "first_query_ms | 4.0 |" in report_md
    assert "ANN versus exact KNN" in report_md
    assert "not installed" in report_md
    assert "## At-a-glance retrieval results" in report_md
    assert (
        "| Keyword (FTS5) | 0.3526 | 0.1240 | 0.6378 | 2,768 / 3,489 ms |" in report_md
    )
    assert (
        "| Semantic (Edge HNSW) | 0.3645 | 0.1289 | 0.6718 | 2,932 / 3,568 ms |"
        in report_md
    )
    assert "| Hybrid | 0.3854 | 0.1366 | 0.6873 | 3,034 / 4,093 ms |" in report_md
    assert "private_document_body" not in report_json
    assert "must-not-be-emitted-by-the-report-renderer" not in json.dumps(report_json)
