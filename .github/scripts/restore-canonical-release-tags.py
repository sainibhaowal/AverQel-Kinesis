#!/usr/bin/env python3
"""Restore the three canonical historical release tag refs safely."""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable

CANONICAL_TAG_TARGETS = {
    "v1.0.0": "6a1ba86ac0551515675933cf58aa271d7fbdc9d4",
    "v1.0.1": "e91d570c6a47a6b2198210b8d60fbc1032459aa2",
    "v1.0.2": "c91bed882527342e5ed7743df25869882147005e",
}


def reconcile_tags(
    *,
    existing_commit: Callable[[str], str | None],
    is_reachable: Callable[[str], bool],
    create_tag: Callable[[str, str], None],
    pause_desktop_workflow: Callable[[], Callable[[], None]],
) -> list[str]:
    """Create missing allow-listed refs without launching historical desktop builds."""
    missing: list[tuple[str, str]] = []
    for tag, commit in CANONICAL_TAG_TARGETS.items():
        if not is_reachable(commit):
            raise RuntimeError(
                f"Refusing {tag}: target commit is not reachable from main"
            )

        current_commit = existing_commit(tag)
        if current_commit is not None:
            if current_commit != commit:
                raise RuntimeError(
                    f"Refusing {tag}: existing ref points to {current_commit}, expected {commit}"
                )
            print(f"Already present: {tag} -> {commit}")
            continue

        missing.append((tag, commit))

    if not missing:
        return []

    resume_desktop_workflow = pause_desktop_workflow()
    created: list[str] = []
    try:
        for tag, commit in missing:
            create_tag(tag, commit)
            created.append(tag)
            print(f"Created: {tag} -> {commit}")
    finally:
        resume_desktop_workflow()
    return created


def _git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], check=check, capture_output=True, text=True)


def _existing_commit(tag: str) -> str | None:
    ref = f"refs/tags/{tag}"
    found = _git("show-ref", "--verify", "--quiet", ref, check=False)
    if found.returncode == 1:
        return None
    if found.returncode != 0:
        raise RuntimeError(f"Could not inspect {ref}: {found.stderr.strip()}")
    result = _git("rev-parse", "--verify", f"{ref}^{{commit}}")
    return result.stdout.strip()


def _is_reachable(commit: str) -> bool:
    _git("cat-file", "-e", f"{commit}^{{commit}}")
    result = _git("merge-base", "--is-ancestor", commit, "origin/main", check=False)
    if result.returncode not in (0, 1):
        raise RuntimeError(f"Could not verify main ancestry for {commit}")
    return result.returncode == 0


def _create_github_tag(tag: str, commit: str) -> None:
    auth = subprocess.run(
        ["gh", "auth", "setup-git"], check=False, capture_output=True, text=True
    )
    if auth.returncode != 0:
        raise RuntimeError(
            f"Could not configure GitHub token auth: {auth.stderr.strip()}"
        )

    message = f"AverQel Kinesis {tag} canonical historical release tag"
    tagged = _git(
        "-c",
        "user.name=github-actions[bot]",
        "-c",
        "user.email=41898282+github-actions[bot]@users.noreply.github.com",
        "tag",
        "--annotate",
        tag,
        commit,
        "--message",
        message,
        check=False,
    )
    if tagged.returncode != 0:
        raise RuntimeError(f"Could not create {tag}: {tagged.stderr.strip()}")

    ref = f"refs/tags/{tag}"
    pushed = _git("push", "origin", f"{ref}:{ref}", check=False)
    if pushed.returncode != 0:
        raise RuntimeError(
            f"Could not push {tag} with the restore token: {pushed.stderr.strip()}"
        )


def _github_api(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["gh", "api", *args], check=check, capture_output=True, text=True
    )


def _pause_desktop_workflow() -> Callable[[], None]:
    """Disable desktop packaging for tag pushes, then return an enable callback."""
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    if not repository:
        raise RuntimeError("GITHUB_REPOSITORY is required to inspect workflow state")

    result = _github_api(f"repos/{repository}/actions/workflows/desktop-packaging.yml")
    workflow = json.loads(result.stdout)
    state = workflow.get("state")
    if state != "active":
        raise RuntimeError(
            "Desktop build and release is not active; restore it manually before "
            "running this backfill."
        )

    path = f"repos/{repository}/actions/workflows/desktop-packaging.yml"
    disabled = _github_api("--method", "PUT", f"{path}/disable", check=False)
    if disabled.returncode != 0:
        raise RuntimeError(
            "Could not temporarily disable Desktop build and release: "
            f"{disabled.stderr.strip() or disabled.stdout.strip()}"
        )

    def resume() -> None:
        enabled = _github_api("--method", "PUT", f"{path}/enable", check=False)
        if enabled.returncode != 0:
            raise RuntimeError(
                "Canonical tag refs may have been created, but Desktop build and "
                "release could not be re-enabled: "
                f"{enabled.stderr.strip() or enabled.stdout.strip()}"
            )

    return resume


def main() -> None:
    if os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise SystemExit("Run this workflow from protected main only.")

    if not os.environ.get("GH_TOKEN"):
        raise SystemExit(
            "Configure the CANONICAL_TAG_RESTORE_TOKEN repository secret with "
            "Contents: write, Workflows: write, and Actions: write permissions."
        )

    reconcile_tags(
        existing_commit=_existing_commit,
        is_reachable=_is_reachable,
        create_tag=_create_github_tag,
        pause_desktop_workflow=_pause_desktop_workflow,
    )


if __name__ == "__main__":
    main()
