from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3] / ".github/workflows"
pytestmark = pytest.mark.unit_no_db


def workflow(name):
    return yaml.load((ROOT / name).read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def test_pull_request_ci_aggregates_all_required_jobs():
    ci = workflow("ci.yml")
    assert ci["on"]["pull_request"]["branches"] == ["main"]
    assert ci["permissions"] == {"contents": "read"}
    jobs = ci["jobs"]
    gate = jobs["ci-passed"]
    assert gate["name"] == "CI Passed"
    assert set(gate["needs"]) == set(jobs) - {"ci-passed"}
    assert {"browser-e2e", "packaged-desktop-backend", "windows-native-runtime"} <= set(jobs)


def test_preparation_opens_a_reviewable_release_pr_without_publishing():
    release = workflow("source-release.yml")
    assert set(release["on"]) == {"workflow_dispatch"}
    assert set(release["jobs"]) == {"prepare"}
    prepare = release["jobs"]["prepare"]
    assert "refs/heads/main" in prepare["if"]
    script = "\n".join(step.get("run", "") for step in prepare["steps"])
    assert "release-files.py prepare" in script
    assert "gh pr create" in script
    assert 'git push --set-upstream origin "$branch"' in script
    assert "gh release create" not in script
    assert "release-build.yml" not in script
    assert ".release-manifest.json" in script
    assert '"CHANGELOGS/$RELEASE_TAG.md"' in script


def test_release_build_starts_after_successful_main_ci_and_keeps_manual_retry():
    release = workflow("release-build.yml")
    assert set(release["on"]) == {"workflow_run", "workflow_dispatch"}
    assert release["on"]["workflow_run"]["workflows"] == ["CI"]
    assert release["on"]["workflow_run"]["branches"] == ["main"]
    assert release["on"]["workflow_run"]["types"] == ["completed"]
    assert release["on"]["workflow_dispatch"]["inputs"]["tag"]["required"] == "true"
    jobs = release["jobs"]
    assert "workflow_run.conclusion == 'success'" in jobs["validate"]["if"]
    assert "workflow_run.event == 'push'" in jobs["validate"]["if"]
    assert "workflow_run.head_branch == 'main'" in jobs["validate"]["if"]
    source_step = jobs["validate"]["steps"][1]
    assert "release-files.py source-commit" in source_step["run"]
    assert 'release-files.py source "$RELEASE_TAG"' in source_step["run"]
    assert 'echo "is_release=false"' in source_step["run"]
    ci_gate = jobs["validate"]["steps"][-1]["run"]
    assert "event=push" in ci_gate
    assert 'head_sha="$SOURCE_SHA"' in ci_gate
    assert '"$conclusion" == success' in ci_gate
    assert "seq 1 180" in ci_gate and "Timed out waiting" in ci_gate
    assert jobs["desktop"]["needs"] == "validate"
    assert jobs["desktop"]["if"] == "needs.validate.outputs.is_release == 'true'"
    assert jobs["desktop"]["with"]["ref"] == "${{ needs.validate.outputs.source_sha }}"
    assert jobs["desktop"]["permissions"] == {"contents": "read"}
    assert set(jobs["publish"]["needs"]) == {"validate", "desktop"}
    steps = jobs["publish"]["steps"]
    assert "checksums release-assets" in steps[-2]["run"]
    assert 'metadata "$RELEASE_TAG" "$SOURCE_SHA"' in steps[-2]["run"]
    assert 'verify release-assets "$RELEASE_TAG"' in steps[-2]["run"]
    assert 'cmp --silent "CHANGELOGS/$RELEASE_TAG.md"' in steps[-2]["run"]
    assert "release-manifest.json" in steps[-2]["run"] or "metadata" in steps[-2]["run"]
    assert steps[-1]["run"].index("gh release upload") < steps[-1]["run"].index("--draft=false")
    assert "gh release create" in steps[-1]["run"] and "--draft " in steps[-1]["run"]
    assert '--target "$SOURCE_SHA"' in steps[-1]["run"]
    assert "pull_request" not in release["on"]


def test_auto_release_only_accepts_ci_success_on_main_push():
    release = workflow("release-build.yml")
    gate = release["jobs"]["validate"]["if"]
    assert "github.event.workflow_run.event == 'push'" in gate
    assert "github.event.workflow_run.conclusion == 'success'" in gate
    assert "github.event.workflow_run.head_branch == 'main'" in gate
    assert "github.event_name == 'workflow_dispatch'" in gate


def test_desktop_build_checks_all_four_installers_before_upload():
    desktop = workflow("desktop-release.yml")
    assert set(desktop["on"]) == {"workflow_dispatch", "workflow_call"}
    assert desktop["on"]["workflow_call"]["inputs"]["ref"]["required"] == "false"
    assert desktop["permissions"] == {"contents": "read"}
    build = desktop["jobs"]["build"]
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
