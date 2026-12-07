#!/usr/bin/env python3
"""Validate an existing source release before attaching desktop installers."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

TAG_RE = re.compile(r"^v[1-9][0-9]*\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
PACKAGE_SUFFIXES = (".deb", ".rpm", ".appimage", ".exe", ".dmg")


def validate_release_metadata(tag: str, release: dict[str, object]) -> None:
    expected_name = f"AverQel Kinesis {tag} (source only)"
    if release.get("name") != expected_name:
        raise ValueError(f"{tag} is not the expected source-only release.")
    if release.get("draft") is not False or release.get("prerelease") is not False:
        raise ValueError("The source release must be published and not a prerelease.")

    raw_assets = release.get("assets")
    if not isinstance(raw_assets, list):
        raise ValueError("GitHub did not return the source release asset list.")
    asset_names = {
        asset.get("name")
        for asset in raw_assets
        if isinstance(asset, dict) and isinstance(asset.get("name"), str)
    }
    changelog_name = f"CHANGELOG-{tag}.md"
    if changelog_name not in asset_names:
        raise ValueError(
            f"The source release is missing its expected {changelog_name} asset."
        )

    desktop_assets = sorted(
        name
        for name in asset_names
        if name == "release-manifest.json" or name.lower().endswith(PACKAGE_SUFFIXES)
    )
    if desktop_assets:
        raise ValueError(
            "This release already has desktop assets; refusing to replace them: "
            + ", ".join(desktop_assets)
        )


def resolve_release_commit(tag: str) -> str:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}"],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise ValueError(f"The requested release tag is not present locally: {tag}")
    commit = result.stdout.strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError(f"Git returned an invalid commit for tag {tag}.")

    reachable = subprocess.run(
        ["git", "merge-base", "--is-ancestor", commit, "origin/main"],
        check=False,
    )
    if reachable.returncode:
        raise ValueError(f"Tag {tag} does not point to a commit on protected main.")
    return commit


def validate_changelog_commit(
    tag: str, repository: str, commit: str, changelog: str
) -> None:
    source_commits = re.findall(
        rf"https://github\.com/{re.escape(repository)}/commit/([0-9a-f]{{40}})",
        changelog,
    )
    if commit not in source_commits:
        raise ValueError(
            f"Tag {tag} no longer points to the source commit recorded by its release changelog."
        )


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(
            "Usage: validate-desktop-release-target.py TAG OWNER/REPOSITORY"
        )
    tag, repository = sys.argv[1:]
    if not TAG_RE.fullmatch(tag):
        raise SystemExit(
            "Release tag must use the stable nonzero-major vMAJOR.MINOR.PATCH format."
        )
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise SystemExit("Repository must be written as owner/name.")

    try:
        commit = resolve_release_commit(tag)
        result = subprocess.run(
            ["gh", "api", f"repos/{repository}/releases/tags/{tag}"],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode:
            raise ValueError(f"Could not find the published source release for {tag}.")
        release = json.loads(result.stdout)
        validate_release_metadata(tag, release)
        with tempfile.TemporaryDirectory(prefix="kinesis-release-check-") as directory:
            subprocess.run(
                [
                    "gh",
                    "release",
                    "download",
                    tag,
                    "--pattern",
                    f"CHANGELOG-{tag}.md",
                    "--dir",
                    directory,
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            changelog = Path(directory, f"CHANGELOG-{tag}.md").read_text(
                encoding="utf-8"
            )
        validate_changelog_commit(tag, repository, commit, changelog)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise SystemExit(str(exc)) from exc

    print(commit)


if __name__ == "__main__":
    main()
