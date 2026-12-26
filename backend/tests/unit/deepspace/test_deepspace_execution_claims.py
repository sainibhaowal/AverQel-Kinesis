from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from app.deepspace.services.context.execution.execution_claims import ExecutionClaimService

pytestmark = pytest.mark.unit_no_db


def test_execution_claim_lifecycle_crash_recovery_and_manual_stop(tmp_path: Path) -> None:
    svc = ExecutionClaimService(base_dir=tmp_path)
    tenant_id = uuid.uuid4()
    conv_id = uuid.uuid4()
    user_id = uuid.uuid4()

    # 1. Claim turn in process boot-1
    claim = svc.claim_turn(
        tenant_id=tenant_id,
        conversation_id=conv_id,
        user_id=user_id,
        prompt="Refactor auth middleware and run tests",
        turn_number=2,
        process_boot_id="boot-1",
    )
    assert claim["status"] == "running"

    # 2. Checkpoint step at round 3
    svc.checkpoint_step(
        tenant_id=tenant_id,
        conversation_id=conv_id,
        round_index=3,
        last_tool="apply_patch",
        partial_answer="Updated auth.py, running pytest next...",
    )

    # Same boot -> still running, not orphaned
    same_boot = svc.get_recovery_state(
        tenant_id=tenant_id,
        conversation_id=conv_id,
        current_boot_id="boot-1",
    )
    assert same_boot["resumable"] is False

    # 3. Simulated app crash & restart in boot-2 -> automatically reconciled to interrupted & resumable
    restarted = svc.get_recovery_state(
        tenant_id=tenant_id,
        conversation_id=conv_id,
        current_boot_id="boot-2",
    )
    assert restarted["resumable"] is True
    assert restarted["claim"] is not None
    assert restarted["claim"]["status"] == "interrupted"
    assert restarted["claim"]["round_index"] == 3
    assert restarted["claim"]["last_tool"] == "apply_patch"

    instruction = svc.build_resume_instruction(tenant_id=tenant_id, conversation_id=conv_id)
    assert instruction is not None
    assert "Refactor auth middleware and run tests" in instruction
    assert "round 3" in instruction
    assert "apply_patch" in instruction

    # 4. Dismiss clears resumable state
    dismissed = svc.dismiss_recovery(tenant_id=tenant_id, conversation_id=conv_id)
    assert dismissed["resumable"] is False

    # 5. Manual user stop -> NOT resumable as a crash
    svc.claim_turn(
        tenant_id=tenant_id,
        conversation_id=conv_id,
        user_id=user_id,
        prompt="Long task",
        process_boot_id="boot-2",
    )
    svc.release_claim(
        tenant_id=tenant_id,
        conversation_id=conv_id,
        status="stopped_by_user",
        reason="stopped",
    )
    after_manual_stop = svc.get_recovery_state(
        tenant_id=tenant_id,
        conversation_id=conv_id,
        current_boot_id="boot-3",
    )
    assert after_manual_stop["resumable"] is False
