from __future__ import annotations

from pathlib import Path

import pytest
from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[2]
REQUIREMENTS = ROOT / "requirements.txt"
pytestmark = pytest.mark.unit_no_db


def _selected_pins(*, sys_platform: str, platform_machine: str) -> dict[str, list[str]]:
    environment = default_environment()
    environment.update(
        {
            "sys_platform": sys_platform,
            "platform_machine": platform_machine,
            "python_version": "3.12",
            "python_full_version": "3.12.14",
        }
    )
    selected: dict[str, list[str]] = {}

    for raw_line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", "-")):
            continue
        requirement = Requirement(line)
        if requirement.marker is not None and not requirement.marker.evaluate(environment):
            continue
        selected.setdefault(canonicalize_name(requirement.name), []).append(
            str(requirement.specifier)
        )
    return selected


def _only_pin(selected: dict[str, list[str]], package: str) -> str:
    pins = selected[canonicalize_name(package)]
    assert len(pins) == 1
    return pins[0]


_REMOVED_HEAVY_ML = (
    "torch",
    "transformers",
    "huggingface-hub",
    "sentence-transformers",
    "paddlepaddle",
    "paddleocr",
)


@pytest.mark.parametrize(
    ("sys_platform", "platform_machine"),
    [
        ("darwin", "x86_64"),
        ("darwin", "arm64"),
        ("linux", "x86_64"),
        ("linux", "aarch64"),
        ("win32", "AMD64"),
    ],
)
def test_desktop_targets_use_lightweight_cpu_onnx_runtime_without_heavy_ml(
    sys_platform: str, platform_machine: str
) -> None:
    selected = _selected_pins(
        sys_platform=sys_platform,
        platform_machine=platform_machine,
    )

    for removed in _REMOVED_HEAVY_ML:
        assert canonicalize_name(removed) not in selected
    assert _only_pin(selected, "tokenizers") == "==0.22.2"
    assert _only_pin(selected, "rapidocr") == "==3.10.0"
    assert _only_pin(selected, "qdrant-edge-py") == "==0.9.0"
    backend_spec = (ROOT / "averqel-backend.spec").read_text(encoding="utf-8")
    assert '"qdrant_edge"' in backend_spec
    desktop_pyproject = (ROOT.parent / "applications/desktop/pyproject.toml").read_text(
        encoding="utf-8"
    )
    assert '"qdrant_edge"' in desktop_pyproject
    assert '"rapidocr"' in backend_spec
    assert '"rapidocr_onnxruntime"' not in backend_spec
    assert _only_pin(selected, "cryptography") == "==50.0.2"
    expected_ort = (
        "==1.23.2" if (sys_platform, platform_machine) == ("darwin", "x86_64") else "==1.27.0"
    )
    assert _only_pin(selected, "onnxruntime") == expected_ort


def test_windows_arm64_build_uses_the_x64_python_runtime_for_onnx_support() -> None:
    # The ARM64 Electron shell bundles this x64 backend under Windows 11 emulation.
    selected = _selected_pins(sys_platform="win32", platform_machine="AMD64")

    assert _only_pin(selected, "onnxruntime") == "==1.27.0"
    workflow = (ROOT.parent / ".github/workflows/desktop-packaging.yml").read_text(encoding="utf-8")
    assert "Set up x64 Python for the Windows ARM64 backend runtime" in workflow
    assert "architecture: x64" in workflow
