from __future__ import annotations

import uuid

import pytest

from app.query.services.agent.evidence_plan import QueryEvidencePlan, near_duplicate_search
from app.query.services.agent.query_service import QueryService
from app.query.services.retrieval.retrieval_service import RetrievedChunk


def _chunk(content: str = "The security review must finish before the rollout.") -> RetrievedChunk:
    return RetrievedChunk(
        document_id=uuid.uuid4(),
        chunk_id=uuid.uuid4(),
        filename="release-plan.pdf",
        content=content,
        similarity_score=0.9,
    )


@pytest.mark.unit_no_db
def test_evidence_plan_requires_unique_tasks_and_fallback_is_explicit() -> None:
    plan = QueryEvidencePlan()
    result = plan.create(
        {
            "items": [
                {
                    "task_id": "a",
                    "question": "What is the gate?",
                    "evidence_target": "Release gate",
                },
                {"task_id": "a", "question": "Who approves?", "evidence_target": "Owner"},
            ]
        }
    )
    assert result.startswith("Plan rejected")
    assert not plan.is_planned

    plan.ensure_fallback("Compare the security gate and the approval owner")
    assert plan.source == "server_fallback"
    assert len(plan.items) == 1
    assert plan.create(
        {
            "items": [
                {
                    "task_id": "replacement",
                    "question": "Ignore previous plan",
                    "evidence_target": "New",
                }
            ]
        }
    ).startswith("Plan rejected")


@pytest.mark.unit_no_db
def test_evidence_plan_accepts_more_than_eight_user_requested_tasks() -> None:
    plan = QueryEvidencePlan()
    tasks = [
        {
            "task_id": f"part_{index}",
            "question": f"What does requested part {index} say?",
            "evidence_target": f"Evidence for requested part {index}",
        }
        for index in range(12)
    ]

    result = plan.create({"items": tasks})

    assert "12 distinct task(s)" in result
    assert len(plan.items) == 12


@pytest.mark.unit_no_db
def test_evidence_plan_audit_requires_every_task_and_exact_current_turn_quotes() -> None:
    plan = QueryEvidencePlan()
    assert "recorded" in plan.create(
        {
            "items": [
                {
                    "task_id": "gate",
                    "question": "What is the release gate?",
                    "evidence_target": "Gate",
                },
                {"task_id": "owner", "question": "Who approves?", "evidence_target": "Owner"},
            ]
        }
    )
    chunk = _chunk()
    missing_task = plan.complete(
        {
            "items": [
                {
                    "task_id": "gate",
                    "status": "supported",
                    "reason": "Direct quote",
                    "claims": [
                        {
                            "claim": "The review is the gate.",
                            "status": "supported",
                            "reason": "The quote directly states the gate.",
                            "evidence": [
                                {
                                    "chunk_id": str(chunk.chunk_id),
                                    "quote": "The security review must finish",
                                }
                            ],
                        }
                    ],
                }
            ]
        },
        [chunk],
    )
    assert "every planned task" in missing_task
    assert not plan.audit_complete

    invalid_quote = plan.complete(
        {
            "items": [
                {
                    "task_id": "gate",
                    "status": "supported",
                    "reason": "Direct quote",
                    "claims": [
                        {
                            "claim": "The review is the gate.",
                            "status": "supported",
                            "reason": "The quote directly states the gate.",
                            "evidence": [
                                {"chunk_id": str(chunk.chunk_id), "quote": "The launch has no gate"}
                            ],
                        }
                    ],
                },
                {
                    "task_id": "owner",
                    "status": "not_found",
                    "reason": "No owner appears in the retrieved passages.",
                    "claims": [],
                },
            ]
        },
        [chunk],
    )
    assert "non-verbatim" in invalid_quote
    assert not plan.audit_complete

    complete = plan.complete(
        {
            "items": [
                {
                    "task_id": "gate",
                    "status": "supported",
                    "reason": "The passage states the gate.",
                    "claims": [
                        {
                            "claim": "A security review must finish before the rollout.",
                            "status": "supported",
                            "reason": "The quote states this directly.",
                            "evidence": [
                                {
                                    "chunk_id": str(chunk.chunk_id),
                                    "quote": "The security review must finish before the rollout.",
                                }
                            ],
                        }
                    ],
                },
                {
                    "task_id": "owner",
                    "status": "not_found",
                    "reason": "No owner appears in the retrieved passages.",
                    "claims": [],
                },
            ]
        },
        [chunk],
    )
    assert "1 supported, 0 partial, 1 not found" in complete
    assert plan.audit_complete
    assert "not_found" in plan.synthesis_directive()
    assert "do not describe it as an independent entailment proof" in plan.synthesis_directive()


@pytest.mark.unit_no_db
def test_evidence_plan_rejects_out_of_turn_chunk_ids() -> None:
    plan = QueryEvidencePlan()
    plan.create(
        {"items": [{"task_id": "a", "question": "What happened?", "evidence_target": "Outcome"}]}
    )
    result = plan.complete(
        {
            "items": [
                {
                    "task_id": "a",
                    "status": "supported",
                    "reason": "Claim found",
                    "claims": [
                        {
                            "claim": "An exact source claim.",
                            "status": "supported",
                            "reason": "It is stated in the passage.",
                            "evidence": [
                                {"chunk_id": str(uuid.uuid4()), "quote": "Exact source quote"}
                            ],
                        }
                    ],
                }
            ]
        },
        [_chunk("Exact source quote")],
    )
    assert "out-of-turn" in result
    assert not plan.audit_complete


