"""Codex-style patch parsing and application.

Ported from @deepseek-ai/dsh-fs-patch. Parses multi-file patches in the
OpenAI Codex format and applies them to file contents.

Format:
    *** Begin Patch
    *** Add File: <path>
    +<line>
    ...
    *** Delete File: <path>
    *** Update File: <path>
    @@ <context>
    -<old line>
    +<new line>
    ...
    *** Move to: <new path>
    *** End Patch
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from enum import Enum


class PatchAction(Enum):
    ADD = "add"
    DELETE = "delete"
    UPDATE = "update"


@dataclass(frozen=True, slots=True)
class PatchHunk:
    """A single hunk within an update file."""

    old_lines: list[str] = field(default_factory=list)
    new_lines: list[str] = field(default_factory=list)
    context: str = ""


@dataclass(frozen=True, slots=True)
class PatchFile:
    """A file operation within a patch."""

    action: PatchAction
    path: str
    move_to: str | None = None
    hunks: list[PatchHunk] = field(default_factory=list)
    content: str = ""  # For add files


@dataclass(frozen=True, slots=True)
class ParseResult:
    """Result of parsing a patch."""

    ok: bool
    files: list[PatchFile] = field(default_factory=list)
    error: str | None = None


@dataclass(frozen=True, slots=True)
class ApplyResult:
    """Result of applying a patch to a file."""

    ok: bool
    content: str = ""
    error: str | None = None


def _normalize_line_endings(text: str) -> str:
    """Normalize line endings to LF."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _unified_header_path(line: str) -> str | None:
    """Extract a path from a unified ``---`` or ``+++`` header."""
    value = line[4:]
    if value.startswith('"'):
        try:
            parts = shlex.split(value, posix=True)
        except ValueError:
            return None
        if not parts:
            return None
        path = parts[0]
    else:
        path = value.split("\t", 1)[0].strip()
    if path == "/dev/null":
        return path
    if path.startswith(("a/", "b/")):
        path = path[2:]
    return path


def _parse_unified_diff(text: str) -> ParseResult | None:
    """Parse ordinary unified/Git diffs into the patch tool's file actions.

    Return ``None`` when the text does not look like a unified diff, allowing
    the caller to return the more helpful Codex-patch format error.
    """
    lines = text.split("\n")
    files: list[PatchFile] = []
    index = 0
    saw_header = False

    while index < len(lines):
        if lines[index].startswith("diff --git "):
            saw_header = True
            index += 1
            continue
        if not lines[index].startswith("--- "):
            index += 1
            continue

        saw_header = True
        old_path = _unified_header_path(lines[index])
        if old_path is None or index + 1 >= len(lines) or not lines[index + 1].startswith("+++ "):
            return ParseResult(ok=False, error="Malformed unified diff file headers.")
        new_path = _unified_header_path(lines[index + 1])
        if new_path is None:
            return ParseResult(ok=False, error="Malformed unified diff file headers.")
        if old_path == "/dev/null" and new_path == "/dev/null":
            return ParseResult(ok=False, error="Unified diff cannot use /dev/null for both paths.")

        action = (
            PatchAction.ADD
            if old_path == "/dev/null"
            else PatchAction.DELETE if new_path == "/dev/null" else PatchAction.UPDATE
        )
        path = new_path if action != PatchAction.DELETE else old_path
        index += 2
        hunks: list[PatchHunk] = []
        added_without_final_newline = False

        while index < len(lines):
            if lines[index].startswith("\\ No newline at end of file"):
                added_without_final_newline = True
                index += 1
                continue
            match = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", lines[index])
            if not match:
                if lines[index].startswith(("--- ", "diff --git ")):
                    break
                index += 1
                continue

            old_remaining = int(match.group(2) or "1")
            new_remaining = int(match.group(4) or "1")
            hunk = PatchHunk(context=lines[index][2:].strip())
            index += 1
            while old_remaining or new_remaining:
                if index >= len(lines):
                    return ParseResult(
                        ok=False, error="Unified diff hunk ended before its declared line counts."
                    )
                line = lines[index]
                if line.startswith("\\ No newline at end of file"):
                    added_without_final_newline = True
                    index += 1
                    continue
                if not line:
                    # In unified diffs, a blank context line still has a leading space.
                    return ParseResult(
                        ok=False,
                        error="Malformed unified diff hunk: context lines must start with a space.",
                    )
                marker, content = line[0], line[1:]
                if marker == " ":
                    hunk.old_lines.append(content)
                    hunk.new_lines.append(content)
                    old_remaining -= 1
                    new_remaining -= 1
                    added_without_final_newline = False
                elif marker == "-":
                    hunk.old_lines.append(content)
                    old_remaining -= 1
                elif marker == "+":
                    hunk.new_lines.append(content)
                    new_remaining -= 1
                    added_without_final_newline = False
                else:
                    return ParseResult(
                        ok=False,
                        error="Malformed unified diff hunk: expected a space, '+' or '-' line.",
                    )
                if old_remaining < 0 or new_remaining < 0:
                    return ParseResult(
                        ok=False,
                        error="Unified diff hunk contains more lines than its declared counts.",
                    )
                index += 1
            hunks.append(hunk)

        if action == PatchAction.ADD:
            content = "\n".join(line for hunk in hunks for line in hunk.new_lines)
            if hunks and not added_without_final_newline:
                content += "\n"
            files.append(PatchFile(action=action, path=path, content=content, hunks=hunks))
        else:
            files.append(PatchFile(action=action, path=path, hunks=hunks))

    if files:
        return ParseResult(ok=True, files=files)
    if saw_header:
        return ParseResult(ok=False, error="Unified diff contains no file headers.")
    return None


