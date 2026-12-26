"""Durable turn-by-turn workspace snapshots and message-level time-machine revert."""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.averqel_home import get_averqel_home
from app.deepspace.services.workspace.core.workspace_snapshot import (
    BINARY_PROBE_BYTES,
    SKIPPED_DIRECTORIES,
)

MAX_SNAPSHOT_FILE_BYTES = 2 * 1024 * 1024  # 2 MiB per text file
MAX_SNAPSHOT_FILES = 4000
MAX_DIFF_LINES = 200


@dataclass(frozen=True, slots=True)
class RevertDiffFile:
    path: str
    status: str  # "modified" | "added" | "deleted"
    additions: int
    deletions: int
    diff: str


def _is_skipped_dir(name: str) -> bool:
    return name.startswith(".") or name in SKIPPED_DIRECTORIES


def _is_binary_bytes(raw: bytes) -> bool:
    return b"\x00" in raw[:BINARY_PROBE_BYTES]


def _safe_rel_path(workspace_root: Path, rel_path: str) -> Path | None:
    if not rel_path or rel_path.startswith("/") or "\\" in rel_path:
        return None
    try:
        resolved_root = workspace_root.resolve()
        candidate = (resolved_root / rel_path).resolve()
        if candidate == resolved_root or not candidate.is_relative_to(resolved_root):
            return None
        return candidate
    except OSError:
        return None


def _collect_workspace_file_blobs(workspace_root: Path) -> dict[str, bytes]:
    """Read eligible text files under workspace_root into relative_path -> bytes."""
    resolved_root = workspace_root.resolve()
    if not resolved_root.is_dir():
        return {}
    collected: dict[str, bytes] = {}
    for dirpath, dirnames, filenames in os.walk(resolved_root, topdown=True, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not _is_skipped_dir(d))
        for filename in sorted(filenames):
            if filename.startswith("."):
                continue
            full_path = Path(dirpath) / filename
            try:
                if full_path.is_symlink() or not full_path.is_file():
                    continue
                if full_path.stat().st_size > MAX_SNAPSHOT_FILE_BYTES:
                    continue
                raw = full_path.read_bytes()
            except OSError:
                continue
            if _is_binary_bytes(raw):
                continue
            rel = full_path.relative_to(resolved_root).as_posix()
            collected[rel] = raw
            if len(collected) >= MAX_SNAPSHOT_FILES:
                return collected
    return collected


