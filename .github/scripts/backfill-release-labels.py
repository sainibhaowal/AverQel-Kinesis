#!/usr/bin/env python3
"""Reconcile release labels on merged PRs in the exact release tag range."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys


SCRIPT = Path(__file__).with_name("label-pr-for-release.py")
SPEC = importlib.util.spec_from_file_location("label_pr_for_release", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise SystemExit(f"Could not load {SCRIPT}")
labeler = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(labeler)


def is_ancestor(ancestor: str, descendant: str) -> bool:
    return subprocess.run(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        check=False,
        capture_output=True,
    ).returncode == 0


def in_release_range(merge_sha: str, previous_sha: str, target_sha: str) -> bool:
    if not is_ancestor(merge_sha, target_sha):
        return False
    if previous_sha and (merge_sha == previous_sha or not is_ancestor(previous_sha, merge_sha)):
        return False
    return True


def flatten_pull_request_pages(pages: object) -> list[dict]:
    if not isinstance(pages, list):
        raise ValueError("GitHub CLI returned an unexpected pull-request response")
    if not pages:
        return []
    if isinstance(pages[0], dict):
        if not all(isinstance(pull, dict) for pull in pages):
            raise ValueError("GitHub CLI returned mixed pull-request response data")
        return pages
    flattened = [pull for page in pages if isinstance(page, list) for pull in page]
    if len(flattened) != sum(len(page) for page in pages if isinstance(page, list)):
        raise ValueError("GitHub CLI returned malformed pull-request pages")
    if any(not isinstance(pull, dict) for pull in flattened):
        raise ValueError("GitHub CLI returned malformed pull-request data")
    if any(not isinstance(page, list) for page in pages):
        raise ValueError("GitHub CLI returned mixed pull-request response pages")
    return flattened


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--target-sha", required=True)
    parser.add_argument("--previous-tag", default="")
    args = parser.parse_args()
    token = os.environ.get("GITHUB_TOKEN")
    api_url = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    if not token:
        raise SystemExit("GITHUB_TOKEN is required")

    result = subprocess.run(
        [
            "gh",
            "api",
            "--paginate",
            "--slurp",
            f"repos/{args.repository}/pulls?state=closed&base=main&per_page=100",
        ],
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "GH_TOKEN": token},
    )
    pages = json.loads(result.stdout)
    # `--slurp` wraps one response array per page. Accept a flat array too,
    # but fail on malformed shapes instead of silently publishing empty notes.
    pull_requests = flatten_pull_request_pages(pages)
    updated = 0
    previous_sha = (
        subprocess.run(
            ["git", "rev-parse", f"{args.previous_tag}^{{commit}}"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        if args.previous_tag
        else ""
    )
    for pr in pull_requests:
        merge_sha = pr.get("merge_commit_sha")
        if not pr.get("merged_at") or not merge_sha or not in_release_range(
            merge_sha, previous_sha, args.target_sha
        ):
            continue
        try:
            desired = labeler.category_labels(pr.get("title", ""), pr.get("body", ""))
        except ValueError:
            desired = ["release:other"]
        current = [label["name"] for label in pr.get("labels", [])]
        reconciled = labeler.reconcile_labels(
            repository=args.repository,
            token=token,
            api_url=api_url,
            number=pr["number"],
            title=pr.get("title", ""),
            body=pr.get("body", ""),
            current_labels=current,
            category_override=desired,
        )
        if reconciled != desired:
            raise RuntimeError(f"Unexpected release labels for PR #{pr['number']}")
        updated += 1
    print(f"Reconciled release-note labels for {updated} merged PRs in the release range.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
