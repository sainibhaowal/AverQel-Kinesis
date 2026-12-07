"""Pinned Hugging Face streaming loaders for BEIR-format evaluation sets."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

DATASETS = {
    "nfcorpus": {
        "corpus": "BeIR/nfcorpus",
        "qrels": "BeIR/nfcorpus-qrels",
        "corpus_revision": "b5026a0e96e8a7ac4f95f482a596389289d46269",
        "qrels_revision": "a451b3b26d3ae1358f259c1a3a4dd61fcea35a65",
        "license": "CC-BY-SA-4.0",
        "corpus_split": "corpus",
        "query_split": "queries",
        "qrels_split": "test",
    },
    "nq": {
        "corpus": "BeIR/nq",
        "qrels": "BeIR/nq-qrels",
        "corpus_revision": "b7253e6c379163d024ddb1d6948152a91a2e3b46",
        "qrels_revision": "519acd4e48bb3e5da22b2b888ce36c614f4f2bc9",
        "license": "CC-BY-SA-4.0",
        "corpus_split": "corpus",
        "query_split": "queries",
        "qrels_split": "test",
    },
}


@dataclass(slots=True, frozen=True)
class BeirData:
    documents: Iterator[dict[str, Any]]
    queries: dict[str, str]
    qrels: dict[str, dict[str, int]]
    manifest: dict[str, str]


def load_beir_streaming(name: str, *, max_queries: int | None = None) -> BeirData:
    """Stream a pinned corpus and load the comparatively small test query/qrel sets."""
    if name not in DATASETS:
        raise ValueError(
            f"Unsupported corpus {name!r}; choose from {', '.join(DATASETS)}"
        )
    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise RuntimeError(
            "Install benchmarks/requirements.txt to stream Hugging Face datasets"
        ) from exc

    spec = DATASETS[name]
    docs = load_dataset(
        spec["corpus"],
        "corpus",
        split=spec["corpus_split"],
        revision=spec["corpus_revision"],
        streaming=True,
    )
    qrels: dict[str, dict[str, int]] = {}
    qrel_rows = load_dataset(
        spec["qrels"],
        "default",
        split=spec["qrels_split"],
        revision=spec["qrels_revision"],
        streaming=True,
    )
    for row in qrel_rows:
        qid = str(row.get("query-id", row.get("query_id", "")))
        docid = str(row.get("corpus-id", row.get("corpus_id", "")))
        if qid and docid:
            qrels.setdefault(qid, {})[docid] = int(row.get("score", 0))

    # BEIR stores all query strings in a `queries` split; the evaluation split
    # comes from qrels. Filter by those qrel IDs before applying a query cap.
    query_rows = load_dataset(
        spec["corpus"],
        "queries",
        split=spec["query_split"],
        revision=spec["corpus_revision"],
        streaming=True,
    )
    queries: dict[str, str] = {}
    qrel_query_ids = set(qrels)
    for row in query_rows:
        qid = str(row.get("_id", row.get("id", "")))
        text = str(row.get("text", row.get("query", ""))).strip()
        if qid in qrel_query_ids and text:
            queries[qid] = text
            if max_queries is not None and len(queries) >= max_queries:
                break

    qrels = {qid: labels for qid, labels in qrels.items() if qid in queries}

    return BeirData(
        documents=iter(docs),
        queries=queries,
        qrels=qrels,
        manifest={
            "dataset": spec["corpus"],
            "qrels_dataset": spec["qrels"],
            "corpus_revision": spec["corpus_revision"],
            "qrels_revision": spec["qrels_revision"],
            "license": spec["license"],
            "streaming": "true",
            "split": "test",
        },
    )