class TurnSnapshotService:
    """Stores per-message workspace snapshots and performs selective time-machine revert."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self._base_dir = base_dir

    def _conv_dir(self, tenant_id: uuid.UUID, conversation_id: uuid.UUID) -> Path:
        root = self._base_dir or (Path(get_averqel_home()) / "deepspace_turn_snapshots")
        return root / str(tenant_id) / str(conversation_id)

    def _blobs_dir(self, conv_dir: Path) -> Path:
        return conv_dir / "blobs"

    def _index_path(self, conv_dir: Path) -> Path:
        return conv_dir / "index.json"

    def _load_index(self, conv_dir: Path) -> dict[str, Any]:
        idx_path = self._index_path(conv_dir)
        if not idx_path.is_file():
            return {"messages": {}, "pre_revert": None}
        try:
            data = json.loads(idx_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return {"messages": {}, "pre_revert": None}
            data.setdefault("messages", {})
            data.setdefault("pre_revert", None)
            return data
        except Exception:  # noqa: BLE001
            return {"messages": {}, "pre_revert": None}

    def _save_index(self, conv_dir: Path, data: dict[str, Any]) -> None:
        conv_dir.mkdir(parents=True, exist_ok=True)
        self._index_path(conv_dir).write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _write_blob(self, blobs_dir: Path, raw: bytes) -> str:
        digest = hashlib.sha256(raw).hexdigest()
        blobs_dir.mkdir(parents=True, exist_ok=True)
        blob_path = blobs_dir / digest
        if not blob_path.exists():
            blob_path.write_bytes(raw)
        return digest

    def _read_blob(self, blobs_dir: Path, digest: str) -> bytes | None:
        if not digest or not all(c in "0123456789abcdef" for c in digest):
            return None
        blob_path = blobs_dir / digest
        if not blob_path.is_file():
            return None
        try:
            return blob_path.read_bytes()
        except OSError:
            return None

    def capture_message_snapshot(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        message_id: uuid.UUID,
        workspace_root: Path,
        role: str = "assistant",
        turn: int | None = None,
    ) -> dict[str, Any]:
        """Capture a durable snapshot of workspace_root associated with message_id."""
        conv_dir = self._conv_dir(tenant_id, conversation_id)
        blobs_dir = self._blobs_dir(conv_dir)
        file_blobs = _collect_workspace_file_blobs(workspace_root)
        manifest: dict[str, str] = {}
        for rel_path, raw in file_blobs.items():
            manifest[rel_path] = self._write_blob(blobs_dir, raw)

        entry = {
            "message_id": str(message_id),
            "role": role,
            "turn": turn,
            "workspace_root": str(workspace_root.resolve()),
            "created_at": time.time(),
            "file_count": len(manifest),
            "files": manifest,
        }
        index = self._load_index(conv_dir)
        index["messages"][str(message_id)] = entry
        self._save_index(conv_dir, index)
        return entry

    def list_snapshots(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> dict[str, Any]:
        conv_dir = self._conv_dir(tenant_id, conversation_id)
        index = self._load_index(conv_dir)
        items = [
            {
                "message_id": msg_id,
                "role": entry.get("role", "assistant"),
                "turn": entry.get("turn"),
                "file_count": entry.get("file_count", len(entry.get("files") or {})),
                "created_at": entry.get("created_at"),
            }
            for msg_id, entry in (index.get("messages") or {}).items()
            if isinstance(entry, dict)
        ]
        return {
            "snapshots": items,
            "has_undo_revert": bool(index.get("pre_revert")),
        }

    def preview_revert(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        message_id: uuid.UUID,
        workspace_root: Path,
    ) -> dict[str, Any]:
        """Compute changed files and unified diffs between target snapshot and current workspace."""
        conv_dir = self._conv_dir(tenant_id, conversation_id)
        blobs_dir = self._blobs_dir(conv_dir)
        index = self._load_index(conv_dir)
        entry = (index.get("messages") or {}).get(str(message_id))
        if not isinstance(entry, dict):
            raise FileNotFoundError("No snapshot recorded for this message.")

        target_files: dict[str, str] = dict(entry.get("files") or {})
        current_blobs = _collect_workspace_file_blobs(workspace_root)
        current_hashes = {
            rel: hashlib.sha256(raw).hexdigest() for rel, raw in current_blobs.items()
        }

        all_paths = sorted(set(target_files.keys()) | set(current_hashes.keys()))
        changes: list[RevertDiffFile] = []

        for rel in all_paths:
            target_hash = target_files.get(rel)
            current_hash = current_hashes.get(rel)
            if target_hash == current_hash:
                continue

            if target_hash is None:
                # File did not exist at target turn -> reverting will delete it
                cur_text = (
                    current_blobs[rel].decode("utf-8", errors="replace").splitlines(keepends=True)
                )
                diff_lines = list(
                    difflib.unified_diff(
                        cur_text,
                        [],
                        fromfile=f"current/{rel}",
                        tofile=f"reverted/{rel} (removed)",
                        n=3,
                    )
                )
                status = "added"
            elif current_hash is None:
                # File existed at target turn and was later deleted -> reverting will restore it
                tgt_bytes = self._read_blob(blobs_dir, target_hash) or b""
                tgt_text = tgt_bytes.decode("utf-8", errors="replace").splitlines(keepends=True)
                diff_lines = list(
                    difflib.unified_diff(
                        [],
                        tgt_text,
                        fromfile=f"current/{rel} (missing)",
                        tofile=f"reverted/{rel}",
                        n=3,
                    )
                )
                status = "deleted"
            else:
                cur_text = (
                    current_blobs[rel].decode("utf-8", errors="replace").splitlines(keepends=True)
                )
                tgt_bytes = self._read_blob(blobs_dir, target_hash) or b""
                tgt_text = tgt_bytes.decode("utf-8", errors="replace").splitlines(keepends=True)
                diff_lines = list(
                    difflib.unified_diff(
                        cur_text,
                        tgt_text,
                        fromfile=f"current/{rel}",
                        tofile=f"reverted/{rel}",
                        n=3,
                    )
                )
                status = "modified"

            additions = sum(
                1 for line in diff_lines if line.startswith("+") and not line.startswith("+++")
            )
            deletions = sum(
                1 for line in diff_lines if line.startswith("-") and not line.startswith("---")
            )
            diff_str = "".join(diff_lines[:MAX_DIFF_LINES])
            if len(diff_lines) > MAX_DIFF_LINES:
                diff_str += "\n... (diff truncated) ...\n"
            changes.append(
                RevertDiffFile(
                    path=rel,
                    status=status,
                    additions=additions,
                    deletions=deletions,
                    diff=diff_str,
                )
            )

        return {
            "message_id": str(message_id),
            "created_at": entry.get("created_at"),
            "has_undo_revert": bool(index.get("pre_revert")),
            "files": [
                {
                    "path": c.path,
                    "status": c.status,
                    "additions": c.additions,
                    "deletions": c.deletions,
                    "diff": c.diff,
                }
                for c in changes
            ],
        }

    def apply_revert(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        message_id: uuid.UUID,
        workspace_root: Path,
        selected_paths: list[str] | None = None,
    ) -> dict[str, Any]:
        """Save a pre_revert backup, then restore only selected_paths (or all changed paths)."""
        conv_dir = self._conv_dir(tenant_id, conversation_id)
        blobs_dir = self._blobs_dir(conv_dir)
        index = self._load_index(conv_dir)
        entry = (index.get("messages") or {}).get(str(message_id))
        if not isinstance(entry, dict):
            raise FileNotFoundError("No snapshot recorded for this message.")

        # 1. Capture pre-revert backup of current workspace so user can Undo Revert
        current_blobs = _collect_workspace_file_blobs(workspace_root)
        backup_manifest = {
            rel: self._write_blob(blobs_dir, raw) for rel, raw in current_blobs.items()
        }
        index["pre_revert"] = {
            "message_id": str(message_id),
            "created_at": time.time(),
            "files": backup_manifest,
        }
        self._save_index(conv_dir, index)

        # 2. Restore target files for selected_paths
        target_files: dict[str, str] = dict(entry.get("files") or {})
        candidate_paths = (
            set(selected_paths)
            if selected_paths is not None
            else (set(target_files.keys()) | set(current_blobs.keys()))
        )

        restored: list[str] = []
        removed: list[str] = []

        for rel in sorted(candidate_paths):
            dest = _safe_rel_path(workspace_root, rel)
            if dest is None:
                continue
            target_hash = target_files.get(rel)
            if target_hash is None:
                # File was added after target turn -> remove it
                if dest.is_file():
                    dest.unlink()
                    removed.append(rel)
            else:
                raw = self._read_blob(blobs_dir, target_hash)
                if raw is None:
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
                restored.append(rel)

        return {
            "message_id": str(message_id),
            "restored_files": restored,
            "removed_files": removed,
            "has_undo_revert": True,
        }

    def undo_revert(
        self,
        *,
        tenant_id: uuid.UUID,
        conversation_id: uuid.UUID,
        workspace_root: Path,
    ) -> dict[str, Any]:
        """Restore the workspace back to the pre_revert backup snapshot."""
        conv_dir = self._conv_dir(tenant_id, conversation_id)
        blobs_dir = self._blobs_dir(conv_dir)
        index = self._load_index(conv_dir)
        backup = index.get("pre_revert")
        if not isinstance(backup, dict):
            raise FileNotFoundError("No revert backup is available to undo.")

        backup_files: dict[str, str] = dict(backup.get("files") or {})
        current_blobs = _collect_workspace_file_blobs(workspace_root)
        all_paths = set(backup_files.keys()) | set(current_blobs.keys())

        restored: list[str] = []
        removed: list[str] = []

        for rel in sorted(all_paths):
            dest = _safe_rel_path(workspace_root, rel)
            if dest is None:
                continue
            backup_hash = backup_files.get(rel)
            if backup_hash is None:
                if dest.is_file():
                    dest.unlink()
                    removed.append(rel)
            else:
                raw = self._read_blob(blobs_dir, backup_hash)
                if raw is None:
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(raw)
                restored.append(rel)

        index["pre_revert"] = None
        self._save_index(conv_dir, index)
        return {
            "restored_files": restored,
            "removed_files": removed,
            "has_undo_revert": False,
        }
