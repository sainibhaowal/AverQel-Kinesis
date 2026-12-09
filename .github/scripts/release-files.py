"""Prepare versioned release records and validate desktop release assets."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import shutil
import subprocess
import tomllib
from datetime import datetime, timezone
from pathlib import Path

TARGET_FORMATS = {"linux": ("deb", "rpm", "AppImage"), "windows": ("exe",)}
ARCHITECTURES = ("x64", "arm64")
STABLE_TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z")
VERSION_FILE = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.md\Z")
CONVENTIONAL = re.compile(
    r"^(?P<type>[a-z]+)(?:\([^\n)]*\))?(?P<breaking>!)?:\s*(?P<subject>.+)$", re.I
)
CATEGORIES = (
    "Breaking Changes",
    "Security",
    "Features",
    "Fixes",
    "Performance",
    "Improvements",
    "Desktop and Packaging",
    "Documentation",
    "Dependencies",
    "Maintenance",
)
RELEASE_SECTIONS = (
    ("Release Summary", "release_summary"),
    ("Release Impact", "release_impact"),
    ("Highlights", "highlights"),
    ("New Features", "features"),
    ("Improvements", "improvements"),
    ("Bug Fixes", "fixes"),
    ("Security Changes", "security"),
    ("Performance Changes", "performance"),
    ("Breaking Changes", "breaking"),
    ("Migrations and Compatibility", "compatibility"),
    ("Upgrade Notes", "upgrade_notes"),
    ("Platform and Package Changes", "platform"),
    ("Documentation Changes", "documentation"),
    ("Operational Impact", "operations"),
    ("Dependencies", "dependencies"),
    ("Maintenance", "maintenance"),
    ("Testing and Verification", "testing"),
    ("Known Limitations", "limitations"),
    ("Other Changes", "other"),
)
SECTION_ALIASES = {
    "release summary": "release_summary",
    "change summary": "release_summary",
    "release impact": "release_impact",
    "highlights": "highlights",
    "new features": "features",
    "features": "features",
    "improvements": "improvements",
    "improvement": "improvements",
    "bug fixes": "fixes",
    "fixes": "fixes",
    "security": "security",
    "security changes": "security",
    "security and privacy review": "security",
    "performance changes": "performance",
    "performance": "performance",
    "breaking changes": "breaking",
    "migrations and compatibility": "compatibility",
    "upgrade notes": "upgrade_notes",
    "migration or existing data impact": "compatibility",
    "implementation and compatibility": "compatibility",
    "platform and package changes": "platform",
    "platform package changes": "platform",
    "documentation changes": "documentation",
    "documentation and release notes": "documentation",
    "operational impact": "operations",
    "operational steps monitoring rollback or recovery": "operations",
    "testing and verification": "testing",
    "verification evidence": "testing",
    "known limitations": "limitations",
    "dependencies": "dependencies",
    "maintenance": "maintenance",
    "verification": "testing",
    "other changes": "other",
}
FIELD_ALIASES = {
    "user facing release summary": "release_summary",
    "release impact": "release_impact",
    "release highlights": "highlights",
    "new features": "features",
    "improvements": "improvements",
    "improvement": "improvements",
    "bug fixes": "fixes",
    "security changes": "security",
    "security": "security",
    "performance changes": "performance",
    "performance": "performance",
    "breaking changes": "breaking",
    "migrations and compatibility": "compatibility",
    "upgrade notes": "upgrade_notes",
    "migration or existing data impact": "compatibility",
    "platform and package changes": "platform",
    "platform package changes": "platform",
    "documentation changes": "documentation",
    "documentation updated or reason no change is needed": "documentation",
    "operational impact": "operations",
    "operational steps monitoring rollback or recovery": "operations",
    "testing and verification": "testing",
    "known limitations": "limitations",
    "dependencies": "dependencies",
    "maintenance": "maintenance",
    "verification": "testing",
    "other release topics": "other",
    "user facing release note": "release_summary",
}


def run(args, *, cwd=None):
    return subprocess.run(
        args, cwd=cwd, check=True, text=True, capture_output=True
    ).stdout.strip()


def parse_version(tag):
    match = STABLE_TAG.fullmatch(tag)
    if not match:
        raise ValueError(f"Not a stable semantic version tag: {tag}")
    return tuple(map(int, match.groups()))


def resolve_baseline(root, manifest):
    version = str(manifest.get("version", ""))
    label = f"v{version}"
    version_tuple = parse_version(label)
    tags = run(["git", "tag", "--list", "v*"], cwd=root).splitlines()
    stable = [tag for tag in tags if STABLE_TAG.fullmatch(tag)]
    if any(parse_version(tag) > version_tuple for tag in stable):
        raise ValueError(
            f"Release manifest {label} is behind a stable Git tag; reconcile release metadata first."
        )
    if label in stable:
        expected_commit = manifest.get("baseline_commit")
        if (
            expected_commit
            and run(["git", "rev-parse", f"{label}^{{commit}}"], cwd=root)
            != expected_commit
        ):
            raise ValueError(
                f"Stable tag {label} does not match the pinned baseline commit in the release manifest."
            )
        return label, label
    commit = manifest.get("baseline_commit", "")
    if not re.fullmatch(r"[0-9a-f]{40}", str(commit)):
        raise ValueError(
            f"Baseline tag {label} is missing and .release-manifest.json has no valid baseline_commit."
        )
    try:
        resolved = run(["git", "rev-parse", f"{commit}^{{commit}}"], cwd=root)
    except subprocess.CalledProcessError as exc:
        raise ValueError(
            f"Baseline tag {label} is missing and baseline commit {commit} is unavailable."
        ) from exc
    if resolved != commit:
        raise ValueError(
            f"Configured baseline commit does not resolve exactly: {commit}."
        )
    return label, commit


def next_version(previous, pull_requests):
    bump = "patch"
    for pr in pull_requests:
        title = str(pr.get("title", ""))
        labels = {
            str(label.get("name", "")).casefold() for label in pr.get("labels", [])
        }
        match = CONVENTIONAL.match(title)
        kind = match.group("type").casefold() if match else ""
        breaking = (
            bool(match and match.group("breaking")) or "release:breaking" in labels
        )
        body = str(pr.get("body") or "")
        breaking = breaking or "BREAKING CHANGE:" in body or "BREAKING-CHANGE:" in body
        if breaking:
            bump = "major"
        elif bump != "major" and (
            kind in {"feat", "feature", "add", "added"} or "release:feature" in labels
        ):
            bump = "minor"
    major, minor, patch = previous
    if bump == "major":
        return (major + 1, 0, 0)
    if bump == "minor":
        return (major, minor + 1, 0)
    return (major, minor, patch + 1)


def category_for(pr):
    labels = {str(label.get("name", "")).casefold() for label in pr.get("labels", [])}
    title_match = CONVENTIONAL.match(str(pr.get("title", "")))
    body = str(pr.get("body") or "")
    if (
        "release:breaking" in labels
        or (title_match and title_match.group("breaking"))
        or "BREAKING CHANGE:" in body
        or "BREAKING-CHANGE:" in body
    ):
        return "Breaking Changes"
    rules = (
        ("Breaking Changes", {"release:breaking"}),
        ("Security", {"release:security"}),
        ("Features", {"release:feature"}),
        ("Fixes", {"release:bug-fix"}),
        ("Performance", {"release:performance"}),
        ("Improvements", {"release:improvement"}),
        ("Desktop and Packaging", {"release:build"}),
        ("Documentation", {"release:documentation"}),
        ("Dependencies", {"release:dependencies"}),
    )
    for category, accepted in rules:
        if labels & accepted:
            return category
    kind = title_match.group("type").casefold() if title_match else ""
    return {
        "feat": "Features",
        "feature": "Features",
        "add": "Features",
        "added": "Features",
        "new": "Features",
        "fix": "Fixes",
        "bug": "Fixes",
        "bugfix": "Fixes",
        "bugfixes": "Fixes",
        "perf": "Performance",
        "security": "Security",
        "docs": "Documentation",
        "build": "Desktop and Packaging",
        "ci": "Desktop and Packaging",
        "deps": "Dependencies",
        "dependency": "Dependencies",
        "revert": "Fixes",
        "refactor": "Improvements",
        "improvement": "Improvements",
    }.get(kind, "Maintenance")


def clean_description(body):
    body = re.sub(r"<!--[\s\S]*?-->", "", body)
    body = re.sub(r"<[^>]*>", "", body)
    body = html.unescape(body).strip()
    lines = [line.rstrip() for line in body.splitlines()]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    rendered = "\n".join(lines).strip()
    return rendered


def release_details(body):
    """Extract structured release fields from a merged PR description."""
    body = clean_description(body)
    sections = {}
    current = None
    has_release_notes_block = bool(
        re.search(r"(?im)^##\s+Release Notes\s*#*\s*$", body)
    )
    in_release_notes_block = not has_release_notes_block
    for line in body.splitlines():
        heading = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if heading:
            level = len(heading.group(1))
            name = re.sub(r"[^a-z0-9 ]", "", heading.group(2).casefold()).strip()
            if has_release_notes_block:
                if level == 2:
                    if name == "release notes":
                        in_release_notes_block = True
                        current = None
                    elif in_release_notes_block:
                        break
                    elif name == "change summary":
                        current = "release_summary"
                        sections.setdefault(current, [])
                    else:
                        current = None
                    continue
                if not in_release_notes_block:
                    continue
                current = SECTION_ALIASES.get(name)
                if current:
                    sections.setdefault(current, [])
                continue
            current = SECTION_ALIASES.get(name)
            if current:
                sections.setdefault(current, [])
            continue
        field = re.match(r"^\s*(?:[-*+]\s*)?\*\*(.+?):\*\*\s*(.*)$", line)
        if field:
            if has_release_notes_block and not in_release_notes_block:
                continue
            name = re.sub(r"[^a-z0-9 ]", "", field.group(1).casefold()).strip()
            key = FIELD_ALIASES.get(name)
            if key:
                sections.setdefault(key, []).append(field.group(2))
            continue
        if (
            has_release_notes_block
            and not in_release_notes_block
            and current != "release_summary"
        ):
            continue
        if current:
            sections[current].append(line)
    result = {}
    for key, lines in sections.items():
        text = "\n".join(lines).strip()
        text = re.sub(
            r"(?im)^\s*(?:[-*+]\s*)?(?:none|n/?a|not applicable|describe|tbd)\s*/?\s*(?:describe)?\s*$",
            "",
            text,
        ).strip()
        if text:
            result[key] = text
    return result


def pull_requests_in_range(repository, root, base_tag, target_sha):
    commit_shas = set(
        run(["git", "rev-list", f"{base_tag}..{target_sha}"], cwd=root).splitlines()
    )
    prs = closed_pull_requests(repository, root)
    return select_merged_pull_requests(prs, commit_shas)


def closed_pull_requests(repository, root):
    raw = run(
        [
            "gh",
            "api",
            "--paginate",
            "--slurp",
            f"repos/{repository}/pulls?state=closed&base=main&per_page=100",
        ],
        cwd=root,
    )
    pages = json.loads(raw)
    return [pr for page in pages for pr in page]


def select_merged_pull_requests(pull_requests, commit_shas):
    selected = [
        pr
        for pr in pull_requests
        if pr.get("merged_at") and pr.get("merge_commit_sha") in commit_shas
    ]
    return sorted(selected, key=lambda pr: (pr.get("merged_at", ""), int(pr["number"])))


def matching_release_pr(pull_requests, tag):
    title = f"chore(release): prepare {tag}"
    matches = [
        pr
        for pr in pull_requests
        if pr.get("merged_at")
        and pr.get("base", {}).get("ref", "main") == "main"
        and pr.get("title") == title
        and pr.get("merge_commit_sha")
    ]
    if len(matches) != 1:
        raise ValueError(
            f"Expected exactly one merged release PR titled '{title}', found {len(matches)}."
        )
    return matches[0]


def release_source(root, repository, tag):
    release_notes(root, tag)
    pull_request = matching_release_pr(closed_pull_requests(repository, root), tag)
    source_sha = str(pull_request["merge_commit_sha"])
    try:
        tag_sha = run(
            ["git", "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}"], cwd=root
        )
    except subprocess.CalledProcessError:
        tag_sha = ""
    if tag_sha and tag_sha != source_sha:
        raise ValueError(
            f"Existing tag {tag} points to {tag_sha}, not the merged release PR commit {source_sha}."
        )
    ancestor = subprocess.run(
        ["git", "merge-base", "--is-ancestor", source_sha, "HEAD"],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    if ancestor.returncode != 0:
        raise ValueError(
            f"Release PR commit {source_sha} is not reachable from the selected main branch."
        )
    return {
        "tag": tag,
        "source_sha": source_sha,
        "pull_request": pull_request["number"],
    }


def release_source_for_commit(root, repository, source_sha):
    if not re.fullmatch(r"[0-9a-f]{40}", source_sha):
        raise ValueError("Release source commit must be a full 40-character SHA-1.")
    matching = []
    for pr in closed_pull_requests(repository, root):
        if (
            pr.get("merged_at")
            and pr.get("base", {}).get("ref", "main") == "main"
            and pr.get("merge_commit_sha") == source_sha
        ):
            title_match = re.fullmatch(
                r"chore\(release\): prepare (v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))",
                str(pr.get("title", "")),
            )
            if title_match:
                matching.append(title_match.group(1))
    if not matching:
        return {"release": False, "source_sha": source_sha}
    if len(matching) != 1:
        raise ValueError(
            f"Expected one release PR for commit {source_sha}, found {len(matching)}."
        )
    result = release_source(root, repository, matching[0])
    result["release"] = True
    return result


def commits_in_range(root, base_tag, target_sha, repository):
    raw = run(
        [
            "git",
            "log",
            "--reverse",
            "--format=%H%x09%cs%x09%s",
            f"{base_tag}..{target_sha}",
        ],
        cwd=root,
    )
    rows = []
    for line in raw.splitlines():
        sha, committed, subject = line.split("\t", 2)
        rows.append(
            f"| {committed} | [`{sha[:8]}`](https://github.com/{repository}/commit/{sha}) | "
            f"{subject.replace('|', '\\|')} |"
        )
    return rows


def render_release(
    tag,
    base_tag,
    base_ref,
    target_sha,
    pull_requests,
    commits,
    repository,
    prepared_date=None,
):
    compare = f"https://github.com/{repository}/compare/{base_ref}...{target_sha}"
    baseline_url = (
        f"https://github.com/{repository}/releases/tag/{base_tag}"
        if base_ref == base_tag
        else f"https://github.com/{repository}/commit/{base_ref}"
    )
    prepared_date = prepared_date or datetime.now(timezone.utc).date().isoformat()
    lines = [
        f"# AverQel Kinesis {tag}",
        "",
        f"**Prepared:** {prepared_date}  ",
        f"**Tag:** `{tag}`  ",
        f"**Source commit:** [`{target_sha}`](https://github.com/{repository}/commit/{target_sha})  ",
        f"**Changes since:** [{base_tag}]({baseline_url})  ",
        f"**Source range:** [{base_tag}...{target_sha[:12]}]({compare})",
    ]
    grouped = {key: [] for _, key in RELEASE_SECTIONS}
    titles = []
    for pr in pull_requests:
        number = int(pr["number"])
        title = (
            str(pr.get("title") or f"Pull request #{number}")
            .replace("[", "\\[")
            .replace("]", "\\]")
        )
        url = str(
            pr.get("html_url") or f"https://github.com/{repository}/pull/{number}"
        )
        labels = sorted(str(label.get("name", "")) for label in pr.get("labels", []))
        details = release_details(str(pr.get("body") or ""))
        category = category_for(pr)
        default_key = {
            "Breaking Changes": "breaking",
            "Security": "security",
            "Features": "features",
            "Improvements": "improvements",
            "Fixes": "fixes",
            "Performance": "performance",
            "Desktop and Packaging": "platform",
            "Documentation": "documentation",
            "Dependencies": "dependencies",
            "Maintenance": "maintenance",
        }[category]
        summary = details.get("release_summary") or details.get("highlights")
        if not summary:
            summary = next(
                (
                    v
                    for k, v in details.items()
                    if k
                    not in {"testing", "operations", "compatibility", "limitations"}
                ),
                "",
            )
        raw_body = clean_description(str(pr.get("body") or ""))
        if not summary and not re.search(
            r"(?m)^\s{0,3}#{1,6}\s|\*\*[^*]+:\*\*", raw_body
        ):
            summary = raw_body
        item = f"- **[{title}]({url})** (#{number})"
        if summary:
            item += "\n  " + summary.replace("\n", "\n  ")
        elif labels:
            item += f"\n  Labels: {', '.join(f'`{label}`' for label in labels)}"
        grouped[default_key].append(item)
        titles.append(f"[{title}]({url})")
        for key, detail in details.items():
            if key not in {"release_summary", "highlights"}:
                grouped[key].append(
                    f"- **[{title}]({url})** (#{number})\n  {detail.replace(chr(10), chr(10) + '  ')}"
                )
        if details.get("highlights"):
            grouped["highlights"].append(
                f"- **[{title}]({url})** (#{number})\n  {details['highlights'].replace(chr(10), chr(10) + '  ')}"
            )
    if not grouped["release_summary"]:
        grouped["release_summary"].append(
            f"This release includes {len(pull_requests)} merged pull request(s) and {len(commits)} source commit(s) since `{base_tag}`."
        )
    for label, key in RELEASE_SECTIONS:
        if grouped[key]:
            lines.extend(["", f"## {label}", ""])
            lines.extend("\n\n".join(grouped[key]).splitlines())
    lines.extend(
        [
            "",
            "## Desktop downloads",
            "",
            "- Linux x64 and ARM64: DEB, RPM, and AppImage.",
            "- Windows x64 and ARM64: unsigned NSIS EXE installers.",
            "- `SHA256SUMS` verifies the published installer packages and release metadata.",
            "",
            "Windows installers are unsigned; Windows security policy may warn or block installation.",
        ]
    )
    if commits:
        lines.extend(
            [
                "",
                f"## Source commits ({len(commits)})",
                "",
                "| Date | Commit | Subject |",
                "| --- | --- | --- |",
                *commits,
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def render_index(changelog_dir, repository=""):
    entries = []
    for path in changelog_dir.glob("v*.md"):
        match = VERSION_FILE.fullmatch(path.name)
        if match:
            content = path.read_text(encoding="utf-8")
            date_match = re.search(
                r"(?m)^\*\*(?:Prepared|Tagged|Target commit date):\*\*\s*(\d{4}-\d{2}-\d{2})",
                content,
            )
            tag = path.stem
            entries.append(
                (
                    tuple(map(int, match.groups())),
                    tag,
                    date_match.group(1) if date_match else "—",
                    path.name,
                )
            )
    entries.sort(reverse=True)
    lines = [
        "# Changelog index",
        "",
        "Each changelog link opens the complete release record. Dates use the prepared, tagged, or target commit date recorded for that version.",
        "",
        "| Version | Date | GitHub release | Changelog |",
        "| --- | --- | --- | --- |",
    ]
    lines.extend(
        f"| `{tag}` | {date} | {f'[{tag}](https://github.com/{repository}/releases/tag/{tag})' if repository else f'`{tag}`'} | [{name}]({name}) |"
        for _, tag, date, name in entries
    )
    return "\n".join(lines) + "\n"


def update_versions(root, version):
    version_text = ".".join(map(str, version))
    manifest_path = root / ".release-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["version"] = version_text
    manifest.pop("baseline_commit", None)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    package_path = root / "applications/desktop/package.json"
    package = json.loads(package_path.read_text(encoding="utf-8"))
    package["version"] = version_text
    package_path.write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")

    pyproject = root / "applications/desktop/pyproject.toml"
    source = pyproject.read_text(encoding="utf-8")
    updated, count = re.subn(
        r'(?m)^(version\s*=\s*)"[^"]+"(?=\s*(?:#.*)?$)',
        rf'\g<1>"{version_text}"',
        source,
        count=1,
    )
    if count != 1:
        raise ValueError(
            "Could not update exactly one desktop project version in pyproject.toml."
        )
    pyproject.write_text(updated, encoding="utf-8")


def prepare(root, repository, target_sha):
    if run(["git", "rev-parse", "HEAD"], cwd=root) != target_sha:
        raise ValueError(
            "The checkout HEAD must match the requested release source commit."
        )
    if run(["git", "status", "--porcelain"], cwd=root):
        raise ValueError("Release preparation requires a clean checkout.")
    manifest = json.loads((root / ".release-manifest.json").read_text(encoding="utf-8"))
    base_tag, base_ref = resolve_baseline(root, manifest)
    ancestor = subprocess.run(
        ["git", "merge-base", "--is-ancestor", base_tag, target_sha],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    if ancestor.returncode != 0:
        raise ValueError(
            f"Baseline tag {base_tag} is not an ancestor of source commit {target_sha}."
        )
    pull_requests = pull_requests_in_range(repository, root, base_ref, target_sha)
    if not pull_requests:
        raise ValueError(
            f"No merged pull requests were found between {base_tag} and {target_sha[:12]}."
        )
    version = next_version(parse_version(base_tag), pull_requests)
    tag = "v" + ".".join(map(str, version))
    version_path = root / "CHANGELOGS" / f"{tag}.md"
    if version_path.exists():
        raise ValueError(
            f"Refusing to overwrite existing release record: {version_path.name}"
        )
    commits = commits_in_range(root, base_ref, target_sha, repository)
    prepared_date = datetime.now(timezone.utc).date().isoformat()
    content = render_release(
        tag,
        base_tag,
        base_ref,
        target_sha,
        pull_requests,
        commits,
        repository,
        prepared_date,
    )
    (root / "CHANGELOGS").mkdir(exist_ok=True)
    version_path.write_text(content, encoding="utf-8")
    update_versions(root, version)
    (root / "CHANGELOGS/CHANGELOG.md").write_text(
        render_index(root / "CHANGELOGS", repository), encoding="utf-8"
    )
    return {
        "tag": tag,
        "base_tag": base_tag,
        "source_sha": target_sha,
        "pull_request_count": len(pull_requests),
        "commit_count": len(commits),
        "version_file": f"CHANGELOGS/{tag}.md",
    }


def asset_name(platform, arch, extension):
    return f"AverQel-Kinesis-{platform}-{arch}.{extension}"


def release_notes(root, tag):
    parse_version(tag)
    version = tag[1:]
    manifest = json.loads((root / ".release-manifest.json").read_text(encoding="utf-8"))
    desktop = json.loads(
        (root / "applications/desktop/package.json").read_text(encoding="utf-8")
    )
    packaging = tomllib.loads(
        (root / "applications/desktop/pyproject.toml").read_text(encoding="utf-8")
    )
    if {manifest["version"], desktop["version"], packaging["project"]["version"]} != {
        version
    }:
        raise ValueError("Tag, release manifest, and desktop versions must match.")
    version_file = root / "CHANGELOGS" / f"{tag}.md"
    notes = version_file.read_text(encoding="utf-8")
    if not notes.lstrip().startswith(f"# AverQel Kinesis {tag}"):
        raise ValueError(f"Version file must contain the release record for {tag}.")
    if f"**Tag:** `{tag}`" not in notes:
        raise ValueError(f"Version file metadata must identify tag {tag}.")
    if "## Release Summary\n" not in notes:
        raise ValueError("Version file must contain a Release Summary section.")
    if re.search(r"(?m)^## .+\n\s*(?=## |\Z)", notes):
        raise ValueError("Version file contains an empty release section.")
    index = (root / "CHANGELOGS/CHANGELOG.md").read_text(encoding="utf-8")
    if f"[{tag}.md]({tag}.md)" not in index:
        raise ValueError(f"The changelog index must link to {tag}.md.")
    return notes


def stage_installers(source, destination, platform, arch):
    destination.mkdir(exist_ok=True)
    for extension in TARGET_FORMATS[platform]:
        matches = [
            path
            for path in source.iterdir()
            if path.suffix.casefold() == f".{extension}".casefold()
        ]
        if len(matches) != 1 or matches[0].is_symlink() or not matches[0].is_file():
            raise ValueError(f"Expected exactly one {extension} installer in {source}.")
        installer = matches[0]
        if not installer.stat().st_size:
            raise ValueError(f"Empty installer: {installer}")
        shutil.copyfile(installer, destination / asset_name(platform, arch, extension))


def write_checksums(directory):
    expected = {
        asset_name(platform, arch, extension)
        for platform, formats in TARGET_FORMATS.items()
        for arch in ARCHITECTURES
        for extension in formats
    }
    destination = directory / "SHA256SUMS"
    tag = parse_version_from_dir(directory)
    expected |= {
        f"CHANGELOG-{tag}.md",
        f"AverQel-Kinesis-{tag}-source.zip",
        f"AverQel-Kinesis-{tag}-source.tar.gz",
        "release-manifest.json",
    }
    files = {path.name: path for path in directory.iterdir() if path != destination}
    if set(files) != expected:
        raise ValueError(
            f"Incomplete installer set. Missing: {sorted(expected - files.keys())}. "
            f"Unexpected: {sorted(files.keys() - expected)}."
        )
    lines = []
    for name, path in sorted(files.items()):
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Expected a non-empty installer file: {name}")
        with path.open("rb") as installer:
            digest = hashlib.file_digest(installer, "sha256").hexdigest()
        lines.append(f"{digest}  {name}\n")
    destination.write_text("".join(lines), encoding="utf-8")


def parse_version_from_dir(directory):
    manifest_path = directory / "release-manifest.json"
    if not manifest_path.is_file():
        raise ValueError(
            "Release manifest is required before checksums can be generated."
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    tag = str(manifest.get("tag", ""))
    parse_version(tag)
    return tag


def digest_file(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def write_release_metadata(root, tag, source_sha, repository, directory):
    version = ".".join(map(str, parse_version(tag)))
    if not re.fullmatch(r"[0-9a-f]{40}", source_sha):
        raise ValueError("Release source commit must be a full 40-character SHA-1.")
    notes = release_notes(root, tag)
    directory.mkdir(parents=True, exist_ok=True)
    changelog_name = f"CHANGELOG-{tag}.md"
    changelog_path = directory / changelog_name
    changelog_path.write_text(notes, encoding="utf-8")
    source_archive_names = [
        f"AverQel-Kinesis-{tag}-source.zip",
        f"AverQel-Kinesis-{tag}-source.tar.gz",
    ]
    for archive_name, archive_format in zip(source_archive_names, ("zip", "tar.gz")):
        with (directory / archive_name).open("wb") as archive:
            subprocess.run(
                ["git", "archive", f"--format={archive_format}", source_sha],
                cwd=root,
                check=True,
                stdout=archive,
            )
    expected = {
        asset_name(platform, arch, extension)
        for platform, formats in TARGET_FORMATS.items()
        for arch in ARCHITECTURES
        for extension in formats
    }
    actual_packages = {p.name for p in directory.iterdir() if p.name in expected}
    if actual_packages != expected:
        raise ValueError(
            f"Incomplete installer set. Missing: {sorted(expected - actual_packages)}."
        )
    assets = []
    for name in sorted(expected | {changelog_name} | set(source_archive_names)):
        path = directory / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Expected a non-empty release asset: {name}")
        if name == changelog_name:
            platform, architecture, package_format = "source", "any", "markdown"
        elif name in source_archive_names:
            platform, architecture = "source", "any"
            package_format = "tar.gz" if name.endswith(".tar.gz") else "zip"
        else:
            match = re.fullmatch(
                r"AverQel-Kinesis-(linux|windows)-(x64|arm64)\.(deb|rpm|AppImage|exe)",
                name,
            )
            if not match:
                raise ValueError(f"Unexpected package asset name: {name}")
            platform, architecture, package_format = match.groups()
        assets.append(
            {
                "name": name,
                "platform": platform,
                "architecture": architecture,
                "format": package_format,
                "size_bytes": path.stat().st_size,
                "sha256": digest_file(path),
                "download_url": f"https://github.com/{repository}/releases/download/{tag}/{name}",
            }
        )
    manifest = {
        "schema_version": 1,
        "product": "AverQel Kinesis",
        "version": version,
        "tag": tag,
        "source_commit": source_sha,
        "source_commit_url": f"https://github.com/{repository}/commit/{source_sha}",
        "source_archives": [
            {
                "name": name,
                "download_url": f"https://github.com/{repository}/releases/download/{tag}/{name}",
                "sha256": digest_file(directory / name),
            }
            for name in source_archive_names
        ],
        "changelog": changelog_name,
        "assets": assets,
        "checksum_file": "SHA256SUMS",
        "checksum_scope": "All listed release assets plus release-manifest.json; SHA256SUMS does not hash itself.",
    }
    (directory / "release-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def verify_release_assets(directory, tag):
    version = ".".join(map(str, parse_version(tag)))
    manifest_path = directory / "release-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if (manifest.get("tag"), manifest.get("version")) != (tag, version):
        raise ValueError(
            "Release manifest tag and version do not match the requested release."
        )
    if not re.fullmatch(r"[0-9a-f]{40}", str(manifest.get("source_commit", ""))):
        raise ValueError(
            "Release manifest must identify the exact 40-character source commit."
        )
    expected = {
        asset_name(platform, arch, extension)
        for platform, formats in TARGET_FORMATS.items()
        for arch in ARCHITECTURES
        for extension in formats
    } | {
        f"CHANGELOG-{tag}.md",
        f"AverQel-Kinesis-{tag}-source.zip",
        f"AverQel-Kinesis-{tag}-source.tar.gz",
        "release-manifest.json",
    }
    checksums = directory / "SHA256SUMS"
    if not checksums.is_file() or checksums.is_symlink():
        raise ValueError("SHA256SUMS is missing or is not a regular file.")
    lines = checksums.read_text(encoding="utf-8").splitlines()
    parsed = {}
    for line in lines:
        match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9._-]+)", line)
        if not match or match.group(2) in parsed:
            raise ValueError("SHA256SUMS contains an invalid or duplicate entry.")
        parsed[match.group(2)] = match.group(1)
    if set(parsed) != expected:
        raise ValueError(
            f"SHA256SUMS asset set mismatch. Missing: {sorted(expected - parsed.keys())}; unexpected: {sorted(parsed.keys() - expected)}."
        )
    manifest_assets = manifest.get("assets", [])
    if len(manifest_assets) != len(expected - {"release-manifest.json"}) or {
        a.get("name") for a in manifest_assets
    } != expected - {"release-manifest.json"}:
        raise ValueError(
            "Release manifest asset inventory does not match the expected packages and changelog."
        )
    for name in sorted(expected):
        path = directory / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Missing, empty, or unsafe release asset: {name}")
        digest = digest_file(path)
        if parsed[name] != digest:
            raise ValueError(f"SHA-256 mismatch for {name}.")
    for asset in manifest_assets:
        path = directory / asset["name"]
        if (
            asset.get("sha256") != digest_file(path)
            or asset.get("size_bytes") != path.stat().st_size
        ):
            raise ValueError(f"Release manifest metadata mismatch for {path.name}.")
    extra_files = (
        {p.name for p in directory.iterdir() if p.is_file()} - expected - {"SHA256SUMS"}
    )
    if extra_files:
        raise ValueError(f"Unexpected files in release assets: {sorted(extra_files)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_command = commands.add_parser("prepare")
    prepare_command.add_argument("--repository", required=True)
    prepare_command.add_argument("--target-sha", required=True)
    commands.add_parser("notes").add_argument("tag")
    source = commands.add_parser("source")
    source.add_argument("tag")
    source.add_argument("--repository", required=True)
    source_commit = commands.add_parser("source-commit")
    source_commit.add_argument("source_sha")
    source_commit.add_argument("--repository", required=True)
    commands.add_parser("checksums").add_argument("directory", type=Path)
    metadata = commands.add_parser("metadata")
    metadata.add_argument("tag")
    metadata.add_argument("source_sha")
    metadata.add_argument("repository")
    metadata.add_argument("directory", type=Path)
    verify = commands.add_parser("verify")
    verify.add_argument("directory", type=Path)
    verify.add_argument("tag")
    stage = commands.add_parser("stage")
    stage.add_argument("platform", choices=TARGET_FORMATS)
    stage.add_argument("arch", choices=ARCHITECTURES)
    args = parser.parse_args()
    try:
        root = Path.cwd()
        if args.command == "prepare":
            result = prepare(root, args.repository, args.target_sha)
            print(json.dumps(result, sort_keys=True))
        elif args.command == "notes":
            print(release_notes(root, args.tag), end="")
        elif args.command == "source":
            result = release_source(root, args.repository, args.tag)
            print(json.dumps(result, sort_keys=True))
        elif args.command == "source-commit":
            result = release_source_for_commit(root, args.repository, args.source_sha)
            print(json.dumps(result, sort_keys=True))
        elif args.command == "checksums":
            write_checksums(args.directory)
        elif args.command == "metadata":
            write_release_metadata(
                root, args.tag, args.source_sha, args.repository, args.directory
            )
        elif args.command == "verify":
            verify_release_assets(args.directory, args.tag)
        else:
            stage_installers(
                Path("applications/desktop/release"),
                Path("release-assets"),
                args.platform,
                args.arch,
            )
    except (
        OSError,
        ValueError,
        KeyError,
        subprocess.CalledProcessError,
        json.JSONDecodeError,
    ) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
