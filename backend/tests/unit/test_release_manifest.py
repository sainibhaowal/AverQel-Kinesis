import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / ".github/scripts/release-files.py"
SPEC = importlib.util.spec_from_file_location("release_files", SCRIPT)
release_files = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release_files)
pytestmark = pytest.mark.unit_no_db


def run_release(root, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def candidate(tmp_path):
    (tmp_path / "applications/desktop").mkdir(parents=True)
    (tmp_path / "CHANGELOGS").mkdir()
    (tmp_path / ".release-manifest.json").write_text(json.dumps({"version": "1.1.0"}))
    (tmp_path / "applications/desktop/package.json").write_text(json.dumps({"version": "1.1.0"}))
    (tmp_path / "applications/desktop/pyproject.toml").write_text('[project]\nversion = "1.1.0"\n')
    (tmp_path / "CHANGELOGS/v1.1.0.md").write_text(
        release_files.render_release("v1.1.0", "v1.0.2", "a" * 40, "b" * 40, [], [], "example/app")
    )
    (tmp_path / "CHANGELOGS/CHANGELOG.md").write_text(
        "# Changelog index\n\n| [v1.1.0.md](v1.1.0.md) |\n"
    )
    return tmp_path


def test_notes_reuse_the_version_file_verbatim(candidate):
    result = run_release(candidate, "notes", "v1.1.0")
    assert result.returncode == 0, result.stderr
    assert result.stdout == (candidate / "CHANGELOGS/v1.1.0.md").read_text()


@pytest.mark.parametrize("tag", ["v1.01.0", "v1.0.2", "--help\n", "v1.1.0-rc.1"])
def test_notes_reject_tags_outside_the_reviewed_version(candidate, tag):
    assert run_release(candidate, "notes", tag).returncode != 0


def test_notes_reject_stale_packaging_metadata(candidate):
    (candidate / "applications/desktop/pyproject.toml").write_text('[project]\nversion = "1.0.2"\n')
    result = run_release(candidate, "notes", "v1.1.0")
    assert result.returncode != 0
    assert "desktop versions must match" in result.stderr


def test_notes_require_a_version_file(candidate):
    (candidate / "CHANGELOGS/v1.1.0.md").unlink()
    assert run_release(candidate, "notes", "v1.1.0").returncode != 0


def test_notes_require_the_index_to_link_to_the_version_file(candidate):
    (candidate / "CHANGELOGS/CHANGELOG.md").write_text("# Changelog index\n")
    assert run_release(candidate, "notes", "v1.1.0").returncode != 0


def test_notes_reject_an_empty_release_section(candidate):
    notes = candidate / "CHANGELOGS/v1.1.0.md"
    notes.write_text(
        notes.read_text().replace(
            "This release includes 0 merged pull request(s) and 0 source commit(s) since `v1.0.2`.\n",
            "",
        )
    )
    result = run_release(candidate, "notes", "v1.1.0")
    assert result.returncode != 0
    assert "empty release section" in result.stderr


def test_semver_uses_merged_pr_conventional_titles_and_breaking_changes():
    pull_requests = [
        {"title": "fix: repair startup", "labels": [], "body": ""},
        {"title": "add(desktop): add package support", "labels": [], "body": ""},
    ]
    assert release_files.next_version((1, 0, 2), pull_requests) == (1, 1, 0)
    pull_requests[0]["body"] = "BREAKING CHANGE: old config is removed"
    assert release_files.next_version((1, 0, 2), pull_requests) == (2, 0, 0)


def test_release_record_groups_merged_prs_and_lists_all_source_commits():
    pull_requests = [
        {
            "number": 18,
            "title": "feat: add local export",
            "html_url": "https://github.com/example/app/pull/18",
            "body": "Export a workspace archive.",
            "labels": [],
        },
        {
            "number": 19,
            "title": "fix: prevent import crash",
            "html_url": "https://github.com/example/app/pull/19",
            "body": "",
            "labels": [],
        },
    ]
    notes = release_files.render_release(
        "v1.1.0",
        "v1.0.2",
        "b" * 40,
        "a" * 40,
        pull_requests,
        ["| 2026-12-09 | [`abcdef12`](https://example.com/commit/abcdef12) | fix: test |"],
        "example/app",
    )
    assert "## New Features" in notes and "Export a workspace archive." in notes
    assert "## Bug Fixes" in notes and "prevent import crash" in notes
    assert "## Security Changes" not in notes
    assert "## Performance Changes" not in notes
    assert "## Known Limitations" not in notes
    assert "## Source commits (1)" in notes
    assert "No details were reported" not in notes


def test_release_record_includes_structured_topics_without_truncating_pr_details():
    long_detail = "Compatibility details " + ("x" * 1800)
    body = """## Documentation and release notes
- **User-facing release summary:** Adds a configurable local export.
- **Release highlights:** Export can be encrypted.
- **New features:** Export format is configurable.
- **Migrations and compatibility:** Compatibility details are documented.
- **Testing and verification:** Unit and desktop smoke checks passed.
- **Known limitations:** Older exports are not importable.
""".replace("Compatibility details are documented.", long_detail)
    details = release_files.release_details(body)
    assert details["features"] == "Export format is configurable."
    assert details["compatibility"].endswith(long_detail)
    assert len(details["compatibility"]) > 1600
    assert details["testing"] == "Unit and desktop smoke checks passed."


def test_release_record_adds_other_topics_only_when_prs_report_them():
    pull_request = {
        "number": 27,
        "title": "chore: improve local startup diagnostics",
        "html_url": "https://github.com/example/app/pull/27",
        "body": """- **Release impact:** Operators can diagnose startup failures locally.
- **Improvements:** Adds actionable diagnostics.
- **Upgrade notes:** No manual upgrade step is required.
- **Dependencies:** None / Describe
- **Maintenance:** None / Describe
- **Verification:** Unit tests passed.
""",
        "labels": [],
    }
    notes = release_files.render_release(
        "v1.1.0", "v1.0.2", "b" * 40, "a" * 40, [pull_request], [], "example/app"
    )
    assert "## Release Impact" in notes
    assert "## Improvements" in notes
    assert "## Upgrade Notes" in notes
    assert "## Testing and Verification" in notes
    assert "## Maintenance" in notes
    assert "## Dependencies" not in notes
    assert "No details were reported" not in notes


def test_pr_release_template_uses_the_same_ordered_headings_as_the_changelog():
    template = (ROOT / ".github/PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8")
    release_block = template.split("## Release Notes\n", maxsplit=1)[1].split(
        "\n## Completion checklist", maxsplit=1
    )[0]
    template_headings = re.findall(r"(?m)^### (.+)$", release_block)
    expected_headings = [name for name, _ in release_files.RELEASE_SECTIONS]
    assert template_headings == expected_headings


def test_release_details_read_matching_headings_and_ignore_other_pr_sections():
    body = """## Change summary
Improve local startup diagnostics.

## Security and privacy review
This is PR review information, not a release security change.

## Release Notes
### Release Summary
None / Describe

### Improvements
Adds clearer local startup errors.

### Security Changes
None / Describe

## Completion checklist
- [x] Tests passed.
"""
    details = release_files.release_details(body)
    assert details == {
        "release_summary": "Improve local startup diagnostics.",
        "improvements": "Adds clearer local startup errors.",
    }


def test_release_categories_put_breaking_prs_first():
    pull_request = {
        "title": "feat!: change the local API contract",
        "labels": [],
        "body": "",
    }
    assert release_files.category_for(pull_request) == "Breaking Changes"


def test_merged_pr_selection_requires_its_merge_commit_in_the_release_range():
    pull_requests = [
        {"number": 21, "merged_at": "2026-12-01", "merge_commit_sha": "in-range"},
        {"number": 22, "merged_at": "2026-12-02", "merge_commit_sha": "older-range"},
        {"number": 23, "merged_at": None, "merge_commit_sha": "in-range"},
    ]
    selected = release_files.select_merged_pull_requests(pull_requests, {"in-range"})
    assert [pr["number"] for pr in selected] == [21]


def test_release_build_resolves_only_the_matching_merged_release_pr():
    pull_requests = [
        {
            "number": 31,
            "title": "chore(release): prepare v1.1.0",
            "merged_at": "2026-12-09",
            "merge_commit_sha": "release-sha",
            "base": {"ref": "main"},
        },
        {
            "number": 32,
            "title": "chore(release): prepare v1.2.0",
            "merged_at": "2026-12-09",
            "merge_commit_sha": "other-sha",
            "base": {"ref": "main"},
        },
        {
            "number": 33,
            "title": "chore(release): prepare v1.1.0",
            "merged_at": None,
            "merge_commit_sha": "unmerged-sha",
            "base": {"ref": "main"},
        },
    ]
    release_pr = release_files.matching_release_pr(pull_requests, "v1.1.0")
    assert release_pr["number"] == 31


def test_automatic_release_ignores_non_release_merges(monkeypatch, tmp_path):
    monkeypatch.setattr(release_files, "closed_pull_requests", lambda *_: [])
    result = release_files.release_source_for_commit(tmp_path, "example/app", "a" * 40)
    assert result == {"release": False, "source_sha": "a" * 40}


def test_automatic_release_resolves_tag_only_from_release_pr_for_ci_commit(monkeypatch, tmp_path):
    source_sha = "a" * 40
    release_pr = {
        "number": 45,
        "title": "chore(release): prepare v1.1.0",
        "merged_at": "2026-12-09T12:00:00Z",
        "merge_commit_sha": source_sha,
        "base": {"ref": "main"},
    }
    monkeypatch.setattr(release_files, "closed_pull_requests", lambda *_: [release_pr])
    monkeypatch.setattr(
        release_files,
        "release_source",
        lambda *_: {"tag": "v1.1.0", "source_sha": source_sha, "pull_request": 45},
    )
    result = release_files.release_source_for_commit(tmp_path, "example/app", source_sha)
    assert result == {
        "tag": "v1.1.0",
        "source_sha": source_sha,
        "pull_request": 45,
        "release": True,
    }


def test_baseline_uses_pinned_commit_when_historical_tag_is_missing(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "baseline.txt").write_text("baseline")
    subprocess.run(["git", "-C", str(tmp_path), "add", "baseline.txt"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(tmp_path),
            "-c",
            "user.name=Release Test",
            "-c",
            "user.email=release-test@example.invalid",
            "commit",
            "-qm",
            "baseline",
        ],
        check=True,
    )
    commit = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    manifest = {"version": "1.0.2", "baseline_commit": commit}
    assert release_files.resolve_baseline(tmp_path, manifest) == ("v1.0.2", commit)
    subprocess.run(["git", "-C", str(tmp_path), "tag", "v1.0.2"], check=True)
    assert release_files.resolve_baseline(tmp_path, manifest) == ("v1.0.2", "v1.0.2")


def test_version_update_keeps_manifest_and_both_desktop_versions_in_sync(candidate):
    release_files.update_versions(candidate, (1, 1, 1))
    assert json.loads((candidate / ".release-manifest.json").read_text())["version"] == "1.1.1"
    assert (
        json.loads((candidate / "applications/desktop/package.json").read_text())["version"]
        == "1.1.1"
    )
    assert 'version = "1.1.1"' in (candidate / "applications/desktop/pyproject.toml").read_text()


def test_index_lists_version_files_without_release_body_content(tmp_path):
    changelog = tmp_path / "CHANGELOGS"
    changelog.mkdir()
    (changelog / "v1.0.2.md").write_text(
        "# AverQel Kinesis v1.0.2\n\n**Tagged:** 2026-12-01\n\nFull notes"
    )
    (changelog / "v1.1.0.md").write_text(
        "# AverQel Kinesis v1.1.0\n\n**Prepared:** 2026-12-09\n\nFull notes"
    )
    index = release_files.render_index(changelog, "example/app")
    assert "[v1.1.0.md](v1.1.0.md)" in index
    assert "[v1.0.2.md](v1.0.2.md)" in index
    assert (
        "| `v1.1.0` | 2026-12-09 | [v1.1.0](https://github.com/example/app/releases/tag/v1.1.0) |"
        in index
    )
    assert "Full notes" not in index


def test_stage_only_the_expected_files_and_verify_all_downloads(tmp_path):
    output = tmp_path / "applications/desktop/release"
    output.mkdir(parents=True)
    (output / "unpacked").mkdir()
    (output / "metadata.yml").write_text("ignored")
    for platform, extensions in {
        "linux": ["deb", "rpm", "AppImage"],
        "windows": ["exe"],
    }.items():
        for arch in ("x64", "arm64"):
            for extension in extensions:
                (output / f"package.{extension}").write_bytes(f"{platform}/{arch}".encode())
            result = run_release(tmp_path, "stage", platform, arch)
            assert result.returncode == 0, result.stderr
            for extension in extensions:
                (output / f"package.{extension}").unlink()
    candidate = tmp_path
    (candidate / "CHANGELOGS").mkdir()
    (candidate / ".release-manifest.json").write_text(json.dumps({"version": "1.1.0"}))
    (candidate / "applications/desktop/package.json").write_text(json.dumps({"version": "1.1.0"}))
    (candidate / "applications/desktop/pyproject.toml").write_text('[project]\nversion = "1.1.0"\n')
    (candidate / "CHANGELOGS/v1.1.0.md").write_text(
        release_files.render_release("v1.1.0", "v1.0.2", "a" * 40, "b" * 40, [], [], "example/app")
    )
    (candidate / "CHANGELOGS/CHANGELOG.md").write_text("[v1.1.0.md](v1.1.0.md)\n")
    subprocess.run(["git", "init", "-q", str(candidate)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(candidate),
            "add",
            ".release-manifest.json",
            "applications/desktop/package.json",
            "applications/desktop/pyproject.toml",
            "CHANGELOGS/v1.1.0.md",
            "CHANGELOGS/CHANGELOG.md",
        ],
        check=True,
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(candidate),
            "-c",
            "user.name=Release Test",
            "-c",
            "user.email=release-test@example.invalid",
            "commit",
            "-qm",
            "release fixture",
        ],
        check=True,
    )
    source_sha = subprocess.run(
        ["git", "-C", str(candidate), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    result = run_release(
        tmp_path,
        "metadata",
        "v1.1.0",
        source_sha,
        "example/app",
        "release-assets",
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "release-assets/CHANGELOG-v1.1.0.md").read_bytes() == (
        candidate / "CHANGELOGS/v1.1.0.md"
    ).read_bytes()
    result = run_release(tmp_path, "checksums", "release-assets")
    assert result.returncode == 0, result.stderr
    checksums = (tmp_path / "release-assets/SHA256SUMS").read_text().splitlines()
    assert len(checksums) == 12
    digest = hashlib.sha256(b"linux/arm64").hexdigest()
    assert f"{digest}  AverQel-Kinesis-linux-arm64.AppImage" in checksums
    assert run_release(tmp_path, "verify", "release-assets", "v1.1.0").returncode == 0
    manifest = json.loads((tmp_path / "release-assets/release-manifest.json").read_text())
    assert manifest["source_commit"] == source_sha
    assert manifest["version"] == "1.1.0"
    assert len(manifest["assets"]) == 11
    (tmp_path / "release-assets/AverQel-Kinesis-linux-x64.deb").write_bytes(b"tampered")
    assert run_release(tmp_path, "verify", "release-assets", "v1.1.0").returncode != 0
    (tmp_path / "release-assets/AverQel-Kinesis-windows-x64.exe").unlink()
    assert run_release(tmp_path, "checksums", "release-assets").returncode != 0


def test_staging_rejects_duplicate_installers(tmp_path):
    output = tmp_path / "applications/desktop/release"
    output.mkdir(parents=True)
    for name in ("first.exe", "second.exe"):
        (output / name).write_bytes(b"installer")
    assert run_release(tmp_path, "stage", "windows", "x64").returncode != 0


def test_desktop_pnpm_approves_only_the_reviewed_installer_build_script():
    policy = (ROOT / "applications/desktop/pnpm-workspace.yaml").read_text(encoding="utf-8")
    assert yaml.safe_load(policy) == {
        "packages": ["."],
        "allowBuilds": {"electron-winstaller": True},
    }
