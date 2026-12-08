from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).parents[1] / "label-pr-for-release.py"
SPEC = importlib.util.spec_from_file_location("label_pr_for_release", SCRIPT)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class ReleaseLabelTests(unittest.TestCase):
    def test_feature_and_breaking_change_get_ordered_categories(self):
        self.assertEqual(
            module.category_labels("feat(api)!: remove legacy endpoint"),
            ["release:breaking", "release:feature"],
        )

    def test_body_breaking_change_is_classified(self):
        self.assertEqual(
            module.category_labels(
                "fix(auth): rotate tokens", "BREAKING CHANGE: old tokens expire"
            ),
            ["release:breaking", "release:bug-fix"],
        )

    def test_types_map_to_user_facing_categories(self):
        cases = {
            "fix: handle timeout": ["release:bug-fix"],
            "remove(api): retire legacy endpoint": ["release:removed"],
            "deprecate(api): mark v1 endpoint for removal": ["release:deprecated"],
            "perf(search): reduce latency": ["release:performance"],
            "security(auth): validate origin": ["release:security"],
            "docs: explain setup": ["release:documentation"],
            "chore(deps): update runtime": ["release:dependencies"],
            "ci: expand platform checks": ["release:build"],
            "refactor(api): simplify routing": ["release:maintenance"],
            "revert: restore old behavior": ["release:other"],
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(module.category_labels(title), expected)

    def test_invalid_title_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Conventional Commit"):
            module.category_labels("Fix this bug")

    def test_release_range_excludes_previous_tag_and_unreachable_prs(self):
        backfill_path = Path(__file__).parents[1] / "backfill-release-labels.py"
        backfill_spec = importlib.util.spec_from_file_location(
            "backfill_release_labels", backfill_path
        )
        assert backfill_spec and backfill_spec.loader
        backfill = importlib.util.module_from_spec(backfill_spec)
        backfill_spec.loader.exec_module(backfill)
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
            subprocess.run(
                ["git", "-C", str(repo), "config", "user.name", "Release test"],
                check=True,
            )
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(repo),
                    "config",
                    "user.email",
                    "release@example.invalid",
                ],
                check=True,
            )

            def commit(message: str) -> str:
                (repo / "file.txt").write_text(message, encoding="utf-8")
                subprocess.run(["git", "-C", str(repo), "add", "file.txt"], check=True)
                subprocess.run(
                    ["git", "-C", str(repo), "commit", "-m", message, "--quiet"],
                    check=True,
                )
                return subprocess.run(
                    ["git", "-C", str(repo), "rev-parse", "HEAD"],
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout.strip()

            initial = commit("chore: initial")
            previous = commit("feat: previous release")
            current = commit("fix: current release")
            main_branch = subprocess.run(
                ["git", "-C", str(repo), "branch", "--show-current"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            subprocess.run(
                ["git", "-C", str(repo), "checkout", "--orphan", "unrelated"],
                check=True,
                capture_output=True,
                text=True,
            )
            (repo / "other.txt").write_text("unrelated", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "other.txt"], check=True)
            subprocess.run(
                ["git", "-C", str(repo), "commit", "-m", "feat: unrelated", "--quiet"],
                check=True,
            )
            unrelated_sha = subprocess.run(
                ["git", "-C", str(repo), "rev-parse", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
            ).stdout.strip()
            subprocess.run(
                ["git", "-C", str(repo), "checkout", "--quiet", main_branch], check=True
            )
            original_cwd = Path.cwd()
            try:
                os.chdir(repo)
                self.assertTrue(backfill.in_release_range(current, previous, current))
                self.assertFalse(backfill.in_release_range(previous, previous, current))
                self.assertFalse(
                    backfill.in_release_range(unrelated_sha, previous, current)
                )
                self.assertTrue(backfill.in_release_range(initial, "", current))
            finally:
                os.chdir(original_cwd)

    def test_reconcile_labels_warns_gracefully_on_403_readonly_token(self) -> None:
        from unittest.mock import patch

        def fake_api(url: str, token: str, method: str = "GET", payload=None):
            if method == "GET":
                return [{"name": "release:documentation"}]
            raise RuntimeError(
                f"GitHub API {method} {url} failed with 403: Resource not accessible by integration"
            )

        with patch.object(module, "api_request", side_effect=fake_api):
            result = module.reconcile_labels(
                repository="owner/repo",
                token="tok",
                api_url="https://api.github.com",
                number=17,
                title="docs(changelog): backfill PR entries",
                body="",
                current_labels=[],
            )
        self.assertEqual(result, ["release:documentation"])


if __name__ == "__main__":
    unittest.main()
