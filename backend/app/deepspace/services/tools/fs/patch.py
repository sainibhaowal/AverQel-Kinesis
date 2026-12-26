"""Multi-file ``apply_patch`` tool for DeepSpace.

Applies Codex/OpenCode multi-file patches (``*** Begin Patch`` ... ``*** End Patch``)
in a single tool call, validating all workspace paths before applying changes
and running post-edit auto-formatting on modified files.
"""

from __future__ import annotations

import hashlib
import logging
import os
import stat
import tempfile
from typing import Any

from pydantic import Field

from app.deepspace.services.permissions.tool_registry import ToolArguments
from app.deepspace.services.tools._base import (
    NativeToolSpec,
    ToolContext,
    define_native_tool,
    string_property,
)
from app.deepspace.services.tools.fs.operations import (
    _diff_metadata,
    _filesystem_mutation_refusal,
    _observe_written_file,
    _read_text_for_diff,
    _resolve,
)
from app.deepspace.services.workspace.code.formatter import format_file_if_enabled
from app.deepspace.services.workspace.files.filesystem import (
    FileSystemRefusalError,
    get_filesystem_service,
)
from app.deepspace.utils.fs.codex_patch import (
    PatchAction,
    PatchFile,
    apply_patch_to_file,
    parse_patch,
)

MAX_PATCH_CHARS = 500_000
logger = logging.getLogger(__name__)


class ApplyPatchArguments(ToolArguments):
    """Apply a multi-file patch in ``*** Begin Patch`` format."""

    patch_text: str = Field(min_length=1, max_length=MAX_PATCH_CHARS)


