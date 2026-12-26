"""Effort guidance and progress guards for Query's adaptive investigation."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from app.query.services.retrieval.query_classifier import QueryType


@dataclass(frozen=True, slots=True)
class QueryEffortProfile:
    """Effort guidance for one Query investigation.

    These values guide retrieval breadth and context compaction. They are not
    per-profile ceilings on planner rounds, tool calls, parallel searches, or
    child researchers. Provider context-window and application safety limits
    remain authoritative.
    """

    profile: str
    initial_depth: str
    maximum_profile: str
    context_token_budget: int
    effort_instruction: str


@dataclass(slots=True)
class QueryRunState:
    """Shared effort and deadline context for the lead planner and its children."""

    effort_profile: QueryEffortProfile
    started_at: float = field(default_factory=time.monotonic)


class QueryProgressGuard:
    """Stop repeated work and enforce a profile-independent request safety deadline."""

    def __init__(
        self,
        no_progress_round_limit: int = 3,
        maximum_runtime_seconds: float = 900.0,
        started_at: float | None = None,
    ) -> None:
        self.no_progress_round_limit = max(1, no_progress_round_limit)
        self.consecutive_no_progress_rounds = 0
        self.maximum_runtime_seconds = max(1.0, maximum_runtime_seconds)
        self.started_at = started_at if started_at is not None else time.monotonic()
        self.stop_reason: str | None = None

    @property
    def deadline_reached(self) -> bool:
        return time.monotonic() - self.started_at >= self.maximum_runtime_seconds

    def observe(self, *, before: tuple[object, ...], after: tuple[object, ...]) -> bool:
        """Return true when another planner round would repeat non-progressing work."""
        if before == after:
            self.consecutive_no_progress_rounds += 1
        else:
            self.consecutive_no_progress_rounds = 0
        if self.consecutive_no_progress_rounds >= self.no_progress_round_limit:
            self.stop_reason = "no_progress"
            return True
        if self.deadline_reached:
            self.stop_reason = "request_deadline"
            return True
        return False


_EFFORT_PROFILES: dict[str, QueryEffortProfile] = {
    "quick": QueryEffortProfile(
        "quick",
        "quick",
        "ultra",
        8_000,
        "Prefer the shortest evidence path that fully answers the request. Stop as soon as the evidence plan is audited and supported.",
    ),
    "standard": QueryEffortProfile(
        "standard",
        "standard",
        "ultra",
        16_000,
        "Use balanced investigation. Cover every planned task and audit claims; deepen or delegate when the evidence requires it.",
    ),
    "adaptive": QueryEffortProfile(
        "adaptive",
        "standard",
        "ultra",
        24_000,
        "Adapt effort to uncertainty and task complexity. Start with standard retrieval breadth, then deepen, parallelize, or delegate when useful.",
    ),
    "deep": QueryEffortProfile(
        "deep",
        "deep",
        "ultra",
        32_000,
        "Investigate each task carefully, compare independent evidence, check material claims, and continue until the audit is complete or evidence gaps are clear.",
    ),
    "ultra": QueryEffortProfile(
        "ultra",
        "ultra",
        "ultra",
        64_000,
        "Use the most thorough available investigation: decompose all requested parts, pursue distinct evidence paths, use independent researchers where useful, and audit every material claim before stopping.",
    ),
}


def resolve_effort_profile(
    depth: str,
    query_type: QueryType,
) -> QueryEffortProfile:
    """Resolve an effort profile; intent classification does not cap effort."""

    del query_type  # Intent remains an answer-style hint, not an effort oracle.
    normalized = (depth or "adaptive").strip().lower()
    return _EFFORT_PROFILES.get(normalized, _EFFORT_PROFILES["standard"])
