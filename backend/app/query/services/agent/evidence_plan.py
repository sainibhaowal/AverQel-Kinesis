"""Validated per-turn evidence plans and source-quote audits for Query."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

from app.query.services.retrieval.retrieval_service import RetrievedChunk

_TASK_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}$")
_AUDIT_TOOL_RESULT_BUDGET_CHARS = 64_000


def _normalized_text(value: str) -> str:
    return " ".join(value.split())


_SEARCH_STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "did",
        "do",
        "does",
        "for",
        "from",
        "how",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "the",
        "to",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
    }
)


def near_duplicate_search(left: str, right: str) -> bool:
    """Return true for conservative lexical paraphrases, not broad topic overlap."""
    left_normalized = re.sub(r"[^\w]+", " ", left.casefold()).strip()
    right_normalized = re.sub(r"[^\w]+", " ", right.casefold()).strip()
    if not left_normalized or not right_normalized:
        return False
    if left_normalized == right_normalized:
        return True
    if min(len(left_normalized), len(right_normalized)) < 18:
        return False
    left_tokens = {token for token in left_normalized.split() if token not in _SEARCH_STOP_WORDS}
    right_tokens = {token for token in right_normalized.split() if token not in _SEARCH_STOP_WORDS}
    if min(len(left_tokens), len(right_tokens)) < 3:
        return False
    overlap = len(left_tokens & right_tokens) / max(1, len(left_tokens | right_tokens))
    return (
        overlap >= 0.9 or SequenceMatcher(None, left_normalized, right_normalized).ratio() >= 0.93
    )


@dataclass(frozen=True, slots=True)
class EvidencePlanItem:
    task_id: str
    question: str
    evidence_target: str


class QueryEvidencePlan:
    """One request's model-authored plan and validated evidence coverage.

    Query validates plan shape, task coverage, current-turn chunk ownership, and
    verbatim quote presence. The model still judges semantic entailment; this
    class deliberately does not claim that a quote logically proves a claim.
    """

    def __init__(self) -> None:
        self.items: tuple[EvidencePlanItem, ...] = ()
        self.audit: dict[str, dict[str, Any]] = {}
        self.audit_complete = False
        self.audit_error: str | None = None
        self.source = "model"
        self.tool_results: dict[str, str] = {}
        self.audit_attempt_count = 0

    @property
    def is_planned(self) -> bool:
        return bool(self.items)

    def has_task(self, task_id: Any) -> bool:
        return isinstance(task_id, str) and any(item.task_id == task_id for item in self.items)

    def create(self, arguments: dict[str, Any]) -> str:
        if self.items:
            return "Plan rejected: an evidence plan already exists for this turn."
        raw_items = arguments.get("items")
        if not isinstance(raw_items, list) or not raw_items:
            return "Plan rejected: provide at least one evidence task."

        items: list[EvidencePlanItem] = []
        seen_ids: set[str] = set()
        seen_questions: set[str] = set()
        for raw in raw_items:
            if not isinstance(raw, dict):
                return "Plan rejected: every task must be an object."
            task_id = raw.get("task_id")
            question = raw.get("question")
            target = raw.get("evidence_target", "")
            if (
                not isinstance(task_id, str)
                or not _TASK_ID.fullmatch(task_id)
                or not isinstance(question, str)
                or not question.strip()
                or len(question) > 500
                or not isinstance(target, str)
                or len(target) > 300
            ):
                return "Plan rejected: invalid task ID, question, or evidence target."
            question = _normalized_text(question)
            normalized_question = question.casefold()
            if task_id in seen_ids or normalized_question in seen_questions:
                return "Plan rejected: task IDs and task questions must be unique."
            seen_ids.add(task_id)
            seen_questions.add(normalized_question)
            items.append(
                EvidencePlanItem(
                    task_id=task_id,
                    question=question,
                    evidence_target=_normalized_text(target),
                )
            )

        self.items = tuple(items)
        self.audit = {}
        self.audit_complete = False
        self.audit_error = None
        self.audit_attempt_count = 0
        self.source = "model"
        return f"Evidence plan recorded with {len(self.items)} distinct task(s)."

    def ensure_fallback(self, question: str) -> None:
        """Keep a minimum structured task when a model omits the plan tool."""
        if self.items:
            return
        self.items = (
            EvidencePlanItem(
                task_id="user_question",
                question=_normalized_text(question)[:500] or "Answer the user question",
                evidence_target="Answer every explicit part; cite source passages or state what is missing.",
            ),
        )
        self.source = "server_fallback"

    def invalidate(self) -> None:
        """Require a fresh audit whenever the evidence set changes."""
        if self.audit_complete:
            self.audit_complete = False
            self.audit_error = "evidence_changed_after_audit"

    def record_tool_result(self, tool_call_id: str, tool_name: str, result: str) -> None:
        """Record bounded current-turn non-chunk evidence for inventory/table tools."""
        if (
            tool_call_id
            and tool_name not in {"create_evidence_plan", "audit_evidence_plan"}
            and result
            and tool_call_id not in self.tool_results
        ):
            remaining = _AUDIT_TOOL_RESULT_BUDGET_CHARS - sum(
                len(value) for value in self.tool_results.values()
            )
            if remaining > 0:
                self.tool_results[tool_call_id] = result[: min(18_000, remaining)]

    def complete(self, arguments: dict[str, Any], chunks: list[RetrievedChunk]) -> str:
        self.audit_attempt_count += 1
        self.audit_complete = False
        self.audit_error = None
        if not self.items:
            self.audit_error = "No evidence plan exists. Call create_evidence_plan first."
            return self.audit_error
        raw_assessments = arguments.get("items")
        if not isinstance(raw_assessments, list) or len(raw_assessments) != len(self.items):
            return self._reject("assess every planned task exactly once")

        allowed = {str(chunk.chunk_id): chunk for chunk in chunks}
        planned_ids = {item.task_id for item in self.items}
        staged: dict[str, dict[str, Any]] = {}
        for raw in raw_assessments:
            if not isinstance(raw, dict):
                return self._reject("every assessment must be an object")
            task_id = raw.get("task_id")
            status = raw.get("status")
            reason = raw.get("reason", "")
            raw_claims = raw.get("claims", [])
            if (
                not isinstance(task_id, str)
                or task_id not in planned_ids
                or task_id in staged
                or status not in {"supported", "partial", "not_found"}
                or not isinstance(reason, str)
                or len(reason) > 500
                or not isinstance(raw_claims, list)
            ):
                return self._reject("invalid, duplicate, or unknown task assessment")

            verified_claims: list[dict[str, Any]] = []
            for raw_claim in raw_claims:
                if not isinstance(raw_claim, dict):
                    return self._reject("each material claim must be an object")
                claim = raw_claim.get("claim")
                claim_status = raw_claim.get("status")
                claim_reason = raw_claim.get("reason", "")
                evidence = raw_claim.get("evidence", [])
                if (
                    not isinstance(claim, str)
                    or not claim.strip()
                    or len(claim) > 500
                    or claim_status not in {"supported", "partial", "unsupported"}
                    or not isinstance(claim_reason, str)
                    or len(claim_reason) > 300
                    or not isinstance(evidence, list)
                ):
                    return self._reject(f"task {task_id} has an invalid claim audit")

                verified_evidence: list[dict[str, str]] = []
                for citation in evidence:
                    if not isinstance(citation, dict):
                        return self._reject("evidence must contain chunk_id and exact quote")
                    chunk_id = citation.get("chunk_id")
                    tool_call_id = citation.get("tool_call_id")
                    quote = citation.get("quote")
                    chunk_source_id = chunk_id if isinstance(chunk_id, str) and chunk_id else None
                    tool_result_source_id = (
                        tool_call_id if isinstance(tool_call_id, str) and tool_call_id else None
                    )
                    if (
                        (chunk_source_id is None) == (tool_result_source_id is None)
                        or not isinstance(quote, str)
                        or not quote.strip()
                        or len(quote) > 500
                    ):
                        return self._reject(
                            f"task {task_id} evidence must identify one current-turn source and a short quote"
                        )
                    if chunk_source_id is not None:
                        source_chunk = allowed.get(chunk_source_id)
                        source_text = source_chunk.content if source_chunk is not None else ""
                    else:
                        source_text = self.tool_results.get(tool_result_source_id or "", "")
                    if not source_text or _normalized_text(quote) not in _normalized_text(
                        source_text
                    ):
                        return self._reject(
                            f"task {task_id} has a missing, out-of-turn, or non-verbatim evidence quote"
                        )
                    verified_evidence.append(
                        {
                            "source": "chunk" if chunk_source_id is not None else "tool_result",
                            "source_id": chunk_source_id or tool_result_source_id or "",
                            "quote": quote.strip(),
                        }
                    )

                if claim_status in {"supported", "partial"} and not verified_evidence:
                    return self._reject(f"claim in task {task_id} needs a quote-verified passage")
                if claim_status == "unsupported" and verified_evidence:
                    return self._reject(f"unsupported claim in task {task_id} cannot cite support")
                if claim_status != "supported" and not claim_reason.strip():
                    return self._reject(f"non-supported claim in task {task_id} needs a reason")
                verified_claims.append(
                    {
                        "claim": _normalized_text(claim),
                        "status": claim_status,
                        "reason": _normalized_text(claim_reason),
                        "evidence": verified_evidence,
                    }
                )

            if status in {"supported", "partial"} and not verified_claims:
                return self._reject(f"task {task_id} needs at least one material claim assessment")
            if status == "supported" and any(
                claim["status"] != "supported" for claim in verified_claims
            ):
                return self._reject(
                    f"task {task_id} cannot be supported with a non-supported claim"
                )
            if status == "partial" and all(
                claim["status"] == "supported" for claim in verified_claims
            ):
                return self._reject(
                    f"task {task_id} is partial but every claim is marked supported"
                )
            if status == "not_found" and verified_claims:
                return self._reject(f"task {task_id} cannot be not_found while listing claims")
            if status == "not_found" and not reason.strip():
                return self._reject(f"task {task_id} needs a reason when evidence was not found")
            staged[task_id] = {
                "status": status,
                "reason": _normalized_text(reason),
                "claims": verified_claims,
            }

        if set(staged) != planned_ids:
            return self._reject("audit must account for every planned task")
        self.audit = staged
        self.audit_complete = True
        self.audit_error = None
        supported = sum(item["status"] == "supported" for item in staged.values())
        partial = sum(item["status"] == "partial" for item in staged.values())
        missing = sum(item["status"] == "not_found" for item in staged.values())
        claim_count = sum(len(item["claims"]) for item in staged.values())
        return (
            f"Plan audit complete: {supported} supported, {partial} partial, "
            f"{missing} not found across {claim_count} material claim(s). Chunk IDs and "
            "exact quote presence for current-turn chunks/tool results were checked; "
            "semantic entailment remains the model's assessment."
        )

    def _reject(self, message: str) -> str:
        self.audit_complete = False
        self.audit_error = message
        return f"{message}. Correct the audit before finalizing."

    def synthesis_directive(self) -> str:
        if not self.items:
            return "No structured evidence plan was recorded; avoid implying complete coverage."
        if not self.audit_complete:
            fallback_note = (
                "A server fallback single-task checklist was used because the planner did not create "
                "a structured plan. "
                if self.source == "server_fallback"
                else ""
            )
            return fallback_note + (
                "The evidence-plan audit did not complete successfully. Give only clearly supported "
                "information, say that coverage could not be fully checked, and do not claim that "
                "all parts are answered."
            )
        outcomes = []
        for item in self.items:
            audit = self.audit.get(item.task_id, {})
            outcomes.append(
                f"{item.task_id} ({audit.get('status', 'unresolved')}): {item.question}"
            )
        fallback_note = (
            "The planner omitted its structured decomposition, so Query used a server fallback "
            "single-task checklist; do not imply that compound-question coverage was exhaustively planned.\n"
            if self.source == "server_fallback"
            else ""
        )
        return fallback_note + (
            "Evidence-plan outcomes (include unresolved/partial limits in the answer):\n- "
            + "\n- ".join(outcomes)
            + "\nThe audit confirmed source IDs and exact quote presence only; do not describe it as an independent entailment proof."
        )
