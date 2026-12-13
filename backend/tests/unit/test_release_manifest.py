import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / ".github/scripts/release-files.py"
pytestmark = pytest.mark.unit_no_db


def run_release(root, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def test_stage_only_the_expected_files_with_canonical_names(tmp_path):
    output = tmp_path / "applications/desktop/release"
    output.mkdir(parents=True)
    (output / "unpacked").mkdir()
    (output / "metadata.yml").write_text("ignored")
    for platform, extensions in {
        "linux": ["deb", "rpm", "AppImage"],
        "windows": ["exe"],
    }.items():
        for arch in ("x64", "arm64"):
            for extension in extensions:
                (output / f"package.{extension}").write_bytes(f"{platform}/{arch}".encode())
            result = run_release(tmp_path, "stage", platform, arch)
            assert result.returncode == 0, result.stderr
            for extension in extensions:
                staged = (
                    tmp_path / "release-assets" / f"AverQel-Kinesis-{platform}-{arch}.{extension}"
                )
                assert staged.read_bytes() == f"{platform}/{arch}".encode()
                (output / f"package.{extension}").unlink()


def test_staging_rejects_duplicate_installers(tmp_path):
    output = tmp_path / "applications/desktop/release"
    output.mkdir(parents=True)
    for name in ("first.exe", "second.exe"):
        (output / name).write_bytes(b"installer")
    assert run_release(tmp_path, "stage", "windows", "x64").returncode != 0


def test_release_manifest_and_checksums(tmp_path):
    assets = tmp_path / "release-assets"
    assets.mkdir()
    installers = [
        "AverQel-Kinesis-linux-x64.deb",
        "AverQel-Kinesis-linux-x64.rpm",
        "AverQel-Kinesis-linux-x64.AppImage",
        "AverQel-Kinesis-linux-arm64.deb",
        "AverQel-Kinesis-linux-arm64.rpm",
        "AverQel-Kinesis-linux-arm64.AppImage",
        "AverQel-Kinesis-windows-x64.exe",
        "AverQel-Kinesis-windows-arm64.exe",
    ]
    for name in installers:
        (assets / name).write_bytes(name.encode())
    # Missing source archives must fail before anything is written.
    result = run_release(tmp_path, "manifest", "v1.1.0", "a" * 40, "example/app", "release-assets")
    assert result.returncode != 0
    for name in (
        "AverQel-Kinesis-v1.1.0-source.zip",
        "AverQel-Kinesis-v1.1.0-source.tar.gz",
    ):
        (assets / name).write_bytes(b"source-archive")
    result = run_release(tmp_path, "manifest", "v1.1.0", "a" * 40, "example/app", "release-assets")
    assert result.returncode == 0, result.stderr
    manifest = json.loads((assets / "release-manifest.json").read_text(encoding="utf-8"))
    assert manifest["tag"] == "v1.1.0"
    assert manifest["version"] == "1.1.0"
    assert manifest["source_commit"] == "a" * 40
    assert len(manifest["assets"]) == 10
    assert len(manifest["source_archives"]) == 2
    deb = next(
        asset for asset in manifest["assets"] if asset["name"] == "AverQel-Kinesis-linux-x64.deb"
    )
    assert deb["platform"] == "linux"
    assert deb["architecture"] == "x64"
    assert deb["sha256"] == hashlib.sha256(deb["name"].encode()).hexdigest()
    result = run_release(tmp_path, "checksums", "release-assets")
    assert result.returncode == 0, result.stderr
    lines = (assets / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 11
    if shutil.which("sha256sum"):
        verify = subprocess.run(
            ["sha256sum", "-c", "SHA256SUMS"],
            cwd=assets,
            capture_output=True,
            text=True,
            check=False,
        )
        assert verify.returncode == 0, verify.stderr
        (assets / "AverQel-Kinesis-linux-x64.deb").write_bytes(b"tampered")
        verify = subprocess.run(
            ["sha256sum", "-c", "SHA256SUMS"],
            cwd=assets,
            capture_output=True,
            text=True,
            check=False,
        )
        assert verify.returncode != 0


def test_desktop_pnpm_approves_only_the_reviewed_installer_build_script():
    policy = (ROOT / "applications/desktop/pnpm-workspace.yaml").read_text(encoding="utf-8")
    assert yaml.safe_load(policy) == {
        "packages": ["."],
        "allowBuilds": {"electron-winstaller": True},
    }
