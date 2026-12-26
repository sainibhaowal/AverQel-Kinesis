"""Post-edit auto-formatter for DeepSpace workspace files.

Runs the matching project formatter (``ruff format``/``black`` for Python,
``prettier`` for JS/TS/JSON/CSS/MD/YAML, ``gofmt`` for Go, ``rustfmt`` for Rust,
``shfmt`` for shell scripts) immediately after a file is written or edited.

Formatting is strictly best-effort: missing binaries or formatter failures never
fail the underlying file write/edit operation.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings

logger = logging.getLogger(__name__)

DEFAULT_FORMAT_TIMEOUT_SECONDS = 15

_PRETTIER_EXTENSIONS = frozenset(
    {
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".mjs",
        ".cjs",
        ".json",
        ".css",
        ".scss",
        ".html",
        ".md",
        ".mdx",
        ".yaml",
        ".yml",
    }
)
_PYTHON_EXTENSIONS = frozenset({".py", ".pyi"})
_GO_EXTENSIONS = frozenset({".go"})
_RUST_EXTENSIONS = frozenset({".rs"})
_SHELL_EXTENSIONS = frozenset({".sh", ".bash"})


@dataclass(frozen=True, slots=True)
class FormatOutcome:
    """Result of attempting to auto-format a written file."""

    formatted: bool
    formatter: str | None = None
    changed: bool = False


def _find_local_node_bin(workspace_root: Path | None, binary_name: str) -> str | None:
    """Resolve a project-local ``node_modules/.bin/<binary_name>`` if present."""
    if workspace_root is None:
        return None
    candidate = workspace_root / "node_modules" / ".bin" / binary_name
    if candidate.is_file():
        return str(candidate)
    return None


def _resolve_formatter_command(
    path: Path,
    *,
    workspace_root: Path | None,
) -> tuple[str, list[str]] | None:
    """Return ``(formatter_name, argv)`` for ``path``, or ``None`` if unsupported/unavailable."""
    suffix = path.suffix.lower()

    if suffix in _PYTHON_EXTENSIONS:
        ruff_bin = shutil.which("ruff")
        if ruff_bin:
            return ("ruff", [ruff_bin, "format", "--quiet", str(path)])
        black_bin = shutil.which("black")
        if black_bin:
            return ("black", [black_bin, "--quiet", str(path)])
        return None

    if suffix in _PRETTIER_EXTENSIONS:
        prettier_bin = _find_local_node_bin(workspace_root, "prettier") or shutil.which("prettier")
        if prettier_bin:
            return ("prettier", [prettier_bin, "--write", "--log-level", "silent", str(path)])
        return None

    if suffix in _GO_EXTENSIONS:
        gofmt_bin = shutil.which("gofmt")
        if gofmt_bin:
            return ("gofmt", [gofmt_bin, "-w", str(path)])
        return None

    if suffix in _RUST_EXTENSIONS:
        rustfmt_bin = shutil.which("rustfmt")
        if rustfmt_bin:
            return ("rustfmt", [rustfmt_bin, str(path)])
        return None

    if suffix in _SHELL_EXTENSIONS:
        shfmt_bin = shutil.which("shfmt")
        if shfmt_bin:
            return ("shfmt", [shfmt_bin, "-w", str(path)])
        return None

    return None


def _run_formatter_sync(
    argv: Sequence[str],
    *,
    cwd: Path,
    timeout_seconds: int,
) -> bool:
    """Execute a formatter subprocess synchronously without raising."""
    try:
        completed = subprocess.run(
            list(argv),
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            shell=False,
            check=False,
        )
        return completed.returncode == 0
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.debug("Auto-formatter %s skipped/failed: %s", argv[0], exc)
        return False


async def format_file_if_enabled(
    path: Path,
    *,
    workspace_root: Path | None = None,
    enabled: bool | None = None,
    timeout_seconds: int = DEFAULT_FORMAT_TIMEOUT_SECONDS,
) -> FormatOutcome:
    """Format ``path`` in-place if DeepSpace auto-formatting is enabled and a formatter exists."""
    if enabled is None:
        enabled = bool(getattr(get_settings(), "deepspace_auto_format_enabled", True))
    if not enabled or not path.is_file():
        return FormatOutcome(formatted=False)

    resolved = _resolve_formatter_command(path, workspace_root=workspace_root)
    if resolved is None:
        return FormatOutcome(formatted=False)

    formatter_name, argv = resolved
    try:
        before_bytes = path.read_bytes()
    except OSError:
        before_bytes = b""

    cwd = (
        workspace_root if (workspace_root is not None and workspace_root.is_dir()) else path.parent
    )
    ok = await asyncio.to_thread(
        _run_formatter_sync,
        argv,
        cwd=cwd,
        timeout_seconds=timeout_seconds,
    )
    if not ok:
        return FormatOutcome(formatted=False, formatter=formatter_name, changed=False)

    try:
        after_bytes = path.read_bytes()
        changed = after_bytes != before_bytes
    except OSError:
        changed = False

    return FormatOutcome(formatted=True, formatter=formatter_name, changed=changed)