def parse_patch(patch_text: str) -> ParseResult:
    """Parse a Codex-style patch into a list of file operations.

    Args:
        patch_text: The patch text, potentially wrapped in *** Begin Patch / *** End Patch.

    Returns:
        ParseResult with ok=True and files list, or ok=False with error.
    """
    text = _normalize_line_endings(patch_text).strip()
    if not text:
        return ParseResult(ok=False, error="Empty patch")

    # Strip wrapper
    if text.startswith("*** Begin Patch"):
        text = text[len("*** Begin Patch") :].strip()
    if text.endswith("*** End Patch"):
        text = text[: -len("*** End Patch")].strip()

    files: list[PatchFile] = []
    current_file: PatchFile | None = None
    current_hunk: PatchHunk | None = None
    lines = text.split("\n")
    i = 0

    while i < len(lines):
        line = lines[i]

        if line.startswith("*** Add File:"):
            if current_file is not None:
                if current_hunk is not None:
                    current_file.hunks.append(current_hunk)
                    current_hunk = None
                files.append(current_file)
            path = line[len("*** Add File:") :].strip()
            current_file = PatchFile(action=PatchAction.ADD, path=path)
            current_hunk = None
            i += 1
            # Collect added lines
            added_lines: list[str] = []
            while i < len(lines) and not lines[i].startswith("***"):
                if lines[i].startswith("+"):
                    added_lines.append(lines[i][1:])
                elif lines[i].strip() == "":
                    added_lines.append("")
                i += 1
            current_file = PatchFile(
                action=PatchAction.ADD,
                path=path,
                content="\n".join(added_lines) + ("\n" if added_lines else ""),
            )
            continue

        elif line.startswith("*** Delete File:"):
            if current_file is not None:
                if current_hunk is not None:
                    current_file.hunks.append(current_hunk)
                    current_hunk = None
                files.append(current_file)
            path = line[len("*** Delete File:") :].strip()
            current_file = PatchFile(action=PatchAction.DELETE, path=path)
            current_hunk = None
            i += 1
            continue

        elif line.startswith("*** Update File:"):
            if current_file is not None:
                if current_hunk is not None:
                    current_file.hunks.append(current_hunk)
                    current_hunk = None
                files.append(current_file)
            path = line[len("*** Update File:") :].strip()
            current_file = PatchFile(action=PatchAction.UPDATE, path=path)
            current_hunk = None
            i += 1
            continue

        elif line.startswith("*** Move to:"):
            if current_file is not None:
                current_file = PatchFile(
                    action=current_file.action,
                    path=current_file.path,
                    move_to=line[len("*** Move to:") :].strip(),
                    hunks=current_file.hunks,
                    content=current_file.content,
                )
            i += 1
            continue

        elif line.startswith("@@"):
            if current_hunk is not None and current_file is not None:
                current_file.hunks.append(current_hunk)
            context = line[2:].strip()
            current_hunk = PatchHunk(context=context)
            i += 1
            continue

        elif current_hunk is not None:
            if line.startswith("-"):
                current_hunk.old_lines.append(line[1:])
            elif line.startswith("+"):
                current_hunk.new_lines.append(line[1:])
            elif line.startswith(" "):
                current_hunk.old_lines.append(line[1:])
                current_hunk.new_lines.append(line[1:])
            elif line.strip() == "":
                # Blank line in context
                current_hunk.old_lines.append("")
                current_hunk.new_lines.append("")
            i += 1
            continue

        else:
            i += 1
            continue

    # Finalize
    if current_file is not None:
        if current_hunk is not None:
            current_file.hunks.append(current_hunk)
        files.append(current_file)

    if not files:
        unified = _parse_unified_diff(text)
        if unified is not None:
            return unified
        return ParseResult(ok=False, error="No file operations found in patch")

    return ParseResult(ok=True, files=files)


