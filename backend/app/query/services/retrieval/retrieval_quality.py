"""Query retrieval quality helpers: per-document diversity, unindexed title matches, and degraded notices.

Inspired by PipesHub 1.3.0 retrieval quality primitives, adapted for AverQel Query's
tenant-scoped SQLite / PostgreSQL hybrid retrieval without external graph or broker dependencies.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, TypeVar

T = TypeVar("T")

_DEGRADED_REASONS: ContextVar[list[str] | None] = ContextVar(
    "query_search_degraded_reasons",
    default=None,
)


def cut_by_record(
    results: Sequence[T],
    limit: int,
    *,
    record_of: Callable[[T], Hashable | None],
    per_record: int | None = None,
    reserve_share: float = 0.4,
) -> list[T]:
    """Keep up to ``limit`` ranked results while preventing one document from crowding out others.

    Preserves rank order:
    1. Fills ``limit - reserve`` slots in rank order with at most ``per_record`` hits per document.
    2. Reserves up to ``reserve`` slots for the highest-ranked hit of each unrepresented document.
    3. Backfills any remaining slots in original rank order so single-document queries still return
       up to ``limit`` chunks.
    """
    if limit < 1 or len(results) <= limit:
        return list(results)

    resolved_per_record = max(1, per_record if per_record is not None else max(2, limit // 3))
    reserve = min(limit, max(0, int(round(limit * reserve_share))))
    head_limit = max(1, limit - reserve)

    keys: list[Hashable] = [
        key if key is not None else ("unkeyed", index)
        for index, key in enumerate(record_of(item) for item in results)
    ]

    chosen: set[int] = set()
    per_key: dict[Hashable, int] = {}

    def _take(index: int) -> None:
        chosen.add(index)
        key = keys[index]
        per_key[key] = per_key.get(key, 0) + 1

    for index, key in enumerate(keys):
        if len(chosen) >= head_limit:
            break
        if per_key.get(key, 0) < resolved_per_record:
            _take(index)

    for index, key in enumerate(keys):
        if len(chosen) >= limit:
            break
        if key not in per_key:
            _take(index)

    for index in range(len(results)):
        if len(chosen) >= limit:
            break
        if index not in chosen:
            _take(index)

    return [results[index] for index in sorted(chosen)]


@dataclass(frozen=True, slots=True)
class UnindexedTitleMatch:
    """Authorized document whose filename matches the query but has no indexed chunks yet."""

    document_id: str
    filename: str
    status: str
    chunk_count: int


def find_unindexed_title_matches(
    query: str,
    documents: Sequence[Any],
    chunk_counts: dict[Any, int],
    *,
    limit: int = 5,
) -> list[UnindexedTitleMatch]:
    """Find authorized documents with 0 indexed chunks whose filename matches query terms."""
    terms = [term for term in query.casefold().split() if len(term) >= 2]
    scored: list[tuple[int, UnindexedTitleMatch]] = []
    for doc in documents:
        doc_id = getattr(doc, "id", None)
        filename = str(getattr(doc, "filename", "") or "").strip()
        status = str(getattr(doc, "status", "unknown") or "unknown")
        chunks = int(chunk_counts.get(doc_id, 0) or 0)
        if not filename or (chunks > 0 and status == "indexed"):
            continue
        lowered = filename.casefold()
        score = sum(1 for term in terms if term in lowered) if terms else 0
        if terms and score == 0:
            continue
        scored.append(
            (
                score,
                UnindexedTitleMatch(
                    document_id=str(doc_id),
                    filename=filename,
                    status=status,
                    chunk_count=chunks,
                ),
            )
        )
    scored.sort(key=lambda item: (-item[0], item[1].filename.casefold()))
    return [item[1] for item in scored[:limit]]


def format_unindexed_title_notice(matches: Sequence[UnindexedTitleMatch]) -> str:
    """Format a concise notice for unindexed documents matching the query by filename."""
    if not matches:
        return ""
    lines = [
        "Note: Found matching authorized document(s) whose text is not indexed yet (0 searchable chunks):"
    ]
    for match in matches:
        lines.append(
            f"- {match.filename} (document_id={match.document_id}, status={match.status}, chunks={match.chunk_count})"
        )
    return "\n".join(lines)


@contextmanager
def track_degraded_search() -> Iterator[None]:
    """Scope degraded-search tracking to a single Query execution or stream."""
    token = _DEGRADED_REASONS.set([])
    try:
        yield
    finally:
        _DEGRADED_REASONS.reset(token)


def note_degraded_search(reason: str) -> None:
    """Record a partial/fallback search reason for the active Query request."""
    reasons = _DEGRADED_REASONS.get()
    if reasons is not None and reason and reason not in reasons:
        reasons.append(reason)


def get_degraded_search_reasons() -> list[str]:
    """Return unique degraded-search reasons recorded in the active Query request."""
    return list(_DEGRADED_REASONS.get() or [])
