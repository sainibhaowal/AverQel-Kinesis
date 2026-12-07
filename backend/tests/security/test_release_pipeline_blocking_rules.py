from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
pytestmark = pytest.mark.unit_no_db


def test_desktop_workflow_keeps_tag_release_and_artifact_only_modes() -> None:
    workflow = (ROOT / ".github/workflows/desktop-packaging.yml").read_text(encoding="utf-8")

    assert "workflow_dispatch:" in workflow
    assert "push:\n    tags:" in workflow
    assert "\n  pull_request:" not in workflow
    assert "permissions:\n  contents: read" in workflow
    assert "uses: actions/upload-artifact@v4" in workflow
    assert "uses: softprops/action-gh-release@v2" in workflow
    assert "if: github.event_name == 'push'" in workflow
    assert "Stamp desktop package version from release tag" in workflow
    assert 'node .github/scripts/stamp-desktop-version.mjs "${RELEASE_TAG#v}"' in workflow
    assert "|| true" not in workflow
    assert "deploy-vps" not in workflow
    assert not (ROOT / ".github/workflows/desktop-artifacts.yml").exists()


def test_desktop_dispatch_can_attach_signed_build_to_existing_source_release() -> None:
    workflow = (ROOT / ".github/workflows/desktop-packaging.yml").read_text(encoding="utf-8")

    assert "release_tag:" in workflow
    assert "validate-desktop-release-target.py" in workflow
    assert "ref: ${{ needs.validate.outputs.release_tag || github.ref }}" in workflow
    assert "Publishing to an existing release must be dispatched from protected main." in workflow
    assert "Publishing to an existing release requires platform=all and arch=all." in workflow
    assert "name: Attach desktop installers to the source release" in workflow
    assert 'gh release upload "$RELEASE_TAG" artifacts/*' in workflow
    assert 'gh release edit "$RELEASE_TAG"' in workflow
    assert "--latest" in workflow
    assert "--clobber" not in workflow
    assert "mark-desktop-release-published.py" in workflow


def test_source_release_publishes_notes_and_opens_repository_changelog_pr() -> None:
    source_workflow_path = ROOT / ".github/workflows/source-release.yml"
    source_workflow = source_workflow_path.read_text(encoding="utf-8")
    desktop_workflow = (ROOT / ".github/workflows/desktop-packaging.yml").read_text(
        encoding="utf-8"
    )

    assert "workflow_dispatch:" in source_workflow
    assert "default: preview" in source_workflow
    assert "options:\n          - preview\n          - publish" in source_workflow
    assert "if: github.ref == 'refs/heads/main'" in source_workflow
    assert "contents: write" in source_workflow
    assert "softprops/action-gh-release@v3" in source_workflow
    assert "tag_name: ${{ needs.plan.outputs.tag }}" in source_workflow
    assert "target_commitish: ${{ github.sha }}" in source_workflow
    assert "repos/${GITHUB_REPOSITORY}/releases/generate-notes" in source_workflow
    assert "configuration_file_path=.github/release.yml" in source_workflow
    assert "backfill-release-labels.py" in source_workflow
    assert "prepare-release-notes.py" in source_workflow
    assert "CHANGELOG-${{ needs.plan.outputs.tag }}.md" in source_workflow
    assert "name: source-release-${{ needs.plan.outputs.tag }}" in source_workflow
    assert "## Generated source release notes: $RELEASE_TAG" in source_workflow
    assert "generate_release_notes: true" not in source_workflow
    assert "make_latest: false" in source_workflow
    assert "files: release-output/CHANGELOG-${{ needs.plan.outputs.tag }}.md" in source_workflow
    assert "name: Create annotated version tag" in source_workflow
    assert '"repos/${GITHUB_REPOSITORY}/git/tags"' in source_workflow
    assert "peter-evans/create-pull-request@v7" in source_workflow
    assert "name: Prepare the versioned repository changelog" in source_workflow
    assert '--changelog-output "main-checkout/CHANGELOGS/${RELEASE_TAG}.md"' in source_workflow
    assert "--index main-checkout/CHANGELOGS/CHANGELOG.md" in source_workflow
    assert "ref: main" in source_workflow
    assert "main advanced after this release run started" in source_workflow
    assert "CHANGELOGS/${{ needs.plan.outputs.tag }}.md" in source_workflow
    assert "CHANGELOGS/CHANGELOG.md" in source_workflow
    assert "Run required CI for the generated changelog pull request" in source_workflow
    assert 'gh workflow run .github/workflows/ci.yml --ref "$HEAD_BRANCH"' in source_workflow
    assert "source-v" not in source_workflow
    assert 'next-semver.sh "$GITHUB_SHA" "" v' in source_workflow
    assert "build:" not in source_workflow
    assert "tags:\n      - 'v*'\n      - '!v0.*'" in desktop_workflow