def _find_match(content_lines: list[str], old_lines: list[str], start: int = 0) -> int:
    """Find the starting index where old_lines match content_lines.

    Tries exact match first, then trailing-whitespace-trimmed, then both-ends
    trimmed, then Unicode punctuation normalization.
    """
    if not old_lines:
        return start

    # Pass 1: exact match
    for idx in range(start, len(content_lines) - len(old_lines) + 1):
        if content_lines[idx : idx + len(old_lines)] == old_lines:
            return idx

    # Pass 2: trailing whitespace trimmed
    trimmed_old = [line.rstrip() for line in old_lines]
    for idx in range(start, len(content_lines) - len(old_lines) + 1):
        if [line.rstrip() for line in content_lines[idx : idx + len(old_lines)]] == trimmed_old:
            return idx

    # Pass 3: both ends trimmed
    stripped_old = [line.strip() for line in old_lines]
    for idx in range(start, len(content_lines) - len(old_lines) + 1):
        if [line.strip() for line in content_lines[idx : idx + len(old_lines)]] == stripped_old:
            return idx

    # Pass 4: Unicode punctuation → ASCII
    def _normalize_unicode(s: str) -> str:
        return (
            s.replace("\u2018", "'")
            .replace("\u2019", "'")
            .replace("\u201c", '"')
            .replace("\u201d", '"')
            .replace("\u2014", "-")
            .replace("\u2013", "-")
        )

    norm_old = [_normalize_unicode(line) for line in old_lines]
    for idx in range(start, len(content_lines) - len(old_lines) + 1):
        if [
            _normalize_unicode(line) for line in content_lines[idx : idx + len(old_lines)]
        ] == norm_old:
            return idx

    return -1


def apply_hunks(content: str, hunks: list[PatchHunk]) -> ApplyResult:
    """Apply a list of hunks to file content.

    Args:
        content: The original file content.
        hunks: List of PatchHunk to apply.

    Returns:
        ApplyResult with ok=True and new content, or ok=False with error.
    """
    if not hunks:
        return ApplyResult(ok=True, content=content)

    content_lines = content.split("\n")
    # Track if original ended with newline
    trailing_newline = content.endswith("\n")
    if trailing_newline:
        content_lines = content_lines[:-1]

    result_lines = list(content_lines)
    offset = 0

    for hunk in hunks:
        if not hunk.old_lines and not hunk.new_lines:
            continue

        # Find match position
        match_idx = _find_match(result_lines, hunk.old_lines, offset)
        if match_idx == -1:
            # Try from beginning if not found from offset
            match_idx = _find_match(result_lines, hunk.old_lines, 0)
            if match_idx == -1:
                return ApplyResult(
                    ok=False,
                    error=f"Could not find context for hunk: {hunk.context or '(no context)'}",
                )

        # Apply replacement
        end_idx = match_idx + len(hunk.old_lines)
        result_lines[match_idx:end_idx] = hunk.new_lines
        offset = match_idx + len(hunk.new_lines)

    new_content = "\n".join(result_lines)
    if trailing_newline:
        new_content += "\n"

    return ApplyResult(ok=True, content=new_content)


def apply_patch_to_file(original_content: str, patch_file: PatchFile) -> ApplyResult:
    """Apply a single PatchFile to file content.

    Args:
        original_content: The original file content.
        patch_file: The PatchFile to apply.

    Returns:
        ApplyResult with ok=True and new content, or ok=False with error.
    """
    if patch_file.action == PatchAction.ADD:
        return ApplyResult(ok=True, content=patch_file.content)

    if patch_file.action == PatchAction.DELETE:
        return ApplyResult(ok=True, content="")

    if patch_file.action == PatchAction.UPDATE:
        return apply_hunks(original_content, patch_file.hunks)

    # Keep a defensive fallback for malformed values supplied by untyped callers.
    return ApplyResult(ok=False, error=f"Unknown action: {patch_file.action}")  # type: ignore[unreachable]


__all__ = [
    "PatchAction",
    "PatchHunk",
    "PatchFile",
    "ParseResult",
    "ApplyResult",
    "parse_patch",
    "apply_hunks",
    "apply_patch_to_file",
]
