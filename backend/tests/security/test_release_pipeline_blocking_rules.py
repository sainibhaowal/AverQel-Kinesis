import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3] / ".github/workflows"
REPO_ROOT = ROOT.parent.parent
pytestmark = pytest.mark.unit_no_db


def workflow(name):
    return yaml.load((ROOT / name).read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def test_pull_request_ci_aggregates_all_required_jobs():
    ci = workflow("ci.yml")
    assert set(ci["on"]) == {"pull_request"}
    assert ci["on"]["pull_request"]["branches"] == ["main"]
    assert ci["permissions"] == {"contents": "read"}
    jobs = ci["jobs"]
    gate = jobs["ci-passed"]
    assert gate["name"] == "CI Passed"
    assert set(gate["needs"]) == set(jobs) - {"ci-passed"}
    assert {"browser-e2e", "packaged-desktop-backend", "windows-native-runtime"} <= set(jobs)


def test_ci_skips_full_jobs_for_release_please_events():
    ci = workflow("ci.yml")
    jobs = ci["jobs"]
    for name, job in jobs.items():
        if name == "ci-passed":
            continue
        condition = job.get("if", "")
        assert "startsWith(github.head_ref, 'release-please--')" in condition, name
        assert "'chore(main): release'" in condition, name
        assert "'release-please--branches--main'" in condition, name
    gate = jobs["ci-passed"]
    assert gate["if"] == "always()"
    step = gate["steps"][0]
    assert step["env"]["HEAD_REF"] == "${{ github.head_ref }}"
    assert "HEAD_COMMIT_MESSAGE" in step["env"]
    run = step["run"]
    assert "is_release_please" in run
    assert "head_ref.startswith('release-please--')" in run
    assert "release-please--branches--main" in run


def test_official_release_please_basic_workflow():
    release = workflow("release-please.yml")
    assert release["name"] == "release-please"
    assert set(release["on"]) == {"workflow_dispatch"}
    assert release["permissions"] == {
        "contents": "write",
        "issues": "write",
        "pull-requests": "write",
    }
    assert release["jobs"]["release-please"]["runs-on"] == "ubuntu-24.04"
    assert release["concurrency"] == {
        "group": "release-please-main",
        "cancel-in-progress": "false",
    }
    steps = release["jobs"]["release-please"]["steps"]
    assert len(steps) == 5
    assert steps[0]["uses"] == (
        "googleapis/release-please-action@5c625bfb5d1ff62eadeeb3772007f7f66fdcf071"
    )
    # Manifest mode: no release-type input (it would override the config file).
    assert "with" not in steps[0]
    assert steps[0]["id"] == "release"
    runs = [step.get("run", "") for step in steps]
    assert any("release-version-file.py" in run for run in runs)
    assert any(
        step.get("with", {}).get("ref") == "${{ steps.release-pr.outputs.branch }}"
        for step in steps
    )


def test_release_please_config_uses_version_folder():
    assert not (ROOT / "source-release.yml").exists()
    assert not (ROOT / "release-build.yml").exists()
    assert not (REPO_ROOT / ".release-manifest.json").exists()
    config = json.loads((REPO_ROOT / "release-please-config.json").read_text(encoding="utf-8"))
    # First run must only consider commits after the existing v1.0.2 tag.
    assert config["bootstrap-sha"] == "c91bed882527342e5ed7743df25869882147005e"
    package = config["packages"]["."]
    assert package["release-type"] == "simple"
    assert package["changelog-path"] == "version/CHANGELOG.md"
    assert package["version-file"] == "version/version.txt"
    assert package["include-component-in-tag"] is False
    assert package["separate-pull-requests"] is True
    assert package["extra-files"] == [
        {
            "type": "json",
            "path": "applications/desktop/package.json",
            "jsonpath": "$.version",
        },
        {
            "type": "toml",
            "path": "applications/desktop/pyproject.toml",
            "jsonpath": "project.version",
        },
    ]


def test_simple_strategy_version_files_exist():
    version = (REPO_ROOT / "version" / "version.txt").read_text(encoding="utf-8").strip()
    assert re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", version)
    changelog = (REPO_ROOT / "version" / "CHANGELOG.md").read_text(encoding="utf-8")
    assert changelog.startswith("# Changelog")
    manifest = json.loads((REPO_ROOT / ".release-please-manifest.json").read_text(encoding="utf-8"))
    assert manifest == {".": version}
    assert not (REPO_ROOT / "version.txt").exists()
    assert not (REPO_ROOT / "CHANGELOG.md").exists()


def test_desktop_build_checks_all_four_installers_before_upload():
    desktop = workflow("desktop-release.yml")
    assert set(desktop["on"]) == {"workflow_dispatch"}
    assert desktop["permissions"] == {"contents": "read"}
    jobs = desktop["jobs"]
    assert set(jobs) == {"resolve", "build", "attach"}
    assert jobs["resolve"]["outputs"]["tag"] == "${{ steps.latest.outputs.tag }}"
    assert jobs["resolve"]["outputs"]["sha"] == "${{ steps.latest.outputs.sha }}"
    assert jobs["build"]["needs"] == "resolve"
    assert jobs["attach"]["needs"] == ["resolve", "build"]
    assert jobs["attach"]["permissions"] == {"contents": "write"}
    attach_runs = [step.get("run", "") for step in jobs["attach"]["steps"]]
    assert any("gh release upload" in run for run in attach_runs)
    assert any("release-files.py manifest" in run for run in attach_runs)
    assert any("release-files.py checksums" in run for run in attach_runs)
    assert any("git archive" in run for run in attach_runs)
    build = jobs["build"]
    assert build["steps"][0]["with"]["ref"] == "${{ needs.resolve.outputs.tag }}"
    assert {
        (item["platform"], item["arch"]) for item in build["strategy"]["matrix"]["include"]
    } == {
        ("linux", "x64"),
        ("linux", "arm64"),
        ("windows", "x64"),
        ("windows", "arm64"),
    }
    steps = build["steps"]
    assert "smoke-linux-installers.sh" in steps[-3]["run"]
    assert "smoke-windows-installer.ps1" in steps[-2]["run"]
    assert steps[-1]["with"]["path"] == "release-assets/"
