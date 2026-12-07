from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "mark-desktop-release-published.py"
SPEC = importlib.util.spec_from_file_location("mark_desktop_release_published", SCRIPT)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


@pytest.fixture
def source_release_body() -> str:
    return (
        "**Source only release · 2026-12-07**\n\n"
        "## Downloads\n\n"
        "- Source code (ZIP)\n"
        "- Desktop installers can be built later and attached to this same version's release page.\n"
    )


def test_updates_source_release_body_for_published_desktop_assets(
    source_release_body: str,
) -> None:
    updated = module.update_release_body(source_release_body)

    assert "**Source and desktop application release · 2026-12-07**" in updated
    assert (
        "Verified desktop installers for Linux, Windows, and macOS are attached below."
        in updated
    )
    assert "## Desktop installers" in updated
    assert "release-manifest.json" in updated
    assert "Source only release" not in updated


def test_update_is_idempotent(source_release_body: str) -> None:
    updated = module.update_release_body(source_release_body)
    updated_again = module.update_release_body(updated)

    assert updated_again == updated
    assert updated_again.count("## Desktop installers") == 1


def test_refuses_to_edit_a_release_with_unexpected_notes() -> None:
    with pytest.raises(ValueError, match="expected source release"):
        module.update_release_body("Unrelated release body")


def test_refuses_malformed_desktop_note_markers() -> None:
    with pytest.raises(ValueError, match="markers are malformed"):
        module.update_release_body("<!-- kinesis-desktop-installers:start -->")
