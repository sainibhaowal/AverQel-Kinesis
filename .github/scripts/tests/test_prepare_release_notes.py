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

    def test_source_release_contains_sources_notes_and_explicit_installer_boundary(
        self,
    ):
        markdown, body, summary = module.build_notes(
            tag="v1.0.3",
            channel="source",
            repository="acme/app",
            target_sha="a" * 40,
            previous_tag="v1.0.2",
            release_date="2026-12-04",
            generated_notes=self.generated,
            pr_details="### New Features\n\n- Add project folder search.",
        )
        self.assertIn("Source code (ZIP)", markdown)
        self.assertIn("attached to this same version's release page", markdown)
        self.assertIn("### New Features", markdown)
        self.assertIn("## Detailed pull-request records", markdown)
        self.assertIn("CHANGELOG-v1.0.3.md", body)
        self.assertIn("v1.0.2...v1.0.3", body)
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
        with self.assertRaisesRegex(ValueError, "nonzero-major"):
            module.validate_tag("v0.3.2", "source")
        with self.assertRaisesRegex(ValueError, "nonzero major"):
            module.validate_tag("v0.3.2", "desktop")

    def test_index_update_is_sorted_and_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            index = Path(directory) / "CHANGELOG.md"
            index.write_text(
                "# Changelog\n\n## Unreleased\n\n### Fixed\n\n- Fix a bug.\n\n## Published versions\n\n"
                "Future versions are added to this historical index.\n\n"
                "| Version | Release | Released | Summary |\n| --- | --- | --- | --- |\n"
                "| [v1.0.2](v1.0.2.md) | Source only | 2026-12-04 | Baseline. |\n\nRelease details.\n",
                encoding="utf-8",
            )
            module.update_index(
                index,
                "v1.0.3",
                "2026-12-05",
                "2 merged PRs across 2 categories.",
                "source",
            )
            module.update_index(
                index,
                "v1.0.3",
                "2026-12-05",
                "2 merged PRs across 2 categories.",
                "source",
            )
            content = index.read_text(encoding="utf-8")
            self.assertLess(content.index("[v1.0.3]"), content.index("[v1.0.2]"))
            self.assertEqual(content.count("[v1.0.3]"), 1)
            self.assertIn("| Source only | 2026-12-05 |", content)
            self.assertIn(
                "Future versions are added to this historical index.\n\n| Version |",
                content,
            )
            self.assertIn("Release details.", content)
            self.assertIn("## Unreleased\n\n## Published versions", content)

    def test_index_update_handles_the_repository_published_versions_preamble(self):
        source_index = Path(__file__).parents[3] / "CHANGELOGS" / "CHANGELOG.md"
        original = source_index.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            index = Path(directory) / "CHANGELOG.md"
            index.write_text(original, encoding="utf-8")

            module.update_index(
                index,
                "v1.0.3",
                "2026-12-08",
                "1 merged PR across 1 change category.",
                "source",
            )

            content = index.read_text(encoding="utf-8")
            self.assertIn(
                "Future\nsource release versions and their notes are listed on the\n"
                "[GitHub Releases page]",
                content,
            )
            self.assertLess(content.index("[v1.0.3]"), content.index("[v1.0.2]"))
            self.assertIn("## Archived version alias", content)
            self.assertIn(
                "The former `v0.3.0` release notes are preserved as [`v0.3.0.md`]",
                content,
            )

    def test_release_body_uses_github_category_headings_once(self):
        _markdown, body, _summary = module.build_notes(
            tag="v1.0.3",
            channel="source",
            repository="acme/app",
            target_sha="a" * 40,
            previous_tag="v1.0.2",
            release_date="2026-12-04",
            generated_notes=self.generated,
        )
        self.assertEqual(body.count("## What's Changed"), 1)
        self.assertNotIn("## Changes in this version", body)

    def test_source_release_assets_exclude_desktop_installers(self):
        workflow = (
            Path(__file__).parents[2] / "workflows/source-release.yml"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "files: release-output/CHANGELOG-${{ needs.plan.outputs.tag }}.md", workflow
        )
        self.assertNotIn("artifacts/*", workflow)
        self.assertNotIn(".deb", workflow)
        self.assertNotIn(".exe", workflow)
        self.assertIn("Open a protected-branch changelog pull request", workflow)
        self.assertIn("CHANGELOGS/${{ needs.plan.outputs.tag }}.md", workflow)
        self.assertIn("CHANGELOGS/CHANGELOG.md", workflow)

    def test_merge_time_details_are_included_in_release_notes(self):
        _markdown, body, _summary = module.build_notes(
            tag="v1.0.3",
            channel="source",
            repository="acme/app",
            target_sha="a" * 40,
            previous_tag="v1.0.2",
            release_date="2026-12-05",
            generated_notes=self.generated,
            pr_details="### Removed\n\n- Removed the retired import endpoint.",
        )
        self.assertIn("## Detailed pull-request records", body)
        self.assertIn("Removed the retired import endpoint", body)

    def test_release_includes_only_pull_request_records_in_this_range(self):
        with tempfile.TemporaryDirectory() as directory:
            notes_dir = Path(directory)
            (notes_dir / "pr-42.md").write_text("Record for PR 42", encoding="utf-8")
            (notes_dir / "pr-43.md").write_text("Record for PR 43", encoding="utf-8")
            records = module.collect_pr_details(
                notes_dir,
                "- Entry https://github.com/acme/app/pull/42\n"
                "- Entry https://github.com/acme/app/pull/42\n",
            )
            self.assertEqual(records, "Record for PR 42")


class PullRequestPaginationTests(unittest.TestCase):
    def test_flattens_paginated_and_flat_gh_output(self):
        backfill_path = Path(__file__).parents[1] / "backfill-release-labels.py"
        backfill_spec = importlib.util.spec_from_file_location(
            "backfill_release_labels", backfill_path
        )
        assert backfill_spec and backfill_spec.loader
        backfill = importlib.util.module_from_spec(backfill_spec)
        backfill_spec.loader.exec_module(backfill)
        first = {"number": 1}
        second = {"number": 2}
        self.assertEqual(
            backfill.flatten_pull_request_pages([[first], [second]]), [first, second]
        )
        self.assertEqual(
            backfill.flatten_pull_request_pages([first, second]), [first, second]
        )
        with self.assertRaisesRegex(ValueError, "unexpected"):
            backfill.flatten_pull_request_pages({"number": 1})


if __name__ == "__main__":
    unittest.main()
