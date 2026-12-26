"""Isolated git worktree management for DeepSpace sessions and subagents.

Allows DeepSpace users and subagents to spin up isolated ``git worktree``
checkouts under ``<averqel_home>/worktrees/`` so parallel or risky edits do
not modify the main working tree.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import Settings, get_settings

_SLUG_RE = re.compile(r"[^a-zA-Z0-9._-]+")
_DEFAULT_TIMEOUT_SECONDS = 30


class WorktreeError(Exception):
    """Raised when a git worktree operation fails or is not permitted."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class WorktreeInfo:
    """Metadata describing a managed DeepSpace git worktree."""

    name: str
    branch: str
    directory: str
    base_repo: str
    head: str
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _run_git(
    cwd: Path,
    args: Sequence[str],
    *,
    timeout: int = _DEFAULT_TIMEOUT_SECONDS,
    allow_cross_filesystem_discovery: bool = False,
) -> str:
    """Execute a git command safely without shell interpolation."""
    env = None
    if allow_cross_filesystem_discovery:
        env = os.environ.copy()
        env["GIT_DISCOVERY_ACROSS_FILESYSTEM"] = "1"
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
            check=False,
            env=env,
        )
    except FileNotFoundError as exc:
        raise WorktreeError("GIT_UNAVAILABLE", "git executable was not found on PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise WorktreeError("GIT_TIMEOUT", f"git {' '.join(args)} timed out.") from exc

    if completed.returncode != 0:
        detail = (
            completed.stderr or completed.stdout or ""
        ).strip() or f"exit {completed.returncode}"
        raise WorktreeError("GIT_COMMAND_FAILED", detail)
    return completed.stdout.strip()


def resolve_git_root(workspace_path: Path) -> Path:
    """Return the git repository top-level directory for ``workspace_path``."""
    target = workspace_path if workspace_path.is_dir() else workspace_path.parent
    if not target.exists():
        raise WorktreeError(
            "WORKSPACE_NOT_FOUND", f"Workspace path does not exist: {workspace_path}"
        )
    try:
        top = _run_git(
            target,
            ["rev-parse", "--show-toplevel"],
            allow_cross_filesystem_discovery=True,
        )
    except WorktreeError as exc:
        if exc.code == "GIT_COMMAND_FAILED" and "not a git repository" in exc.message.casefold():
            raise WorktreeError(
                "WORKSPACE_NOT_GIT_REPOSITORY",
                "This workspace is not inside a Git repository. Choose a Git-backed workspace or initialize Git in this folder before creating a worktree.",
            ) from exc
        raise
    return Path(top).resolve()


def worktrees_base_dir(repo_root: Path, settings: Settings | None = None) -> Path:
    """Return the managed worktree directory root for ``repo_root``."""
    resolved_settings = settings or get_settings()
    averqel_home = getattr(resolved_settings, "averqel_home", None) or os.environ.get(
        "AVERQEL_HOME"
    )
    base_home = Path(averqel_home) if averqel_home else (Path.home() / ".averqel-harness")
    repo_hash = hashlib.sha256(str(repo_root.resolve()).encode("utf-8")).hexdigest()[:12]
    safe_repo_name = _SLUG_RE.sub("-", repo_root.name).strip("-") or "repo"
    return (base_home / "worktrees" / f"{safe_repo_name}-{repo_hash}").resolve()


def _sanitize_name(name: str | None) -> str:
    raw = (name or "").strip()
    if raw:
        cleaned = _SLUG_RE.sub("-", raw).strip("-.")
        if cleaned:
            return cleaned[:48]
    return f"wt-{uuid.uuid4().hex[:8]}"


def create_worktree(
    workspace_path: Path,
    *,
    name: str | None = None,
    base_ref: str | None = None,
    settings: Settings | None = None,
) -> WorktreeInfo:
    """Create a new isolated git worktree + branch for ``workspace_path``."""
    repo_root = resolve_git_root(workspace_path)
    base_dir = worktrees_base_dir(repo_root, settings=settings)
    base_dir.mkdir(parents=True, exist_ok=True)

    slug = _sanitize_name(name)
    candidate_dir = (base_dir / slug).resolve()
    branch_name = f"deepspace/{slug}"

    if candidate_dir.exists():
        suffix = uuid.uuid4().hex[:6]
        slug = f"{slug[:40]}-{suffix}"
        candidate_dir = (base_dir / slug).resolve()
        branch_name = f"deepspace/{slug}"

    if candidate_dir.parent != base_dir:
        raise WorktreeError("INVALID_WORKTREE_NAME", "Invalid worktree name.")

    ref = (base_ref or "").strip() or "HEAD"
    # Verify repository has at least one commit
    try:
        head_sha = _run_git(repo_root, ["rev-parse", ref])
    except WorktreeError as exc:
        raise WorktreeError(
            "GIT_REF_UNAVAILABLE",
            f"Cannot resolve git ref '{ref}' in {repo_root}: {exc.message}",
        ) from exc

    _run_git(repo_root, ["worktree", "add", "-b", branch_name, str(candidate_dir), ref])

    return WorktreeInfo(
        name=slug,
        branch=branch_name,
        directory=str(candidate_dir),
        base_repo=str(repo_root),
        head=head_sha,
        created_at=datetime.now(UTC).isoformat(),
    )


def list_worktrees(
    workspace_path: Path,
    *,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """List git worktrees for the repository containing ``workspace_path``."""
    repo_root = resolve_git_root(workspace_path)
    managed_root = worktrees_base_dir(repo_root, settings=settings)
    output = _run_git(repo_root, ["worktree", "list", "--porcelain"])

    entries: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    for line in output.splitlines():
        if not line.strip():
            if current:
                entries.append(current)
                current = {}
            continue
        key, _, value = line.partition(" ")
        if key == "worktree":
            wt_path = Path(value.strip()).resolve()
            is_managed = managed_root in wt_path.parents
            current = {
                "directory": str(wt_path),
                "name": wt_path.name,
                "branch": None,
                "head": None,
                "is_main": wt_path == repo_root,
                "is_managed": is_managed,
            }
        elif key == "HEAD" and current:
            current["head"] = value.strip()
        elif key == "branch" and current:
            branch_ref = value.strip()
            current["branch"] = branch_ref.removeprefix("refs/heads/")
        elif key == "detached" and current:
            current["detached"] = True

    if current:
        entries.append(current)
    return entries


def remove_worktree(
    workspace_path: Path,
    *,
    directory: str,
    force: bool = False,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Remove a DeepSpace-managed git worktree and its temporary branch."""
    repo_root = resolve_git_root(workspace_path)
    managed_root = worktrees_base_dir(repo_root, settings=settings)
    target_dir = Path(directory).resolve()

    if managed_root not in target_dir.parents:
        raise WorktreeError(
            "WORKTREE_NOT_MANAGED",
            "Refusing to remove a directory outside DeepSpace-managed worktrees.",
        )

    existing = list_worktrees(repo_root, settings=settings)
    matched = next(
        (item for item in existing if Path(item["directory"]).resolve() == target_dir), None
    )
    if matched is None:
        raise WorktreeError("WORKTREE_NOT_FOUND", f"Worktree not found: {target_dir}")

    args = ["worktree", "remove"]
    if force:
        args.append("--force")
    args.append(str(target_dir))
    _run_git(repo_root, args)

    branch = matched.get("branch")
    branch_deleted = False
    if isinstance(branch, str) and branch.startswith("deepspace/"):
        try:
            _run_git(repo_root, ["branch", "-D" if force else "-d", branch])
            branch_deleted = True
        except WorktreeError:
            branch_deleted = False

    return {
        "removed": True,
        "directory": str(target_dir),
        "branch": branch,
        "branch_deleted": branch_deleted,
    }


def worktree_diff(directory: Path) -> dict[str, Any]:
    """Return ``git status --short`` and ``git diff`` for a worktree directory."""
    if not directory.is_dir():
        raise WorktreeError("WORKTREE_NOT_FOUND", f"Worktree directory does not exist: {directory}")
    status_out = _run_git(directory, ["status", "--short"])
    diff_out = _run_git(directory, ["diff"])
    return {
        "directory": str(directory.resolve()),
        "status": status_out,
        "diff": diff_out,
    }
