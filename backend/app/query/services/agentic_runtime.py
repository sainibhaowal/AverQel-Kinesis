"""Query-owned budgets and run state for adaptive, tool-driven retrieval."""

from __future__ import annotations

from dataclasses import dataclass
from threading import Lock

from app.query.services.query_classifier import QueryType


@dataclass(frozen=True, slots=True)
class QueryInvestigationBudget:
    """Hard limits for one Query investigation.

    Token counts are context estimates used to bound Query's own planning
    history. Provider-specific context-window limits remain authoritative.
    """

    profile: str
    max_rounds: int
    max_tool_calls: int
    max_parallel_calls: int
    max_subagents: int
    context_token_budget: int


class QueryRunBudget:
    """Thread-safe per-request tool-call counter shared by lead and child agents."""

    def __init__(self, budget: QueryInvestigationBudget) -> None:
        self.budget = budget
        self._tool_calls_used = 0
        self._lock = Lock()

    @property
    def tool_calls_remaining(self) -> int:
        with self._lock:
            return max(0, self.budget.max_tool_calls - self._tool_calls_used)

    def consume_tool_call(self) -> bool:
        with self._lock:
            if self._tool_calls_used >= self.budget.max_tool_calls:
                return False
            self._tool_calls_used += 1
            return True


_BUDGETS: dict[str, QueryInvestigationBudget] = {
    "quick": QueryInvestigationBudget("quick", 2, 8, 2, 1, 8_000),
    "standard": QueryInvestigationBudget("standard", 4, 12, 3, 2, 16_000),
    "deep": QueryInvestigationBudget("deep", 12, 32, 4, 3, 32_000),
    "ultra": QueryInvestigationBudget("ultra", 20, 50, 5, 4, 64_000),
}


def resolve_investigation_budget(
    depth: str,
    query_type: QueryType,
) -> QueryInvestigationBudget:
    """Select an investigation budget without allowing the model to raise limits."""

    normalized = (depth or "adaptive").strip().lower()
    if normalized == "adaptive":
        normalized = (
            "deep"
            if query_type
            in {
                QueryType.COMPARISON,
                QueryType.SUMMARIZATION,
                QueryType.EXPLORATORY,
                QueryType.VERIFICATION,
                QueryType.SYNTHESIS,
            }
            else "standard"
        )
    return _BUDGETS.get(normalized, _BUDGETS["standard"])
