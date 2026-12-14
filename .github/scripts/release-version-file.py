"""Write version/vX.Y.Z.md for the version in the release pull request.

Extracts the new release section from version/CHANGELOG.md (written by
Release Please) into a standalone version/vX.Y.Z.md file. Historical
version files without the generated marker are never touched; stale
generated files from an earlier proposed version are removed.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

MARKER = "<!-- generated-by: release-version-file -->"
VERSION_FILE_NAME = re.compile(
    r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.md\Z"
)


def section_for_version(changelog, version):
    heading = re.search(rf"(?m)^## \[(?:v)?{re.escape(version)}\]", changelog)
    if not heading:
        raise ValueError(f"CHANGELOG.md has no release section for {version}.")
    next_heading = re.search(r"(?m)^## \[", changelog[heading.start() + 1 :])
    end = heading.start() + 1 + next_heading.start() if next_heading else len(changelog)
    section = changelog[heading.start() : end].strip()
    if not [line for line in section.splitlines()[1:] if line.strip()]:
        raise ValueError(f"CHANGELOG.md release section for {version} is empty.")
    return section


def render_version_file(version, section):
    return f"# AverQel Kinesis v{version}\n\n{MARKER}\n\n{section}\n"


def write_version_file(root):
    version_dir = root / "version"
    version = (version_dir / "version.txt").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", version):
        raise ValueError(
            f"Not a stable semantic version in version/version.txt: {version}"
        )
    changelog = (version_dir / "CHANGELOG.md").read_text(encoding="utf-8")
    content = render_version_file(version, section_for_version(changelog, version))
    changed = False
    for path in sorted(version_dir.glob("v*.md")):
        match = VERSION_FILE_NAME.fullmatch(path.name)
        if not match:
            continue
        existing = path.read_text(encoding="utf-8")
        file_version = ".".join(match.groups())
        if file_version != version and MARKER in existing:
            path.unlink()
            changed = True
    target = version_dir / f"v{version}.md"
    if not target.is_file() or target.read_text(encoding="utf-8") != content:
        target.write_text(content, encoding="utf-8")
        changed = True
    return version, changed


def main():
    try:
        version, changed = write_version_file(Path.cwd())
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with Path(output).open("a", encoding="utf-8") as stream:
            stream.write(f"version={version}\n")
            stream.write(f"changed={str(changed).lower()}\n")
    print(f"version/v{version}.md changed={changed}")


if __name__ == "__main__":
    main()
