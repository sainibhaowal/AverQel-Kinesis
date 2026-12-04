from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).parents[1] / "prepare-release-notes.py"
SPEC = importlib.util.spec_from_file_location("prepare_release_notes", SCRIPT)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class PrepareReleaseNotesTests(unittest.TestCase):
    def setUp(self):
        self.generated = """## What's Changed

### New Features

- Add project search in folders by @dev in https://github.com/acme/app/pull/42

### Bug Fixes

- Fix expired provider token handling by @dev in https://github.com/acme/app/pull/43

## New Contributors

- @dev made their first contribution

## Full Changelog

https://github.com/acme/app/compare/v1.1.0...v1.2.0
"""

    def test_source_release_contains_sources_notes_and_explicit_installer_boundary(self):
        markdown, body, summary = module.build_notes(
            tag="v0.3.2",
            channel="source",
            repository="acme/app",
            target_sha="a" * 40,
            previous_tag="v0.3.1",
            release_date="2026-12-04",
            generated_notes=self.generated,
        )
        self.assertIn("Source code (ZIP)", markdown)
        self.assertIn("Desktop installers are published separately", markdown)
        self.assertIn("### New Features", markdown)
        self.assertIn("CHANGELOG-v0.3.2.md", body)
        self.assertIn("v0.3.1...v0.3.2", body)
        self.assertEqual(summary, "2 merged PRs across 2 change categories.")

    def test_desktop_release_documents_supported_installers_and_checksums(self):
        _markdown, body, _summary = module.build_notes(
            tag="v1.2.0",
            channel="desktop",
            repository="acme/app",
            target_sha="b" * 40,
            previous_tag="v1.1.0",
            release_date="2026-12-04",
            generated_notes=self.generated,
        )
        self.assertIn("Linux | x64, ARM64 | `.deb`, `.rpm`, AppImage", body)
        self.assertIn("release-manifest.json", body)
        self.assertIn("signed/notarized", body)

    def test_invalid_channel_version_is_refused(self):
        with self.assertRaisesRegex(ValueError, "v0.3.x"):
            module.validate_tag("v0.4.0", "source")
        with self.assertRaisesRegex(ValueError, "nonzero major"):
            module.validate_tag("v0.3.2", "desktop")

    def test_index_update_is_sorted_and_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            index = Path(directory) / "CHANGELOG.md"
            index.write_text(
                "# Changelog\n\n## Unreleased\n\n## Published versions\n\n"
                "| Version | Released | Summary |\n| --- | --- | --- |\n"
                "| [v0.3.0](v0.3.0.md) | 2026-12-01 | Baseline. |\n\nRelease details.\n",
                encoding="utf-8",
            )
            module.update_index(index, "v0.3.2", "2026-12-04", "2 merged PRs across 2 categories.")
            module.update_index(index, "v0.3.2", "2026-12-04", "2 merged PRs across 2 categories.")
            content = index.read_text(encoding="utf-8")
            self.assertLess(content.index("[v0.3.2]"), content.index("[v0.3.0]"))
            self.assertEqual(content.count("[v0.3.2]"), 1)
            self.assertIn("Release details.", content)

    def test_release_body_uses_github_category_headings_once(self):
        _markdown, body, _summary = module.build_notes(
            tag="v0.3.2",
            channel="source",
            repository="acme/app",
            target_sha="a" * 40,
            previous_tag="v0.3.1",
            release_date="2026-12-04",
            generated_notes=self.generated,
        )
        self.assertEqual(body.count("## What's Changed"), 1)
        self.assertNotIn("## Changes in this version", body)


class PullRequestPaginationTests(unittest.TestCase):
    def test_flattens_paginated_and_flat_gh_output(self):
        backfill_path = Path(__file__).parents[1] / "backfill-release-labels.py"
        backfill_spec = importlib.util.spec_from_file_location("backfill_release_labels", backfill_path)
        assert backfill_spec and backfill_spec.loader
        backfill = importlib.util.module_from_spec(backfill_spec)
        backfill_spec.loader.exec_module(backfill)
        first = {"number": 1}
        second = {"number": 2}
        self.assertEqual(backfill.flatten_pull_request_pages([[first], [second]]), [first, second])
        self.assertEqual(backfill.flatten_pull_request_pages([first, second]), [first, second])
        with self.assertRaisesRegex(ValueError, "unexpected"):
            backfill.flatten_pull_request_pages({"number": 1})


if __name__ == "__main__":
    unittest.main()
