from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit_no_db

VERSIONS_DIR = Path(__file__).resolve().parents[2] / "alembic" / "versions"
MIGRATION_FILENAME = re.compile(r"^\d{8}_\d{4}_[a-z0-9_]+\.py$")


def _module_assignments(path: Path) -> dict[str, object]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    assignments: dict[str, object] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue

        for target in targets:
            if isinstance(target, ast.Name) and target.id in {"revision", "down_revision"}:
                assignments[target.id] = ast.literal_eval(node.value)
    return assignments


def test_migration_filenames_follow_the_readable_date_sequence_convention() -> None:
    files = sorted(VERSIONS_DIR.glob("*.py"))

    assert files
    assert all(MIGRATION_FILENAME.fullmatch(path.name) for path in files)


def test_migration_revision_graph_has_one_head_and_no_missing_parents() -> None:
    files = sorted(VERSIONS_DIR.glob("*.py"))
    revisions: dict[str, Path] = {}
    parents: dict[str, tuple[str, ...]] = {}

    for path in files:
        assignments = _module_assignments(path)
        revision = assignments["revision"]
        down_revision = assignments.get("down_revision")
        assert isinstance(revision, str), path.name
        assert revision not in revisions, f"duplicate revision {revision}"
        revisions[revision] = path
        if isinstance(down_revision, str):
            parents[revision] = (down_revision,)
        elif isinstance(down_revision, tuple):
            assert all(isinstance(parent, str) for parent in down_revision), path.name
            parents[revision] = down_revision
        else:
            assert down_revision is None, path.name
            parents[revision] = ()

    missing = sorted(
        {parent for values in parents.values() for parent in values if parent not in revisions}
    )
    referenced = {parent for values in parents.values() for parent in values}
    heads = sorted(set(revisions) - referenced)

    assert not missing
    assert len(heads) == 1
