#!/usr/bin/env python3
"""Apply the release category labels used by GitHub's release-note generator."""

from __future__ import annotations

import json
import os
import re
import sys
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


TITLE_RE = re.compile(
    r"^(?P<type>[a-z][a-z0-9-]*)(?:\((?P<scope>[^()]+)\))?(?P<breaking>!)?:\s+\S.*$"
)
MANAGED_PREFIX = "release:"
LABELS = {
    "release:breaking": (
        "b60205",
        "Contains a breaking API, behavior, or compatibility change.",
    ),
    "release:highlight": ("5319e7", "Selected as a release highlight by a maintainer."),
    "release:feature": ("1d76db", "Adds a user-visible capability."),
    "release:removed": ("b60205", "Removes a user-visible capability or behavior."),
    "release:deprecated": (
        "fbca04",
        "Deprecates a capability before a planned removal.",
    ),
    "release:improvement": ("0e8a16", "Improves an existing user-visible capability."),
    "release:bug-fix": ("d73a4a", "Fixes user-visible incorrect or failing behavior."),
    "release:security": (
        "b60205",
        "Changes security behavior or fixes a security issue.",
    ),
    "release:performance": ("fbca04", "Improves performance or resource use."),
    "release:documentation": ("0075ca", "Changes user or developer documentation."),
    "release:dependencies": ("0366d6", "Updates or changes dependencies."),
    "release:build": ("c5def5", "Changes build, release, or CI delivery behavior."),
    "release:maintenance": ("ededed", "Internal maintenance, tests, or refactoring."),
    "release:other": ("cfd3d7", "Release change that does not match another category."),
    "skip-changelog": (
        "ededed",
        "Exclude this internal-only pull request from public release notes.",
    ),
}


def category_labels(title: str, body: str = "") -> list[str]:
    match = TITLE_RE.fullmatch(title.strip())
    if not match:
        raise ValueError("Pull request title must use Conventional Commit format")
    kind = match.group("type")
    scope = (match.group("scope") or "").lower()
    mapping = {
        "feat": "release:feature",
        "feature": "release:feature",
        "remove": "release:removed",
        "removed": "release:removed",
        "deprecate": "release:deprecated",
        "deprecated": "release:deprecated",
        "enhancement": "release:improvement",
        "improvement": "release:improvement",
        "fix": "release:bug-fix",
        "bugfix": "release:bug-fix",
        "perf": "release:performance",
        "security": "release:security",
        "docs": "release:documentation",
        "documentation": "release:documentation",
        "build": "release:build",
        "ci": "release:build",
        "chore": "release:maintenance",
        "refactor": "release:maintenance",
        "test": "release:maintenance",
        "style": "release:maintenance",
        "revert": "release:other",
    }
    if kind in {"deps", "dependency", "dependencies"} or re.search(
        r"(^|[-_])deps?($|[-_])", scope
    ):
        label = "release:dependencies"
    else:
        label = mapping.get(kind, "release:other")

    result = [label]
    is_breaking = bool(match.group("breaking")) or bool(
        re.search(r"^\s*BREAKING[ -]CHANGE:\s*\S", body, re.IGNORECASE | re.MULTILINE)
    )
    if is_breaking:
        result.insert(0, "release:breaking")
    return result


def api_request(url: str, token: str, method: str = "GET", payload: dict | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = Request(
        url,
        data=data,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=20) as response:
            return (
                json.loads(response.read().decode()) if response.status != 204 else None
            )
    except HTTPError as exc:
        if exc.code == 404:
            return None
        detail = exc.read().decode(errors="replace")
        raise RuntimeError(
            f"GitHub API {method} {url} failed with {exc.code}: {detail}"
        ) from exc


def reconcile_labels(
    *,
    repository: str,
    token: str,
    api_url: str,
    number: int,
    title: str,
    body: str,
    current_labels: list[str],
    category_override: list[str] | None = None,
) -> list[str]:
    desired = category_override or category_labels(title, body)
    base = f"{api_url}/repos/{repository}"
    existing = api_request(f"{base}/labels?per_page=100", token) or []
    names = {label["name"] for label in existing}
    try:
        for name in set(desired) | set(LABELS):
            if name in names:
                continue
            color, description = LABELS[name]
            api_request(
                f"{base}/labels",
                token,
                "POST",
                {"name": name, "color": color, "description": description},
            )

        for old in current_labels:
            if (
                old.startswith(MANAGED_PREFIX)
                and old not in desired
                and old != "release:highlight"
            ):
                api_request(
                    f"{base}/issues/{number}/labels/{quote(old, safe='')}",
                    token,
                    "DELETE",
                )
        api_request(
            f"{base}/issues/{number}/labels", token, "POST", {"labels": desired}
        )
    except RuntimeError as exc:
        if "failed with 403:" in str(exc):
            print(
                f"::warning::Could not update labels on PR #{number} (403 read-only GITHUB_TOKEN). "
                "Enable 'Read and write permissions' in Settings -> Actions -> General -> Workflow permissions "
                "for in-repo PRs.",
                file=sys.stderr,
            )
            return desired
        raise
    return desired


def main() -> None:
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    repository = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GITHUB_TOKEN")
    api_url = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    if not event_path or not repository or not token:
        raise SystemExit(
            "GITHUB_EVENT_PATH, GITHUB_REPOSITORY, and GITHUB_TOKEN are required"
        )
    event = json.loads(open(event_path, encoding="utf-8").read())
    pr = event.get("pull_request") or {}
    number = pr.get("number")
    if not number:
        raise SystemExit("Pull request metadata is missing from the event payload")

    current = [label["name"] for label in pr.get("labels", [])]
    desired = reconcile_labels(
        repository=repository,
        token=token,
        api_url=api_url,
        number=number,
        title=pr.get("title", ""),
        body=pr.get("body", ""),
        current_labels=current,
    )
    print(f"Applied release categories to PR #{number}: {', '.join(desired)}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