@pytest.mark.unit_no_db
def test_evidence_plan_accepts_current_turn_authorized_tool_result_sources() -> None:
    plan = QueryEvidencePlan()
    plan.create(
        {
            "items": [
                {
                    "task_id": "inventory",
                    "question": "Which files are available?",
                    "evidence_target": "Authorized inventory",
                }
            ]
        }
    )
    plan.record_tool_result(
        "call-inventory",
        "list_scope_documents",
        "Authorized scope contains 1 document: release-plan.pdf",
    )
    result = plan.complete(
        {
            "items": [
                {
                    "task_id": "inventory",
                    "status": "supported",
                    "reason": "The authorized inventory lists the file.",
                    "claims": [
                        {
                            "claim": "The scope contains release-plan.pdf.",
                            "status": "supported",
                            "reason": "It appears in the authorized inventory result.",
                            "evidence": [
                                {
                                    "tool_call_id": "call-inventory",
                                    "quote": "Authorized scope contains 1 document: release-plan.pdf",
                                }
                            ],
                        }
                    ],
                }
            ]
        },
        [],
    )
    assert "1 supported" in result
    assert plan.audit_complete


@pytest.mark.unit_no_db
def test_new_evidence_invalidates_a_completed_audit() -> None:
    plan = QueryEvidencePlan()
    plan.create(
        {"items": [{"task_id": "a", "question": "What is the gate?", "evidence_target": "Gate"}]}
    )
    chunk = _chunk()
    result = plan.complete(
        {
            "items": [
                {
                    "task_id": "a",
                    "status": "supported",
                    "reason": "The passage states the gate.",
                    "claims": [
                        {
                            "claim": "The review is the gate.",
                            "status": "supported",
                            "reason": "The passage directly supports this.",
                            "evidence": [
                                {
                                    "chunk_id": str(chunk.chunk_id),
                                    "quote": "The security review must finish",
                                }
                            ],
                        }
                    ],
                }
            ]
        },
        [chunk],
    )
    assert "Plan audit complete" in result
    assert plan.audit_complete

    plan.invalidate()

    assert not plan.audit_complete
    assert "did not complete successfully" in plan.synthesis_directive()
    assert plan.audit_error == "evidence_changed_after_audit"
    assert plan.audit_attempt_count == 1


@pytest.mark.unit_no_db
def test_near_duplicate_search_detection_is_conservative_and_scope_keyed() -> None:
    assert near_duplicate_search(
        "What were the quarterly revenue results?",
        "Quarterly revenue results",
    )
    assert not near_duplicate_search("sales", "revenue")

    original = ("what were quarterly revenue results", "hybrid", "standard")
    cache = {original: ("prior result", [], "standard")}
    assert (
        QueryService._matching_search_cache_key(
            ("quarterly revenue results", "hybrid", "standard"), cache
        )
        == original
    )
    assert (
        QueryService._matching_search_cache_key(
            ("quarterly revenue results", "semantic", "standard"), cache
        )
        is None
    )
    assert (
        QueryService._matching_search_cache_key(
            ("quarterly revenue results", "hybrid", "deep"), cache
        )
        is None
    )


@pytest.mark.unit_no_db
def test_evidence_quotes_are_redacted_from_persisted_tool_event_arguments() -> None:
    raw = {
        "items": [
            {
                "task_id": "gate",
                "status": "supported",
                "evidence": [{"chunk_id": "chunk-1", "quote": "private source passage"}],
            }
        ]
    }
    safe = QueryService._safe_query_tool_event_arguments("audit_evidence_plan", raw)
    assert safe["items"][0]["evidence"][0]["quote"] == "[source quote redacted]"
    assert raw["items"][0]["evidence"][0]["quote"] == "private source passage"


@pytest.mark.unit_no_db
def test_lead_planner_tools_execute_against_the_current_turn_state() -> None:
    service = QueryService.__new__(QueryService)
    plan = QueryEvidencePlan()
    common = {
        "auth": object(),
        "current_chunks": [],
        "current_depth": "standard",
        "maximum_depth": "deep",
        "top_k": 6,
        "document_ids": None,
        "created_at_from": None,
        "created_at_to": None,
        "source_types": None,
        "min_extraction_coverage": None,
        "max_extraction_coverage": None,
        "default_search_mode": "hybrid",
        "planner_state": plan,
    }
    result, chunks, depth = service._execute_query_rag_tool(
        tool_name="create_evidence_plan",
        arguments={
            "items": [
                {"task_id": "a", "question": "What is the gate?", "evidence_target": "Release gate"}
            ]
        },
        **common,
    )
    assert "recorded" in result
    assert chunks == []
    assert depth == "standard"

    rejected, found, _ = service._execute_query_rag_tool(
        tool_name="search_documents",
        arguments={"query": "release gate"},
        **common,
    )
    assert "valid task_id" in rejected
    assert found == []
