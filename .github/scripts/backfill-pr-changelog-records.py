#!/usr/bin/env python3
"""Build release detail records for every merged PR in a tag range."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys


SCRIPT_DIR = Path(__file__).parent


def load_script(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPT_DIR / filename)
    if spec is None or spec.loader is None:
        raise SystemExit(f"Could not load {filename}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


backfill = load_script("backfill_release_labels", "backfill-release-labels.py")
generator = load_script("generate_pr_changelog", "generate-pr-changelog.py")


def merged_prs_in_range(
    pull_requests: list[dict], previous_sha: str, target_sha: str
) -> list[dict]:
    return [
        pr
        for pr in pull_requests
        if pr.get("merged_at")
        and pr.get("merge_commit_sha")
        and backfill.in_release_range(
            str(pr["merge_commit_sha"]), previous_sha, target_sha
        )
    ]


def generate_records(
    *,
    repository: str,
    token: str,
    api_url: str,
    pull_requests: list[dict],
    output_dir: Path,
) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    generated = 0
    for pr in pull_requests:
        number = int(pr["number"])
        commits = generator.api_pages(
            f"{api_url}/repos/{repository}/pulls/{number}/commits", token
        )
        source_commits = []
        for commit in commits:
            message = str((commit.get("commit") or {}).get("message", ""))
            subject = message.splitlines()[0].strip() if message else ""
            if not subject.startswith(
                f"docs(changelog): update automatic entry for PR #{number}"
            ):
                source_commits.append(commit)
        if not source_commits or not source_commits[-1].get("sha"):
            raise ValueError(
                f"Could not determine the code commit for merged PR #{number}"
            )
        files = generator.api_pages(
            f"{api_url}/repos/{repository}/pulls/{number}/files", token
        )
        labels = [str(label.get("name", "")) for label in pr.get("labels", [])]
        content = generator.render_entry(
            number=number,
            title=str(pr.get("title", "")),
            body=str(pr.get("body") or ""),
            url=str(pr.get("html_url", "")),
            commits=commits,
            files=files,
            source_sha=str(source_commits[-1]["sha"]),
            labels=labels,
        )
        (output_dir / f"pr-{number}.md").write_text(content, encoding="utf-8")
        generated += 1
    return generated


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--target-sha", required=True)
    parser.add_argument("--previous-tag", default="")
    parser.add_argument("--output-dir", required=True, type=Path)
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
    pull_requests = backfill.flatten_pull_request_pages(json.loads(result.stdout))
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
    selected = merged_prs_in_range(pull_requests, previous_sha, args.target_sha)
    count = generate_records(
        repository=args.repository,
        token=token,
        api_url=api_url,
        pull_requests=selected,
        output_dir=args.output_dir,
    )
    print(f"Generated detailed changelog records for {count} merged PRs in range.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
