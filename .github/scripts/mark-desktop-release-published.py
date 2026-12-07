#!/usr/bin/env python3
"""Update source release notes after verified desktop assets are attached."""

from __future__ import annotations

import argparse
from pathlib import Path

PENDING_LINE = "- Desktop installers can be built later and attached to this same version's release page."
START_MARKER = "<!-- kinesis-desktop-installers:start -->"
END_MARKER = "<!-- kinesis-desktop-installers:end -->"
INSTALLER_SECTION = f"""{START_MARKER}

## Desktop installers

Verified installers are attached to this release for Linux (x64 and ARM64),
Windows (x64 and ARM64), and macOS (Intel and Apple Silicon). Linux packages
include `.deb`, `.rpm`, and AppImage formats; Windows packages are `.exe`
installers; macOS packages are `.dmg` images. Download `release-manifest.json`
for SHA-256 checksums of the stable Linux x64 `.deb` and Windows x64 `.exe`.

{END_MARKER}"""


def update_release_body(body: str) -> str:
    if START_MARKER in body or END_MARKER in body:
        if body.count(START_MARKER) != 1 or body.count(END_MARKER) != 1:
            raise ValueError("Desktop installer note markers are malformed.")
        start = body.index(START_MARKER)
        end = body.index(END_MARKER) + len(END_MARKER)
        return body[:start] + INSTALLER_SECTION + body[end:]

    source_header = "**Source only release ·"
    if source_header not in body or PENDING_LINE not in body:
        raise ValueError("Release notes do not match the expected source release.")
    updated = body.replace(
        source_header, "**Source and desktop application release ·", 1
    ).replace(
        PENDING_LINE,
        "- Verified desktop installers for Linux, Windows, and macOS are attached below.",
        1,
    )
    return f"{updated.rstrip()}\n\n{INSTALLER_SECTION}\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        updated = update_release_body(args.input.read_text(encoding="utf-8"))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(updated, encoding="utf-8")
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
