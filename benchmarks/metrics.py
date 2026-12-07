"""Ranking metrics with explicit qrels denominators."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence


def evaluate_ranking(
    rankings: Mapping[str, Sequence[str]],
    qrels: Mapping[str, Mapping[str, int]],
    *,
    k_values: Sequence[int] = (5, 10, 20),
) -> dict[str, float | int]:
    """Compute macro ranking metrics over queries with at least one judged positive.

    Unjudged documents are treated as nonrelevant for ranking metrics. Recall
    denominators include all positive qrels for each evaluated query.
    """
    evaluated = [
        qid for qid, labels in qrels.items() if any(int(v) > 0 for v in labels.values())
    ]
    if not evaluated:
        return {"evaluated_queries": 0, "qrel_queries": len(qrels)}

    output: dict[str, float | int] = {
        "evaluated_queries": len(evaluated),
        "qrel_queries": len(qrels),
    }
    for k in k_values:
        if k <= 0:
            raise ValueError("k values must be positive")
        ndcgs: list[float] = []
        recalls: list[float] = []
        precisions: list[float] = []
        reciprocal_ranks: list[float] = []
        hit_rates: list[float] = []
        for qid in evaluated:
            relevant = {
                docid: int(score)
                for docid, score in qrels[qid].items()
                if int(score) > 0
            }
            ranked = list(rankings.get(qid, ()))
            top = ranked[:k]
            gains = [relevant.get(docid, 0) for docid in top]
            dcg = sum(
                (2**gain - 1) / math.log2(pos + 2) for pos, gain in enumerate(gains)
            )
            ideal = sorted(relevant.values(), reverse=True)[:k]
            idcg = sum(
                (2**gain - 1) / math.log2(pos + 2) for pos, gain in enumerate(ideal)
            )
            ndcgs.append(dcg / idcg if idcg else 0.0)
            found = sum(1 for docid in top if docid in relevant)
            recalls.append(found / len(relevant))
            precisions.append(found / k)
            hit_rates.append(float(found > 0))
            reciprocal_ranks.append(
                next(
                    (
                        1.0 / (pos + 1)
                        for pos, docid in enumerate(ranked)
                        if docid in relevant
                    ),
                    0.0,
                )
            )
        output[f"ndcg@{k}"] = sum(ndcgs) / len(ndcgs)
        output[f"recall@{k}"] = sum(recalls) / len(recalls)
        output[f"precision@{k}"] = sum(precisions) / len(precisions)
        output[f"hit_rate@{k}"] = sum(hit_rates) / len(hit_rates)
        output[f"mrr@{k}"] = sum(reciprocal_ranks) / len(reciprocal_ranks)
    return output


def percentile(values: Sequence[float], percentile_value: float) -> float | None:
    """Nearest-rank percentile, deterministic for a single-user run."""
    if not values:
        return None
    if not 0 < percentile_value <= 100:
        raise ValueError("percentile must be in (0, 100]")
    ordered = sorted(float(value) for value in values)
    index = max(0, math.ceil(percentile_value / 100 * len(ordered)) - 1)
    return ordered[index]


def candidate_recall(
    approximate_ids: Sequence[str], exact_ids: Sequence[str], *, k: int
) -> float | None:
    """Measure ANN candidate recall against an exact top-k result set."""
    if k <= 0:
        raise ValueError("k must be positive")
    exact = set(exact_ids[:k])
    if not exact:
        return None
    return len(exact.intersection(approximate_ids[:k])) / len(exact)
