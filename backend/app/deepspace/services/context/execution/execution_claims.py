"""Durable write-ahead execution claims and crash-recovery checkpoints for DeepSpace."""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

from app.core.averqel_home import get_averqel_home

#: Unique identifier for the current backend process instance.
_PROCESS_BOOT_ID = f"{os.getpid()}-{uuid.uuid4().hex[:8]}"


class ExecutionClaimService:
    """Persists write-ahead execution claims and step checkpoints per conversation."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self._base_dir = base_dir

    def _claim_path(self, tenant_id: uuid.UUID, conversation_id: uuid.UUID) -> Path:
        root = self._base_dir or (Path(get_averqel_home()) / "deepspace_execution_claims")
        return root / str(tenant_id) / f"{conversation_id}.json"

    def _read_claim(self, path: Path) -> dict[str, Any] | None:
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:  # noqa: BLE001
            return None

    def _write_claim(self, path: Path, payload: dict[str, Any]) -> dict[str, Any]:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_path.replace(path)
        return payload

    def claim_turn(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        prompt: str,
        user_message_id: uuid.UUID | None = None,
        assistant_message_id: uuid.UUID | None = None,
        turn_number: int = 1,
        process_boot_id: str | None = None,
    ) -> dict[str, Any]:
        """Write-ahead claim before a turn begins executing tools/LLM calls."""
        now = time.time()
        payload: dict[str, Any] = {
            "conversation_id": str(conversation_id),
            "tenant_id": str(tenant_id),
            "user_id": str(user_id),
            "process_boot_id": process_boot_id or _PROCESS_BOOT_ID,
            "pid": os.getpid(),
            "status": "running",
            "prompt": prompt,
            "user_message_id": str(user_message_id) if user_message_id else None,
            "assistant_message_id": str(assistant_message_id) if assistant_message_id else None,
            "turn_number": turn_number,
            "round_index": 0,
            "last_tool": None,
            "tools_completed": [],
            "partial_answer": "",
            "reason": None,
            "claimed_at": now,
            "updated_at": now,
        }
        return self._write_claim(self._claim_path(tenant_id, conversation_id), payload)

    def checkpoint_step(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        round_index: int,
        last_tool: str | None = None,
        partial_answer: str | None = None,
    ) -> dict[str, Any] | None:
        """Update the durable checkpoint at each round or tool boundary."""
        path = self._claim_path(tenant_id, conversation_id)
        claim = self._read_claim(path)
        if claim is None:
            return None
        claim["round_index"] = round_index
        if last_tool:
            claim["last_tool"] = last_tool
            completed = list(claim.get("tools_completed") or [])
            if len(completed) < 40:
                completed.append(last_tool)
            claim["tools_completed"] = completed
        if partial_answer is not None:
            claim["partial_answer"] = partial_answer[:8000]
        claim["updated_at"] = time.time()
        return self._write_claim(path, claim)

    def release_claim(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        status: str,
        reason: str | None = None,
        partial_answer: str | None = None,
    ) -> dict[str, Any] | None:
        """Finalize a claim as 'completed', 'stopped_by_user', or 'interrupted'."""
        path = self._claim_path(tenant_id, conversation_id)
        claim = self._read_claim(path)
        if claim is None:
            return None
        claim["status"] = status
        claim["reason"] = reason
        if partial_answer is not None:
            claim["partial_answer"] = partial_answer[:8000]
        claim["updated_at"] = time.time()
        return self._write_claim(path, claim)

    def get_recovery_state(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        current_boot_id: str | None = None,
    ) -> dict[str, Any]:
        """Return recovery state, reconciling stale 'running' claims from dead processes."""
        path = self._claim_path(tenant_id, conversation_id)
        claim = self._read_claim(path)
        if claim is None:
            return {"resumable": False, "claim": None}

        boot_id = current_boot_id or _PROCESS_BOOT_ID
        if claim.get("status") == "running" and claim.get("process_boot_id") != boot_id:
            claim["status"] = "interrupted"
            claim["reason"] = (
                claim.get("reason") or "Previous run was interrupted by app restart or crash."
            )
            claim["updated_at"] = time.time()
            self._write_claim(path, claim)

        resumable = claim.get("status") == "interrupted"
        return {
            "resumable": resumable,
            "claim": claim if resumable else None,
        }

    def build_resume_instruction(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> str | None:
        """Build a concise continuation instruction from the interrupted checkpoint."""
        state = self.get_recovery_state(tenant_id=tenant_id, conversation_id=conversation_id)
        claim = state.get("claim")
        if not isinstance(claim, dict):
            return None
        prompt = str(claim.get("prompt") or "").strip()
        round_index = int(claim.get("round_index") or 0)
        tools = [str(t) for t in (claim.get("tools_completed") or []) if t]
        partial = str(claim.get("partial_answer") or "").strip()
        lines = [
            "Resume from durable crash-recovery checkpoint on this same conversation.",
            f"Original user request: {prompt}" if prompt else "",
            f"Interrupted at round {round_index}.",
            (
                f"Tools already executed before interruption: {', '.join(tools[-10:])}."
                if tools
                else ""
            ),
            f"Partial answer already streamed:\n{partial[:2000]}" if partial else "",
            "Continue seamlessly from where the previous run stopped without repeating completed work.",
        ]
        return "\n".join(line for line in lines if line)

    def dismiss_recovery(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> dict[str, Any]:
        """Clear an interrupted recovery claim when the user dismisses it."""
        path = self._claim_path(tenant_id, conversation_id)
        claim = self._read_claim(path)
        if claim is not None and claim.get("status") == "interrupted":
            claim["status"] = "dismissed"
            claim["updated_at"] = time.time()
            self._write_claim(path, claim)
        return {"resumable": False, "claim": None}
