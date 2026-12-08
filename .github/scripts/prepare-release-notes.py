#!/usr/bin/env python3
"""Build versioned changelog Markdown and a polished GitHub Release body."""

from __future__ import annotations

import argparse
import re
from datetime import date
from pathlib import Path


SHA_RE = re.compile(r"^[0-9a-f]{40}$")
TAG_RE = re.compile(r"^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
PR_RE = re.compile(r"https://github\.com/[^/]+/[^/]+/pull/\d+")
PR_NUMBER_RE = re.compile(r"https://github\.com/[^/]+/[^/]+/pull/(\d+)")
HEADING_RE = re.compile(r"^#{2,3}\s+(.+?)\s*$", re.MULTILINE)


def validate_tag(tag: str, channel: str) -> None:
    match = TAG_RE.fullmatch(tag)
    if not match:
        raise ValueError(f"Invalid release tag: {tag}")
    major, minor, _patch = map(int, match.groups())
    if channel == "source" and major == 0:
        raise ValueError(
            "Source releases must use the shared nonzero-major version series"
        )
    if channel == "desktop" and major == 0:
        raise ValueError("Desktop releases must use a nonzero major version")


def collect_pr_details(notes_dir: Path, generated_notes: str) -> str:
    """Include automatic PR records only for PRs in this release's GitHub notes."""
    numbers = sorted({int(number) for number in PR_NUMBER_RE.findall(generated_notes)})
    records = []
    for number in numbers:
        path = notes_dir / f"pr-{number}.md"
        if path.is_file():
            records.append(path.read_text(encoding="utf-8").strip())
    return "\n\n".join(record for record in records if record)


def build_notes(
    *,
    tag: str,
    channel: str,
    repository: str,
    target_sha: str,
    previous_tag: str,
    release_date: str,
    generated_notes: str,
    pr_details: str = "",
) -> tuple[str, str, str]:
    validate_tag(tag, channel)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("Repository must be written as owner/name")
    if not SHA_RE.fullmatch(target_sha):
        raise ValueError("Target SHA must be a full lowercase commit SHA")
    try:
        date.fromisoformat(release_date)
    except ValueError as exc:
        raise ValueError("Release date must use YYYY-MM-DD") from exc

    body = generated_notes.strip()
    if not body or not PR_RE.search(body):
        raise ValueError("Generated release notes must include at least one merged PR")

    release_url = f"https://github.com/{repository}/releases/tag/{tag}"
    changelog_asset = f"CHANGELOG-{tag}.md"
    changelog_url = (
        f"https://github.com/{repository}/releases/download/{tag}/{changelog_asset}"
    )
    if channel == "source":
        release_type = "Source only"
        downloads = """## Downloads

- [Source code (ZIP)]({repo}/archive/refs/tags/{tag}.zip)
- [Source code (tar.gz)]({repo}/archive/refs/tags/{tag}.tar.gz)
- [All release files and source archives]({release_url})
- Desktop installers can be built later and attached to this same version's release page.
""".format(repo=f"https://github.com/{repository}", tag=tag, release_url=release_url)
    else:
        release_type = "Desktop application"
        downloads = f"""## Downloads

The verified Linux, Windows, and macOS installers are attached to [this release]({release_url}).

| Platform | Architectures | Formats |
| --- | --- | --- |
| Linux | x64, ARM64 | `.deb`, `.rpm`, AppImage |
| Windows | x64, ARM64 | `.exe` installer |
| macOS | Intel x64, Apple Silicon ARM64 | `.dmg` |

Download `release-manifest.json` for SHA-256 checksums of the stable Linux x64 `.deb` and Windows x64 `.exe` assets. The release workflow verifies the signed Windows installer and signed/notarized macOS disk images before publishing.
"""

    headings = [
        heading
        for heading in HEADING_RE.findall(body)
        if heading.lower()
        not in {"what's changed", "changes", "full changelog", "new contributors"}
    ]
    category_count = len(headings)
    pr_count = len(set(PR_RE.findall(body)))
    summary = f"{pr_count} merged PR{'s' if pr_count != 1 else ''} across {category_count} change categor{'ies' if category_count != 1 else 'y'}."
    detailed_notes = pr_details.strip()
    detail_section = (
        f"## Detailed pull-request records\n\n{detailed_notes}\n\n"
        if detailed_notes
        else ""
    )

    markdown = f"""# AverQel Kinesis {tag}

**Release date:** {release_date}
**Release type:** {release_type}
**Source commit:** [`{target_sha[:12]}`](https://github.com/{repository}/commit/{target_sha})

{downloads.rstrip()}

The changes below are generated from merged pull requests between this release and the previous release, grouped using the repository's release categories.

{body}

{detail_section.rstrip()}

## Detailed changelog

[Download the versioned changelog Markdown]({changelog_url}).
"""
    comparison = (
        f"[View the full commit comparison](https://github.com/{repository}/compare/{previous_tag}...{tag})"
        if previous_tag
        else f"[View the source history](https://github.com/{repository}/tree/{tag})"
    )
    release_body = f"""**{release_type} release · {release_date}**

Source commit: [`{target_sha[:12]}`](https://github.com/{repository}/commit/{target_sha})

{downloads.rstrip()}

{body}

{detail_section.rstrip()}

---

[Download the complete versioned changelog]({changelog_url}) · {comparison}
"""
    return markdown, release_body, summary


def update_index(
    index_path: Path,
    tag: str,
    release_date: str,
    summary: str,
    channel: str,
) -> None:
    content = index_path.read_text(encoding="utf-8")
    content = clear_unreleased_section(content)
    marker = "## Published versions\n\n"
    if content.count(marker) != 1:
        raise ValueError(
            f"Expected exactly one published-versions table in {index_path}"
        )
    before, remainder = content.split(marker, 1)
    lines = remainder.splitlines()
    section_end = next(
        (index for index, line in enumerate(lines) if line.startswith("## ")),
        len(lines),
    )
    section_lines = lines[:section_end]

    def table_cells(line: str) -> list[str]:
        return [cell.strip() for cell in line.strip().strip("|").split("|")]

    header_indices = [
        index
        for index, line in enumerate(section_lines)
        if len(table_cells(line)) >= 2 and table_cells(line)[0] == "Version"
    ]
    if len(header_indices) != 1:
        raise ValueError("Published versions table has an unsupported format")

    header_index = header_indices[0]
    if header_index + 1 >= len(lines):
        raise ValueError("Published versions table has an unsupported format")
    header = lines[header_index]
    separator = lines[header_index + 1]
    header_cells = table_cells(header)
    separator_cells = table_cells(separator)
    if len(header_cells) != len(separator_cells) or not all(
        re.fullmatch(r":?-{3,}:?", cell) for cell in separator_cells
    ):
        raise ValueError("Published versions table has an unsupported format")

    table_end = header_index + 2
    while table_end < section_end and lines[table_end].lstrip().startswith("|"):
        table_end += 1
    table_body = lines[header_index + 2 : table_end]
    rows = [line for line in table_body if re.match(r"^\s*\|\s*\[v[^]]+\]", line)]
    rows = [row for row in rows if not row.startswith(f"| [{tag}]")]
    other_rows = [
        line
        for line in table_body
        if not re.match(r"^\s*\|\s*\[v[^]]+\]", line)
    ]
    release_type = "Source only" if channel == "source" else "Desktop"
    rows.append(f"| [{tag}]({tag}.md) | {release_type} | {release_date} | {summary} |")

    def version_key(row: str) -> tuple[int, int, int]:
        match = re.search(r"\[v(\d+)\.(\d+)\.(\d+)\]", row)
        if not match:
            raise ValueError(f"Invalid published version row: {row}")
        return tuple(map(int, match.groups()))  # type: ignore[return-value]

    rows.sort(key=version_key, reverse=True)
    rendered = "\n".join(
        [
            *lines[:header_index],
            header,
            separator,
            *rows,
            *other_rows,
            *lines[table_end:],
        ]
    ).rstrip() + "\n"
    index_path.write_text(before + marker + rendered, encoding="utf-8")


def clear_unreleased_section(content: str) -> str:
    """Clear accumulated merge-time entries after capturing them in a release."""
    match = re.search(r"(?m)^## Unreleased\s*$", content)
    if not match:
        raise ValueError(
            "Changelog index must contain exactly one '## Unreleased' section"
        )
    next_heading = re.search(r"(?m)^## ", content[match.end() :])
    section_end = match.end() + next_heading.start() if next_heading else len(content)
    if len(re.findall(r"(?m)^## Unreleased\s*$", content)) != 1:
        raise ValueError(
            "Changelog index must contain exactly one '## Unreleased' section"
        )
    return (
        content[: match.start()]
        + "## Unreleased\n\n"
        + content[section_end:].lstrip("\n")
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--channel", required=True, choices=("source", "desktop"))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--target-sha", required=True)
    parser.add_argument("--previous-tag", default="")
    parser.add_argument("--release-date", required=True)
    parser.add_argument("--generated-notes", required=True, type=Path)
    parser.add_argument("--changelog-output", required=True, type=Path)
    parser.add_argument("--release-body-output", required=True, type=Path)
    parser.add_argument("--index", type=Path)
    parser.add_argument("--pr-notes-dir", type=Path)
    args = parser.parse_args()

    try:
        generated_notes = args.generated_notes.read_text(encoding="utf-8")
        markdown, release_body, summary = build_notes(
            tag=args.tag,
            channel=args.channel,
            repository=args.repository,
            target_sha=args.target_sha,
            previous_tag=args.previous_tag,
            release_date=args.release_date,
            generated_notes=generated_notes,
            pr_details=(
                collect_pr_details(args.pr_notes_dir, generated_notes)
                if args.pr_notes_dir
                else ""
            ),
        )
        args.changelog_output.parent.mkdir(parents=True, exist_ok=True)
        args.release_body_output.parent.mkdir(parents=True, exist_ok=True)
        args.changelog_output.write_text(markdown, encoding="utf-8")
        args.release_body_output.write_text(release_body, encoding="utf-8")
        if args.index:
            update_index(args.index, args.tag, args.release_date, summary, args.channel)
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
