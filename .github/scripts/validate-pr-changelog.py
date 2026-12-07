#!/usr/bin/env python3
"""Verify the generated PR changelog record exists on the tested commit."""

from __future__ import annotations

import argparse
import re
import subprocess


def read_entry(commit: str, number: int) -> str:
    path = f"CHANGELOGS/entries/pr-{number}.md"
    result = subprocess.run(
        ["git", "show", f"{commit}:{path}"],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise ValueError(f"Automatic changelog entry is missing: {path}")
    return result.stdout


def validate_entry(content: str, number: int, source_sha: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", source_sha):
        raise ValueError("Source commit SHA must be a full lowercase commit SHA")
    marker = f"<!-- auto-generated-pr-changelog:{number}:{source_sha} -->"
    if marker not in content:
        raise ValueError(
            f"Changelog entry for PR #{number} is not current for code commit {source_sha}"
        )
    if not re.search(r"(?m)^### .+\S.*$", content):
        raise ValueError(f"Changelog entry for PR #{number} has no release category")
    if not re.search(r"(?m)^#### .+", content):
        raise ValueError(f"Changelog entry for PR #{number} has no titled change")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pr-number", required=True, type=int)
    parser.add_argument("--commit", default="HEAD")
    parser.add_argument("--source-sha", required=True)
    args = parser.parse_args()
    try:
        validate_entry(
            read_entry(args.commit, args.pr_number), args.pr_number, args.source_sha
        )
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    print(f"Automatic changelog record for PR #{args.pr_number} is present.")


if __name__ == "__main__":
    main()
