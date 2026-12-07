#!/usr/bin/env python3
"""Generate and commit a pull-request changelog entry on its head branch."""

from __future__ import annotations

import base64
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote


LABELER_PATH = Path(__file__).with_name("label-pr-for-release.py")
SPEC = importlib.util.spec_from_file_location("label_pr_for_release", LABELER_PATH)
if SPEC is None or SPEC.loader is None:
    raise SystemExit(f"Could not load {LABELER_PATH}")
labeler = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(labeler)

CATEGORY_TITLES = {
    "release:breaking": "Breaking Changes",
    "release:highlight": "Highlights",
    "release:feature": "New Features",
    "release:removed": "Removed",
    "release:deprecated": "Deprecations",
    "release:improvement": "Improvements",
    "release:bug-fix": "Bug Fixes",
    "release:security": "Security",
    "release:performance": "Performance",
    "release:documentation": "Documentation",
    "release:dependencies": "Dependencies",
    "release:build": "Build and Release",
    "release:maintenance": "Maintenance",
    "release:other": "Other Changes",
}
ENTRY_PATH = "CHANGELOGS/entries/pr-{number}.md"
PLACEHOLDER_RE = re.compile(
    r"(?i)^(describe (?:the )?user-visible behavior|write 1-3 sentences|add a concise)"
)


def api_request(url: str, token: str, method: str = "GET", payload: dict | None = None):
    return labeler.api_request(url, token, method, payload)


def api_pages(base_url: str, token: str) -> list[dict]:
    page = 1
    result: list[dict] = []
    while True:
        response = api_request(f"{base_url}?per_page=100&page={page}", token)
        if not isinstance(response, list):
            raise ValueError(f"GitHub API returned an invalid list at {base_url}")
        result.extend(item for item in response if isinstance(item, dict))
        if len(response) < 100:
            return result
        page += 1


def extract_summary(body: str) -> str:
    match = re.search(r"(?ims)^## Summary\s*\n(.*?)(?=^##?\s|\Z)", body)
    if not match:
        return ""
    summary = re.sub(r"(?s)<!--.*?-->", "", match.group(1))
    lines = [line.strip() for line in summary.splitlines()]
    lines = [line for line in lines if line and not PLACEHOLDER_RE.match(line)]
    return " ".join(lines).strip()


def affected_areas(files: list[dict]) -> list[str]:
    prefixes = {
        "backend/": "Backend runtime",
        "frontend/": "Web interface",
        "applications/desktop/": "Desktop application",
        ".github/": "Build and release automation",
        "CHANGELOGS/": "Release documentation",
        "docs/": "Documentation",
        "scripts/": "Developer tooling",
    }
    areas = set()
    for changed_file in files:
        path = str(changed_file.get("filename", ""))
        area = next(
            (name for prefix, name in prefixes.items() if path.startswith(prefix)), None
        )
        areas.add(area or "Repository files")
    return sorted(areas)


def render_entry(
    *,
    number: int,
    title: str,
    body: str,
    url: str,
    commits: list[dict],
    files: list[dict],
    source_sha: str,
    labels: list[str] | None = None,
) -> str:
    if not re.fullmatch(r"[0-9a-f]{40}", source_sha):
        raise ValueError("Source commit SHA must be a full lowercase commit SHA")
    label_names = labels or []
    try:
        categories = labeler.category_labels(title, body)
    except ValueError:
        categories = ["release:other"]
    category_label = (
        "release:breaking"
        if "release:breaking" in categories or "release:breaking" in label_names
        else ""
    )
    if not category_label:
        category_label = next(
            (
                candidate
                for candidate in ["release:highlight", *CATEGORY_TITLES]
                if candidate in label_names
            ),
            categories[-1],
        )
    category = CATEGORY_TITLES[category_label]
    summary = extract_summary(body)
    commit_subjects = []
    for commit in commits:
        message = str((commit.get("commit") or {}).get("message", "")).strip()
        subject = message.splitlines()[0].strip() if message else ""
        if subject.startswith("docs(changelog): update automatic entry for PR #"):
            continue
        if subject and subject not in commit_subjects:
            commit_subjects.append(subject)
    areas = affected_areas(files)

    lines = [
        f"<!-- auto-generated-pr-changelog:{number}:{source_sha} -->",
        f"### {category}",
        f"#### {title.strip()} ([#{number}]({url}))",
        "",
    ]
    if summary:
        lines.extend([summary, ""])
    if commit_subjects:
        lines.append("**Included commits**")
        lines.extend(f"- {subject}" for subject in commit_subjects)
        lines.append("")
    if areas:
        lines.extend([f"**Affected areas:** {', '.join(areas)}", ""])
    if files:
        lines.extend(
            [
                "<details>",
                f"<summary>Files changed ({len(files)})</summary>",
                "",
            ]
        )
        for changed_file in files:
            filename = str(changed_file.get("filename", "unknown path"))
            status = str(changed_file.get("status", "changed"))
            previous_filename = changed_file.get("previous_filename")
            if previous_filename:
                lines.append(f"- `{previous_filename}` → `{filename}` ({status})")
            else:
                lines.append(f"- `{filename}` ({status})")
        lines.extend(["", "</details>", ""])
    return "\n".join(lines).rstrip() + "\n"


