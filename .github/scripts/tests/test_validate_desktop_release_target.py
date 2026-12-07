from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "validate-desktop-release-target.py"
SPEC = importlib.util.spec_from_file_location("validate_desktop_release_target", SCRIPT)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)

TAG = "v1.2.3"


def source_release(**changes: object) -> dict[str, object]:
    release: dict[str, object] = {
        "name": f"AverQel Kinesis {TAG} (source only)",
        "draft": False,
        "prerelease": False,
        "assets": [{"name": f"CHANGELOG-{TAG}.md"}],
    }
    release.update(changes)
    return release


def test_accepts_published_source_release_with_its_changelog() -> None:
    module.validate_release_metadata(TAG, source_release())


@pytest.mark.parametrize("tag", ["v0.3.4", "v1.2", "v01.2.3", "main"])
def test_rejects_noncanonical_or_source_only_legacy_tags(tag: str) -> None:
    assert not module.TAG_RE.fullmatch(tag)


def test_rejects_unpublished_or_wrong_release() -> None:
    with pytest.raises(ValueError, match="not the expected source-only"):
        module.validate_release_metadata(TAG, source_release(name="Other release"))


@pytest.mark.parametrize("field", ["draft", "prerelease"])
def test_rejects_draft_or_prerelease(field: str) -> None:
    with pytest.raises(ValueError, match="published and not a prerelease"):
        module.validate_release_metadata(TAG, source_release(**{field: True}))


def test_rejects_missing_versioned_changelog_asset() -> None:
    with pytest.raises(ValueError, match="missing its expected"):
        module.validate_release_metadata(TAG, source_release(assets=[]))


@pytest.mark.parametrize(
    "asset_name",
    [
        "AverQel-linux-amd64.deb",
        "AverQel-windows-x64.exe",
        "AverQel-Kinesis-1.2.3-arm64.dmg",
        "release-manifest.json",
    ],
)
def test_refuses_to_replace_any_existing_desktop_assets(asset_name: str) -> None:
    release = source_release(
        assets=[{"name": f"CHANGELOG-{TAG}.md"}, {"name": asset_name}]
    )
    with pytest.raises(ValueError, match="already has desktop assets"):
        module.validate_release_metadata(TAG, release)


def test_requires_tag_commit_to_match_source_release_changelog() -> None:
    sha = "a" * 40
    changelog = f"Source commit: https://github.com/acme/app/commit/{sha}"

    module.validate_changelog_commit(TAG, "acme/app", sha, changelog)

    with pytest.raises(ValueError, match="no longer points"):
        module.validate_changelog_commit(TAG, "acme/app", "b" * 40, changelog)
