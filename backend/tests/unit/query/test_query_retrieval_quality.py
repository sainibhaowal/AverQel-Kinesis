from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.query.services.retrieval.retrieval_quality import (
    cut_by_record,
    find_unindexed_title_matches,
    format_unindexed_title_notice,
    get_degraded_search_reasons,
    note_degraded_search,
    track_degraded_search,
)
from app.query.services.retrieval.retrieval_service import RetrievalService, RetrievedChunkRow

pytestmark = pytest.mark.unit_no_db


def _chunk(doc_id: uuid.UUID, idx: int, score: float) -> RetrievedChunkRow:
    return RetrievedChunkRow(
        document_id=doc_id,
        chunk_id=uuid.uuid4(),
        filename=f"{doc_id}.pdf",
        content=f"chunk {idx}",
        similarity_score=score,
        source_type="text",
        chunk_index=idx,
    )


def test_cut_by_record_diversifies_across_documents() -> None:
    doc_a = uuid.uuid4()
    doc_b = uuid.uuid4()
    doc_c = uuid.uuid4()
    # Doc A dominates the top 5 ranks; Doc B and Doc C appear right after.
    ranked = [
        _chunk(doc_a, 1, 0.99),
        _chunk(doc_a, 2, 0.98),
        _chunk(doc_a, 3, 0.97),
        _chunk(doc_a, 4, 0.96),
        _chunk(doc_a, 5, 0.95),
        _chunk(doc_b, 1, 0.90),
        _chunk(doc_c, 1, 0.89),
    ]

    selected = cut_by_record(ranked, limit=5, record_of=lambda row: row.document_id, per_record=2)

    assert len(selected) == 5
    selected_docs = {row.document_id for row in selected}
    assert selected_docs == {doc_a, doc_b, doc_c}


def test_cut_by_record_backfills_single_document_up_to_limit() -> None:
    doc_a = uuid.uuid4()
    ranked = [_chunk(doc_a, idx, 1.0 - idx * 0.01) for idx in range(6)]

    selected = cut_by_record(ranked, limit=5, record_of=lambda row: row.document_id, per_record=2)

    assert len(selected) == 5
    assert [row.chunk_index for row in selected] == [0, 1, 2, 3, 4]


def test_rrf_combine_applies_per_document_diversity() -> None:
    doc_a = uuid.uuid4()
    doc_b = uuid.uuid4()
    vector_rows = [
        _chunk(doc_a, 1, 0.99),
        _chunk(doc_a, 2, 0.98),
        _chunk(doc_a, 3, 0.97),
        _chunk(doc_a, 4, 0.96),
        _chunk(doc_b, 1, 0.80),
    ]
    keyword_rows = [
        _chunk(doc_a, 5, 0.95),
        _chunk(doc_b, 2, 0.79),
    ]

    service = RetrievalService.__new__(RetrievalService)
    fused = service._rrf_combine(vector_rows, keyword_rows, top_k=4)

    assert len(fused) == 4
    assert {row.document_id for row in fused} == {doc_a, doc_b}


def test_find_unindexed_title_matches_only_surfaces_unindexed_matching_files() -> None:
    doc_unindexed = SimpleNamespace(
        id=uuid.uuid4(),
        filename="Q4_Financial_Audit.pdf",
        status="pending",
    )
    doc_indexed = SimpleNamespace(
        id=uuid.uuid4(),
        filename="Q4_Financial_Summary.pdf",
        status="indexed",
    )
    doc_unrelated = SimpleNamespace(
        id=uuid.uuid4(),
        filename="Employee_Handbook.md",
        status="failed",
    )

    matches = find_unindexed_title_matches(
        "financial audit",
        [doc_unindexed, doc_indexed, doc_unrelated],
        {doc_unindexed.id: 0, doc_indexed.id: 12, doc_unrelated.id: 0},
    )

    assert len(matches) == 1
    assert matches[0].filename == "Q4_Financial_Audit.pdf"
    notice = format_unindexed_title_notice(matches)
    assert "Q4_Financial_Audit.pdf" in notice
    assert "status=pending" in notice


def test_track_degraded_search_isolates_and_deduplicates_reasons() -> None:
    assert get_degraded_search_reasons() == []
    with track_degraded_search():
        note_degraded_search("reranker:timeout")
        note_degraded_search("reranker:timeout")
        note_degraded_search("vector_fallback")
        assert get_degraded_search_reasons() == ["reranker:timeout", "vector_fallback"]
    assert get_degraded_search_reasons() == []
