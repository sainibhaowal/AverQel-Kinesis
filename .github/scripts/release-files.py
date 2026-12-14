"""Stage desktop installers and build release manifest/checksum files."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

TARGET_FORMATS = {"linux": ("deb", "rpm", "AppImage"), "windows": ("exe",)}
ARCHITECTURES = ("x64", "arm64")
STABLE_TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z")
INSTALLER_NAME = re.compile(
    r"AverQel-Kinesis-(linux|windows)-(x64|arm64)\.(deb|rpm|AppImage|exe)"
)


def asset_name(platform, arch, extension):
    return f"AverQel-Kinesis-{platform}-{arch}.{extension}"


def installer_names():
    return {
        asset_name(platform, arch, extension)
        for platform, formats in TARGET_FORMATS.items()
        for arch in ARCHITECTURES
        for extension in formats
    }


def source_archive_names(tag):
    return [
        f"AverQel-Kinesis-{tag}-source.zip",
        f"AverQel-Kinesis-{tag}-source.tar.gz",
    ]


def parse_version(tag):
    match = STABLE_TAG.fullmatch(tag)
    if not match:
        raise ValueError(f"Not a stable semantic version tag: {tag}")
    return tuple(map(int, match.groups()))


def digest_file(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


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


def write_release_manifest(tag, source_sha, repository, directory):
    version = ".".join(map(str, parse_version(tag)))
    if not re.fullmatch(r"[0-9a-f]{40}", source_sha):
        raise ValueError("Release source commit must be a full 40-character SHA-1.")
    sources = source_archive_names(tag)
    expected = installer_names() | set(sources)
    actual = {path.name for path in directory.iterdir()}
    if actual != expected:
        raise ValueError(
            f"Release asset set mismatch. Missing: {sorted(expected - actual)}; "
            f"unexpected: {sorted(actual - expected)}."
        )
    assets = []
    for name in sorted(expected):
        path = directory / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Expected a non-empty release asset: {name}")
        if name in sources:
            platform, architecture = "source", "any"
            package_format = "tar.gz" if name.endswith(".tar.gz") else "zip"
        else:
            match = INSTALLER_NAME.fullmatch(name)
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
                "download_url": (
                    f"https://github.com/{repository}/releases/download/{tag}/{name}"
                ),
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
                "download_url": (
                    f"https://github.com/{repository}/releases/download/{tag}/{name}"
                ),
                "sha256": digest_file(directory / name),
            }
            for name in sources
        ],
        "assets": assets,
        "checksum_file": "SHA256SUMS",
        "checksum_scope": (
            "All listed release assets plus release-manifest.json; "
            "SHA256SUMS does not hash itself."
        ),
    }
    (directory / "release-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def write_checksums(directory):
    manifest_path = directory / "release-manifest.json"
    if not manifest_path.is_file():
        raise ValueError(
            "Release manifest is required before checksums can be generated."
        )
    tag = str(json.loads(manifest_path.read_text(encoding="utf-8")).get("tag", ""))
    parse_version(tag)
    expected = (
        installer_names() | set(source_archive_names(tag)) | {"release-manifest.json"}
    )
    actual = {
        path.name
        for path in directory.iterdir()
        if path.is_file() and path.name != "SHA256SUMS"
    }
    if actual != expected:
        raise ValueError(
            f"Release asset set mismatch. Missing: {sorted(expected - actual)}; "
            f"unexpected: {sorted(actual - expected)}."
        )
    lines = []
    for name in sorted(expected):
        path = directory / name
        if path.is_symlink() or not path.stat().st_size:
            raise ValueError(f"Expected a non-empty release asset: {name}")
        lines.append(f"{digest_file(path)}  {name}\n")
    (directory / "SHA256SUMS").write_text("".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    stage = commands.add_parser("stage")
    stage.add_argument("platform", choices=TARGET_FORMATS)
    stage.add_argument("arch", choices=ARCHITECTURES)
    manifest = commands.add_parser("manifest")
    manifest.add_argument("tag")
    manifest.add_argument("source_sha")
    manifest.add_argument("repository")
    manifest.add_argument("directory", type=Path)
    checksums = commands.add_parser("checksums")
    checksums.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "stage":
            stage_installers(
                Path("applications/desktop/release"),
                Path("release-assets"),
                args.platform,
                args.arch,
            )
        elif args.command == "manifest":
            write_release_manifest(
                args.tag, args.source_sha, args.repository, args.directory
            )
        else:
            write_checksums(args.directory)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