async def _apply_patch(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """Validate and apply a multi-file patch across workspace files."""
    patch_text = str(arguments.get("patch_text") or "")
    parsed = parse_patch(patch_text)
    if not parsed.ok or not parsed.files:
        return {
            "status": "error",
            "error_code": "PATCH_PARSE_ERROR",
            "message": parsed.error or "No patch operations were found.",
            "retryable": True,
            "recovery_hint": (
                "Retry with a Codex patch containing *** Begin Patch, one or more "
                "*** Add File:/*** Update File:/*** Delete File: operations, and *** End Patch. "
                "A standard unified diff is also accepted."
            ),
        }

    fs = get_filesystem_service(context)
    workspace_root = getattr(fs, "root", None) or context.workspace_root

    # Phase 1: resolve all paths & compute new contents before mutating disk.
    prepared: list[tuple[PatchFile, Any, Any, str, str]] = []
    claimed_paths: set[str] = set()
    for pf in parsed.files:
        resolved, refusal = _resolve(context, pf.path)
        if refusal is not None or resolved is None:
            return refusal or {
                "status": "error",
                "error_code": "PATCH_PATH_REFUSED",
                "path": pf.path,
                "message": f"Path outside workspace boundary: {pf.path}",
            }
        source_key = str(resolved.absolute)
        if source_key in claimed_paths:
            return {
                "status": "error",
                "error_code": "PATCH_PATH_CONFLICT",
                "path": resolved.relative,
                "message": f"The patch contains more than one operation for {resolved.relative}.",
                "retryable": True,
                "recovery_hint": "Combine the edits into one operation for each file path.",
            }
        claimed_paths.add(source_key)

        if pf.move_to and pf.action != PatchAction.UPDATE:
            return {
                "status": "error",
                "error_code": "PATCH_MOVE_INVALID",
                "path": resolved.relative,
                "message": "Move to is supported only with an Update File operation.",
                "retryable": True,
                "recovery_hint": "Use Update File with a hunk and Move to, or use Add/Delete as separate explicit operations.",
            }

        if pf.action == PatchAction.UPDATE and not pf.hunks:
            return {
                "status": "error",
                "error_code": "PATCH_HUNKS_MISSING",
                "path": resolved.relative,
                "message": "An update operation must include at least one @@ hunk.",
                "retryable": True,
                "recovery_hint": "Read the existing file, then provide an @@ hunk with matching old lines and the replacement lines.",
            }

        if pf.action == PatchAction.ADD and resolved.absolute.exists():
            return {
                "status": "error",
                "error_code": "PATCH_FILE_ALREADY_EXISTS",
                "path": resolved.relative,
                "message": f"Cannot add {resolved.relative}: that file already exists.",
                "retryable": True,
                "recovery_hint": "Use an update operation for an existing file, or choose a new path. No existing file was overwritten.",
            }

        move_resolved = None
        if pf.move_to:
            move_resolved, move_refusal = _resolve(context, pf.move_to)
            if move_refusal is not None or move_resolved is None:
                return move_refusal or {
                    "status": "error",
                    "error_code": "PATCH_PATH_REFUSED",
                    "path": pf.move_to,
                    "message": f"Move target outside workspace boundary: {pf.move_to}",
                }
            move_key = str(move_resolved.absolute)
            if move_key == source_key:
                return {
                    "status": "error",
                    "error_code": "PATCH_MOVE_INVALID",
                    "path": move_resolved.relative,
                    "message": "Move target must be different from the source path.",
                    "retryable": True,
                    "recovery_hint": "Remove Move to when you only intend to update the file contents.",
                }
            if move_key != source_key and move_key in claimed_paths:
                return {
                    "status": "error",
                    "error_code": "PATCH_PATH_CONFLICT",
                    "path": move_resolved.relative,
                    "message": f"The move target conflicts with another operation: {move_resolved.relative}.",
                    "retryable": True,
                    "recovery_hint": "Use a unique move target that is not used by another operation in this patch.",
                }
            if move_key != source_key:
                claimed_paths.add(move_key)
            if move_key != source_key and move_resolved.absolute.exists():
                return {
                    "status": "error",
                    "error_code": "PATCH_MOVE_TARGET_EXISTS",
                    "path": move_resolved.relative,
                    "message": f"Cannot move to {move_resolved.relative}: that path already exists.",
                    "retryable": True,
                    "recovery_hint": "Choose a destination that does not exist. The existing destination was not overwritten.",
                }

        before = ""
        if pf.action in (PatchAction.UPDATE, PatchAction.DELETE):
            if not resolved.absolute.is_file():
                return {
                    "status": "error",
                    "error_code": "PATCH_FILE_NOT_FOUND",
                    "path": resolved.relative,
                    "message": f"Target file does not exist: {resolved.relative}",
                    "retryable": True,
                    "recovery_hint": (
                        "Check the active workspace and use the exact workspace-relative path. "
                        "Update/Delete require an existing file; use Add File only when the intent is to create it."
                    ),
                }
            source_text = _read_text_for_diff(resolved.absolute)
            if source_text is None and pf.action == PatchAction.UPDATE:
                return {
                    "status": "error",
                    "error_code": "PATCH_BINARY_FILE",
                    "path": resolved.relative,
                    "message": "Text patch hunks cannot update a binary file.",
                    "retryable": False,
                    "recovery_hint": "Use a binary-aware file operation for this file, or choose a text file.",
                }
            before = source_text or ""

        applied = apply_patch_to_file(before, pf)
        if not applied.ok:
            return {
                "status": "error",
                "error_code": "PATCH_APPLY_FAILED",
                "path": resolved.relative,
                "message": applied.error or f"Could not apply hunks to {resolved.relative}",
                "retryable": True,
                "recovery_hint": "Re-read the current file and regenerate the hunk using exact current lines; no patch files have been written yet.",
            }
        prepared.append((pf, resolved, move_resolved, before, applied.content))

    # Keep a byte-for-byte recovery snapshot so a caught failure in phase 2
    # cannot leave only part of a multi-file patch applied.
    snapshots: dict[Any, tuple[bytes, int] | None] = {}
    for _pf, resolved, move_resolved, _before, _content in prepared:
        for target in (resolved.absolute, move_resolved.absolute if move_resolved else None):
            if target is None or target in snapshots:
                continue
            if target.is_file():
                try:
                    snapshots[target] = (target.read_bytes(), stat.S_IMODE(target.stat().st_mode))
                except OSError:
                    return {
                        "status": "error",
                        "error_code": "PATCH_PREFLIGHT_FAILED",
                        "path": str(target),
                        "message": "Could not snapshot a target file before applying the patch.",
                        "retryable": True,
                        "recovery_hint": "Check workspace file access and retry after the file is available.",
                    }
            else:
                snapshots[target] = None

    created_by_patch: set[Any] = set()
    created_contents: dict[Any, bytes] = {}
    inflight_new_path: Any | None = None

    def restore_snapshot() -> list[str]:
        failed: list[str] = []
        for target, snapshot in reversed(list(snapshots.items())):
            try:
                if snapshot is None:
                    if target in created_by_patch:
                        if not target.exists():
                            continue
                        if target.read_bytes() != created_contents.get(target):
                            failed.append(str(target))
                        else:
                            target.unlink(missing_ok=True)
                    elif target == inflight_new_path and target.exists():
                        # The create call failed after it began; do not remove a
                        # possibly concurrent file whose ownership is unknown.
                        failed.append(str(target))
                    continue
                data, mode = snapshot
                target.parent.mkdir(parents=True, exist_ok=True)
                temp_path: str | None = None
                try:
                    with tempfile.NamedTemporaryFile(
                        dir=target.parent, prefix=f".{target.name}.rollback.", delete=False
                    ) as handle:
                        temp_path = handle.name
                        handle.write(data)
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.chmod(temp_path, mode)
                    os.replace(temp_path, target)
                finally:
                    if temp_path:
                        try:
                            os.unlink(temp_path)
                        except FileNotFoundError:
                            pass
            except OSError:
                failed.append(str(target))
        return failed

    # Phase 2: apply mutations, auto-format, observe, and collect diffs.
    added: list[str] = []
    updated: list[str] = []
    deleted: list[str] = []
    moved: list[dict[str, str]] = []
    diffs: list[dict[str, Any]] = []

    try:
        for pf, resolved, move_resolved, before, new_content in prepared:
            if pf.action == PatchAction.DELETE:
                await fs.delete(resolved.relative)
                deleted.append(resolved.relative)
                diffs.append(_diff_metadata(resolved.relative, before, ""))
                continue

            if pf.action == PatchAction.ADD:
                inflight_new_path = resolved.absolute
                write_res = await fs.write(resolved.relative, new_content, mode="create")
                target_abs = resolved.absolute
                created_by_patch.add(target_abs)
                created_contents[target_abs] = target_abs.read_bytes()
                inflight_new_path = None
                target_rel = write_res.path
                added.append(target_rel)
            else:
                # UPDATE (with optional Move to)
                if move_resolved is not None:
                    inflight_new_path = move_resolved.absolute
                    move_result = await fs.write(move_resolved.relative, new_content, mode="create")
                    target_abs = move_resolved.absolute
                    created_by_patch.add(target_abs)
                    orig_snapshot = snapshots.get(resolved.absolute)
                    if orig_snapshot is not None:
                        os.chmod(target_abs, orig_snapshot[1])
                    created_contents[target_abs] = target_abs.read_bytes()
                    inflight_new_path = None
                    await fs.delete(resolved.relative)
                    target_rel = move_result.path
                    moved.append({"from": resolved.relative, "to": target_rel})
                else:
                    write_result = await fs.write(resolved.relative, new_content, mode="overwrite")
                    target_abs = resolved.absolute
                    orig_snapshot = snapshots.get(target_abs)
                    if orig_snapshot is not None:
                        os.chmod(target_abs, orig_snapshot[1])
                    target_rel = write_result.path
                    updated.append(target_rel)

            await format_file_if_enabled(target_abs, workspace_root=workspace_root)
            raw_bytes = target_abs.read_bytes()
            if target_abs in created_by_patch:
                created_contents[target_abs] = raw_bytes
            version = hashlib.sha256(raw_bytes).hexdigest()
            _observe_written_file(fs, context, target_rel, version)
            after = _read_text_for_diff(target_abs) or ""
            diffs.append(_diff_metadata(target_rel, before, after))
    except Exception as exc:  # noqa: BLE001 - caught so a partial patch can be rolled back.
        rollback_failures = restore_snapshot()
        if rollback_failures:
            logger.exception("Patch failed and snapshot restoration was incomplete")
            return {
                "status": "error",
                "error_code": "PATCH_ROLLBACK_FAILED",
                "message": "Patch application failed and some files could not be restored.",
                "paths_requiring_review": rollback_failures,
                "retryable": False,
                "recovery_hint": "Stop retrying and inspect the listed files against the patch before continuing.",
            }
        if isinstance(exc, FileSystemRefusalError):
            refusal = _filesystem_mutation_refusal(exc)
            refusal["retryable"] = True
            refusal["recovery_hint"] = (
                "No patch changes were kept. Correct the reported access/path issue, then retry."
            )
            return refusal
        logger.exception("Patch application failed; workspace snapshot was restored")
        return {
            "status": "error",
            "error_code": "PATCH_TRANSACTION_FAILED",
            "message": "Patch application failed; all affected files were restored to their pre-patch contents.",
            "retryable": True,
            "recovery_hint": "Review the failed operation, then retry with corrected paths/content. No partial patch should remain.",
        }

    return {
        "status": "ok",
        "files_changed": len(prepared),
        "added": added,
        "updated": updated,
        "deleted": deleted,
        "moved": moved,
        "diffs": diffs,
    }


APPLY_PATCH_DESCRIPTION = (
    "Apply a multi-file patch in Codex/OpenCode format (`*** Begin Patch` ... `*** End Patch`) or ordinary unified diff format. "
    "Supports `*** Add File: <path>`, `*** Delete File: <path>`, and `*** Update File: <path>` "
    "(with optional `*** Move to: <new_path>` and `@@` hunks). Before Update/Delete, confirm the exact "
    "workspace-relative path exists. Use Add File only for a new file. If a tool result gives a recovery_hint, "
    "follow it and retry only after checking the relevant workspace paths. Existing Add/Move destinations are never overwritten."
)

PATCH_TOOLS: list[NativeToolSpec] = [
    define_native_tool(
        name="apply_patch",
        description=APPLY_PATCH_DESCRIPTION,
        properties={
            "patch_text": string_property(
                "Full Codex patch text or ordinary unified diff, including its file paths and hunks.",
                min_length=1,
                max_length=MAX_PATCH_CHARS,
            ),
        },
        required=["patch_text"],
        arguments_model=ApplyPatchArguments,
        mode="write",
        handler=_apply_patch,
    ),
]

__all__ = ["ApplyPatchArguments", "PATCH_TOOLS"]
