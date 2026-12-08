#!/usr/bin/env python3
"""Restore the three canonical historical release tag refs safely."""

from __future__ import annotations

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
) -> list[str]:
    """Create missing allow-listed refs; never move or replace an existing ref."""
    created: list[str] = []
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

        create_tag(tag, commit)
        created.append(tag)
        print(f"Created: {tag} -> {commit}")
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
            f"Could not push {tag} with GITHUB_TOKEN: {pushed.stderr.strip()}"
        )


def main() -> None:
    if os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise SystemExit("Run this workflow from protected main only.")

    reconcile_tags(
        existing_commit=_existing_commit,
        is_reachable=_is_reachable,
        create_tag=_create_github_tag,
    )


if __name__ == "__main__":
    main()
