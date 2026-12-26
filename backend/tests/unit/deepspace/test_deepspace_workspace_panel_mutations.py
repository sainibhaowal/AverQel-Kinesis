"""Safety checks for the workspace panel's local file operations."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import HTTPException

from app.deepspace.api.workspace.routes import (
    _copy_workspace_entry,
    _workspace_mutation_path,
)

pytestmark = pytest.mark.unit_no_db


def test_workspace_entry_paths_reject_escape_and_symlinks(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "note.txt").write_text("safe", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("private", encoding="utf-8")
    (root / "linked.txt").symlink_to(outside)

    assert _workspace_mutation_path(root, "note.txt").read_text(encoding="utf-8") == "safe"
    for unsafe in ("../outside.txt", str(outside), "linked.txt"):
        with pytest.raises(HTTPException):
            _workspace_mutation_path(root, unsafe)


def test_pasting_a_file_uses_a_unique_name_and_keeps_source(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    source = root / "report.tar.gz"
    source.write_bytes(b"workspace data")
    (root / "report.tar (copy).gz").write_bytes(b"older copy")

    copied = _copy_workspace_entry(source, root)

    assert copied.name == "report.tar (copy 2).gz"
    assert copied.read_bytes() == b"workspace data"
    assert source.read_bytes() == b"workspace data"


def test_pasting_a_folder_copies_its_tree_and_rejects_recursive_destination(
    tmp_path: Path,
) -> None:
    root = tmp_path / "workspace"
    source = root / "project"
    child = source / "src"
    child.mkdir(parents=True)
    (child / "main.py").write_text("print('ok')", encoding="utf-8")

    copied = _copy_workspace_entry(source, root)
    assert (copied / "src" / "main.py").read_text(encoding="utf-8") == "print('ok')"

    with pytest.raises(HTTPException) as error:
        _copy_workspace_entry(source, child)
    assert error.value.status_code == 400


def test_pasting_a_folder_with_a_symlink_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    source = root / "project"
    source.mkdir(parents=True)
    outside = tmp_path / "outside.txt"
    outside.write_text("private", encoding="utf-8")
    (source / "linked.txt").symlink_to(outside)

    with pytest.raises(HTTPException) as error:
        _copy_workspace_entry(source, root)
    assert error.value.status_code == 400
    assert list(root.iterdir()) == [source]
