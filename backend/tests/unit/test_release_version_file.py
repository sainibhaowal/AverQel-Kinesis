import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / ".github/scripts/release-version-file.py"
pytestmark = pytest.mark.unit_no_db

CHANGELOG = """# Changelog

## [1.1.0](https://github.com/example/app/compare/v1.0.2...v1.1.0) (2026-12-20)

### Features

* add export button (abc1234)

## [1.0.2](https://github.com/example/app/releases/tag/v1.0.2) (2026-12-04)

Old section.
"""


def run_script(root, output):
    env = {**os.environ, "GITHUB_OUTPUT": str(output)}
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


@pytest.fixture
def version_tree(tmp_path):
    version = tmp_path / "version"
    version.mkdir()
    (version / "version.txt").write_text("1.1.0\n")
    (version / "CHANGELOG.md").write_text(CHANGELOG)
    (version / "v1.0.2.md").write_text("# AverQel Kinesis v1.0.2\n\nHistorical record.\n")
    (version / "v1.0.3.md").write_text(
        "# AverQel Kinesis v1.0.3\n\n<!-- generated-by: release-version-file -->\n\nStale.\n"
    )
    return tmp_path


def test_writes_version_file_and_removes_stale_generated_file(version_tree):
    output = version_tree / "github-output.txt"
    result = run_script(version_tree, output)
    assert result.returncode == 0, result.stderr
    generated = (version_tree / "version" / "v1.1.0.md").read_text(encoding="utf-8")
    assert generated.startswith("# AverQel Kinesis v1.1.0\n")
    assert "## [1.1.0]" in generated
    assert "add export button" in generated
    assert "## [1.0.2]" not in generated
    assert not (version_tree / "version" / "v1.0.3.md").exists()
    assert (
        (version_tree / "version" / "v1.0.2.md")
        .read_text(encoding="utf-8")
        .startswith("# AverQel Kinesis v1.0.2")
    )
    assert "version=1.1.0" in output.read_text(encoding="utf-8")
    assert "changed=true" in output.read_text(encoding="utf-8")


def test_second_run_is_unchanged(version_tree):
    output = version_tree / "github-output.txt"
    assert run_script(version_tree, output).returncode == 0
    output.write_text("")
    result = run_script(version_tree, output)
    assert result.returncode == 0, result.stderr
    assert "changed=false" in output.read_text(encoding="utf-8")


def test_missing_section_fails(version_tree):
    (version_tree / "version" / "version.txt").write_text("9.9.9\n")
    result = run_script(version_tree, version_tree / "github-output.txt")
    assert result.returncode != 0
