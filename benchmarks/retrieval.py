"""Small-corpus BM25 and rank fusion used by the benchmark harness."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

_TOKEN = re.compile(r"[\w]+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    return [token.casefold() for token in _TOKEN.findall(text)]


@dataclass(slots=True)
class TextCorpus:
    ids: list[str]
    texts: list[str]
    tokens: list[list[str]]

    @classmethod
    def build(cls, rows: Sequence[tuple[str, str]]) -> TextCorpus:
        return cls(
            [row[0] for row in rows],
            [row[1] for row in rows],
            [tokenize(row[1]) for row in rows],
        )

    def bm25(self, query: str, *, top_k: int) -> list[tuple[str, float]]:
        if not self.ids or top_k <= 0:
            return []
        qtokens = tokenize(query)
        if not qtokens:
            return []
        n = len(self.tokens)
        lengths = [len(tokens) for tokens in self.tokens]
        average_length = sum(lengths) / max(n, 1)
        document_frequency: Counter[str] = Counter()
        term_counts = [Counter(tokens) for tokens in self.tokens]
        for counts in term_counts:
            document_frequency.update(counts.keys())
        scored: list[tuple[str, float]] = []
        for index, counts in enumerate(term_counts):
            score = 0.0
            for term in qtokens:
                frequency = counts.get(term, 0)
                if not frequency:
                    continue
                df = document_frequency[term]
                inverse = math.log1p((n - df + 0.5) / (df + 0.5))
                denominator = frequency + 1.2 * (
                    0.25 + 0.75 * lengths[index] / max(average_length, 1)
                )
                score += inverse * frequency * 2.2 / denominator
            if score:
                scored.append((self.ids[index], score))
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[:top_k]


def cosine_rank(
    ids: Sequence[str],
    vectors: Sequence[Sequence[float]],
    query_vector: Sequence[float],
    *,
    top_k: int,
) -> list[tuple[str, float]]:
    if len(ids) != len(vectors):
        raise ValueError("ids and vectors length mismatch")
    if top_k <= 0:
        return []
    if not query_vector:
        return []
    qnorm = math.sqrt(sum(float(value) ** 2 for value in query_vector))
    if qnorm == 0:
        return []
    scored: list[tuple[str, float]] = []
    for doc_id, vector in zip(ids, vectors, strict=True):
        if len(vector) != len(query_vector):
            raise ValueError("query and document embedding dimensions differ")
        vnorm = math.sqrt(sum(float(value) ** 2 for value in vector))
        if vnorm == 0:
            score = 0.0
        else:
            score = sum(
                float(a) * float(b) for a, b in zip(vector, query_vector, strict=True)
            ) / (vnorm * qnorm)
        scored.append((doc_id, score))
    scored.sort(key=lambda item: (-item[1], item[0]))
    return scored[:top_k]


def reciprocal_rank_fusion(
    *rankings: Sequence[str], top_k: int, rrf_k: int = 60
) -> list[str]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (rrf_k + rank)
    return sorted(scores, key=lambda doc_id: (-scores[doc_id], doc_id))[:top_k]
