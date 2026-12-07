from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
from unittest.mock import patch
import unittest


SCRIPT = Path(__file__).parents[1] / "backfill-pr-changelog-records.py"
SPEC = importlib.util.spec_from_file_location("backfill_pr_changelog_records", SCRIPT)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class BackfillPullRequestChangelogTests(unittest.TestCase):
    def test_selects_only_merged_pull_requests_in_release_range(self):
        pull_requests = [
            {"number": 1, "merged_at": "2026-12-01", "merge_commit_sha": "a"},
            {"number": 2, "merged_at": None, "merge_commit_sha": None},
            {"number": 3, "merged_at": "2026-12-02", "merge_commit_sha": "c"},
        ]
        with patch.object(
            module.backfill, "in_release_range", side_effect=[True, True]
        ):
            selected = module.merged_prs_in_range(pull_requests, "base", "target")
        self.assertEqual([pr["number"] for pr in selected], [1, 3])

    @patch.object(module.generator, "api_pages")
    def test_generates_release_detail_record_from_pr_metadata(self, api_pages):
        api_pages.side_effect = [
            [
                {
                    "sha": "a" * 40,
                    "commit": {"message": "fix(search): handle no matches"},
                }
            ],
            [{"filename": "backend/app/search.py", "status": "modified"}],
        ]
        pr = {
            "number": 17,
            "title": "fix(search): handle no matches",
            "body": "## Summary\nReturn an empty result without an error.",
            "html_url": "https://github.com/acme/app/pull/17",
            "labels": [{"name": "release:bug-fix"}],
        }
        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            count = module.generate_records(
                repository="acme/app",
                token="token",
                api_url="https://api.github.com",
                pull_requests=[pr],
                output_dir=output_dir,
            )
            record = (output_dir / "pr-17.md").read_text(encoding="utf-8")
        self.assertEqual(count, 1)
        self.assertIn("### Bug Fixes", record)
        self.assertIn("Return an empty result without an error.", record)
        self.assertIn("backend/app/search.py", record)


if __name__ == "__main__":
    unittest.main()