def test_source_release_version_calculation_covers_mixed_and_unreachable_tags() -> None:
    result = subprocess.run(
        ["bash", str(ROOT / ".github/scripts/tests/test-next-semver.sh")],
        check=False,
        capture_output=True,
        text=True,
        cwd=ROOT,
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_pull_request_ci_has_one_required_aggregate_gate() -> None:
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")

    assert "pull_request:" in workflow
    assert '      - "codex/ci/**"' not in workflow
    assert "name: CI Passed" in workflow
    assert "name: Backend quality" in workflow
    assert "name: Frontend quality" in workflow
    assert "name: Browser E2E" in workflow
    assert "name: Desktop Linux packaged runtime" in workflow
    assert "name: DeepSpace Windows native runtime" in workflow
    assert "deepspace-windows-native:$DEEPSPACE_WINDOWS_NATIVE" in workflow
    assert "needs:" in workflow
    assert "DEPENDENCY_REVIEW: ${{ needs.dependency-review.result }}" in workflow


def test_native_runtime_workflow_is_reusable_and_manually_dispatchable() -> None:
    workflow = (ROOT / ".github/workflows/deepspace-native-runtime-tests.yml").read_text(
        encoding="utf-8"
    )

    assert "workflow_dispatch:" in workflow
    assert "workflow_call:" in workflow
    assert "persist-credentials: false" in workflow


def test_packaged_backend_smoke_runs_before_artifact_upload() -> None:
    workflow = (ROOT / ".github/workflows/desktop-packaging.yml").read_text(encoding="utf-8")

    smoke_index = workflow.index("Smoke-test packaged local backend")
    upload_steps = (
        "Upload Linux DEB installer",
        "Upload Linux RPM installer",
        "Upload Linux AppImage installer",
        "Upload Windows installer",
        "Upload macOS disk image",
    )
    assert all(smoke_index < workflow.index(step) for step in upload_steps)


def test_desktop_release_requires_signing_and_native_target_validation() -> None:
    workflow = (ROOT / ".github/workflows/desktop-packaging.yml").read_text(encoding="utf-8")

    for secret in (
        "MACOS_CSC_LINK",
        "MACOS_CSC_KEY_PASSWORD",
        "WINDOWS_CSC_LINK",
        "WINDOWS_CSC_KEY_PASSWORD",
        "APPLE_APP_SPECIFIC_PASSWORD",
    ):
        assert secret in workflow
    assert "Get-AuthenticodeSignature" in workflow
    assert "xcrun stapler validate" in workflow
    assert "create-release-manifest.py" in workflow
    assert (
        '--base-url "https://github.com/${GITHUB_REPOSITORY}/releases/download/${GITHUB_REF_NAME}"'
        in workflow
    )
    assert "repos/${GITHUB_REPOSITORY}/releases/generate-notes" in workflow
    assert "CHANGELOG-${{ github.ref_name }}.md" in workflow
    assert "peter-evans/create-pull-request@v7" in workflow
    assert "contents: write" in workflow
    assert "id-token: write" not in workflow


def test_desktop_matrix_selection_covers_each_native_platform_target() -> None:
    import importlib.util

    selector_path = ROOT / ".github/scripts/select-desktop-build-matrix.py"
    spec = importlib.util.spec_from_file_location("desktop_build_matrix", selector_path)
    assert spec is not None and spec.loader is not None
    selector = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(selector)

    targets = selector.select_targets("push", "", "")
    assert {(item["platform"], item["arch"]) for item in targets} == {
        ("linux", "x64"),
        ("linux", "arm64"),
        ("windows", "x64"),
        ("windows", "arm64"),
        ("macos", "x64"),
        ("macos", "arm64"),
    }
    linux_arm = selector.select_targets("workflow_dispatch", "linux", "arm64")
    assert [(item["platform"], item["arch"]) for item in linux_arm] == [("linux", "arm64")]
