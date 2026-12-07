from __future__ import annotations

import importlib.util
import base64
from pathlib import Path
from unittest.mock import patch
import unittest


SCRIPT = Path(__file__).parents[1] / "generate-pr-changelog.py"
SPEC = importlib.util.spec_from_file_location("generate_pr_changelog", SCRIPT)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class GeneratePullRequestChangelogTests(unittest.TestCase):
    def test_entry_uses_summary_commits_category_and_changed_areas(self):
        entry = module.render_entry(
            number=42,
            title="feat(query): add saved filters",
            body="## Summary\nLet users save and reuse query filters.\n\n## Scope\n- [x] Frontend",
            url="https://github.com/acme/app/pull/42",
            commits=[
                {
                    "sha": "a" * 40,
                    "commit": {
                        "message": "feat(query): add saved filters\n\nMore detail"
                    },
                },
                {
                    "sha": "b" * 40,
                    "commit": {
                        "message": "docs(changelog): update automatic entry for PR #42"
                    },
                },
                {
                    "sha": "c" * 40,
                    "commit": {"message": "fix(query): handle an empty filter"},
                },
            ],
            files=[
                {"filename": "frontend/app/query/page.tsx"},
                {"filename": "backend/app/query/routes.py"},
            ],
            source_sha="c" * 40,
        )
        self.assertIn(f"<!-- auto-generated-pr-changelog:42:{'c' * 40} -->", entry)
        self.assertIn("### New Features", entry)
        self.assertIn("Let users save and reuse query filters.", entry)
        self.assertIn("- fix(query): handle an empty filter", entry)
        self.assertIn("Affected areas:** Backend runtime, Web interface", entry)
        self.assertIn("Files changed (2)", entry)
        self.assertIn("`frontend/app/query/page.tsx` (changed)", entry)

    def test_template_instructions_fall_back_to_commit_subjects(self):
        summary = module.extract_summary(
            "## Summary\n<!-- Optional generated-notes summary. -->\n\n"
            "## Scope\n- [x] Backend"
        )
        self.assertEqual(summary, "")
        entry = module.render_entry(
            number=9,
            title="remove(api): retire old route",
            body="## Summary\n<!-- Optional generated-notes summary. -->",
            url="https://github.com/acme/app/pull/9",
            commits=[{"commit": {"message": "remove(api): retire old route"}}],
            files=[{"filename": "backend/app/api/routes.py"}],
            source_sha="d" * 40,
        )
        self.assertIn("### Removed", entry)
        self.assertIn("**Included commits**", entry)
        self.assertNotIn("Optional generated-notes summary", entry)

    def test_highlight_label_takes_precedence_for_nonbreaking_change(self):
        entry = module.render_entry(
            number=10,
            title="feat(query): add citations",
            body="",
            url="https://github.com/acme/app/pull/10",
            commits=[],
            files=[],
            source_sha="e" * 40,
            labels=["release:feature", "release:highlight"],
        )
        self.assertIn("### Highlights", entry)

    @patch.object(module, "api_pages")
    @patch.object(module, "api_request")
    def test_updates_only_the_pr_branch_and_skips_bot_commit_subjects(
        self, api_request, api_pages
    ):
        source_sha = "f" * 40
        api_request.side_effect = [
            {
                "title": "fix(query): handle empty filters",
                "body": "",
                "html_url": "https://github.com/acme/app/pull/42",
                "head": {
                    "ref": "feature/query-fix",
                    "repo": {"full_name": "acme/app"},
                },
                "labels": [],
            },
            None,
            {"content": {}, "commit": {}},
        ]
        api_pages.side_effect = [
            [
                {
                    "sha": source_sha,
                    "commit": {"message": "fix(query): handle empty filters"},
                },
                {
                    "sha": "e" * 40,
                    "commit": {
                        "message": "docs(changelog): update automatic entry for PR #42"
                    },
                },
            ],
            [{"filename": "backend/app/query/retrieval.py", "status": "modified"}],
        ]

        changed, recorded_sha = module.update_entry(
            "acme/app", "token", "https://api.github.com", 42
        )

        self.assertTrue(changed)
        self.assertEqual(recorded_sha, source_sha)
        put_call = api_request.call_args_list[-1]
        self.assertEqual(put_call.args[1], "token")
        self.assertEqual(put_call.args[2], "PUT")
        payload = put_call.args[3]
        self.assertEqual(payload["branch"], "feature/query-fix")
        rendered = base64.b64decode(payload["content"]).decode("utf-8")
        self.assertIn(source_sha, rendered)
        self.assertNotIn("update automatic entry", rendered)

    @patch.object(module, "api_pages")
    @patch.object(module, "api_request")
    def test_refuses_to_write_to_a_fork_branch(self, api_request, api_pages):
        api_request.return_value = {
            "head": {"ref": "feature/fork", "repo": {"full_name": "contributor/app"}}
        }
        with self.assertRaisesRegex(ValueError, "require a pull request branch"):
            module.update_entry("acme/app", "token", "https://api.github.com", 42)
        api_pages.assert_not_called()


if __name__ == "__main__":
    unittest.main()