def update_entry(
    repository: str, token: str, api_url: str, number: int
) -> tuple[bool, str]:
    root = f"{api_url}/repos/{repository}"
    pr = api_request(f"{root}/pulls/{number}", token)
    if not isinstance(pr, dict):
        raise ValueError(f"Pull request #{number} was not found")
    head = pr.get("head") or {}
    head_repo = head.get("repo") or {}
    branch = head.get("ref")
    if not branch or str(head_repo.get("full_name", "")).lower() != repository.lower():
        raise ValueError(
            "Automatic changelog commits require a pull request branch in this repository. "
            "Fork branches cannot be updated with the repository's workflow token."
        )

    commits = api_pages(f"{root}/pulls/{number}/commits", token)
    files = api_pages(f"{root}/pulls/{number}/files", token)
    source_commits = []
    for commit in commits:
        message = str((commit.get("commit") or {}).get("message", ""))
        subject = message.splitlines()[0].strip() if message else ""
        if not subject.startswith(
            f"docs(changelog): update automatic entry for PR #{number}"
        ):
            source_commits.append(commit)
    if not source_commits or not source_commits[-1].get("sha"):
        raise ValueError(f"Could not determine the latest code commit for PR #{number}")
    source_sha = str(source_commits[-1]["sha"])
    labels = [str(label.get("name", "")) for label in pr.get("labels", [])]
    content = render_entry(
        number=number,
        title=str(pr.get("title", "")),
        body=str(pr.get("body") or ""),
        url=str(pr.get("html_url", "")),
        commits=commits,
        files=files,
        source_sha=source_sha,
        labels=labels,
    )
    path = ENTRY_PATH.format(number=number)
    existing = api_request(
        f"{root}/contents/{quote(path, safe='/')}?ref={quote(branch, safe='')}", token
    )
    sha = None
    if isinstance(existing, dict):
        encoded = existing.get("content")
        if not isinstance(encoded, str):
            raise ValueError(
                f"Could not read the existing changelog entry for PR #{number}"
            )
        old_content = base64.b64decode(encoded).decode("utf-8")
        if f"<!-- auto-generated-pr-changelog:{number}:" not in old_content:
            raise ValueError(
                f"Refusing to overwrite a non-generated changelog entry at {path}"
            )
        if old_content == content:
            return False, source_sha
        sha = existing.get("sha")

    payload = {
        "message": f"docs(changelog): update automatic entry for PR #{number}",
        "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha
    api_request(f"{root}/contents/{quote(path, safe='/')}", token, "PUT", payload)
    return True, source_sha


def main() -> None:
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    repository = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GITHUB_TOKEN")
    api_url = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    if not event_path or not repository or not token:
        raise SystemExit(
            "GITHUB_EVENT_PATH, GITHUB_REPOSITORY, and GITHUB_TOKEN are required"
        )
    event = json.loads(Path(event_path).read_text(encoding="utf-8"))
    number = (event.get("pull_request") or {}).get("number")
    if not number:
        raise SystemExit("Pull request metadata is missing from the event payload")
    changed, source_sha = update_entry(repository, token, api_url, int(number))
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write(f"changed={'true' if changed else 'false'}\n")
            output.write(f"source_head_sha={source_sha}\n")
    print(
        f"{'Updated' if changed else 'Verified'} automatic changelog entry for PR #{number}."
    )


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
