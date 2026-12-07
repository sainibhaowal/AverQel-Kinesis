from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


SCRIPT = Path(__file__).parents[1] / "validate-pr-changelog.py"
SPEC = importlib.util.spec_from_file_location("validate_pr_changelog", SCRIPT)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


class ValidatePullRequestChangelogTests(unittest.TestCase):
    def test_accepts_generated_categorized_entry(self):
        module.validate_entry(
            f"<!-- auto-generated-pr-changelog:42:{'a' * 40} -->\n"
            "### New Features\n\n#### feat(query): add saved filters\n",
            42,
            "a" * 40,
        )

    def test_rejects_missing_or_misclassified_entry(self):
        with self.assertRaisesRegex(ValueError, "not current"):
            module.validate_entry("### New Features\n#### Add search\n", 42, "a" * 40)
        with self.assertRaisesRegex(ValueError, "no release category"):
            module.validate_entry(
                f"<!-- auto-generated-pr-changelog:42:{'a' * 40} -->\n", 42, "a" * 40
            )
        with self.assertRaisesRegex(ValueError, "not current"):
            module.validate_entry(
                f"<!-- auto-generated-pr-changelog:42:{'a' * 40} -->\n"
                "### New Features\n#### Add search\n",
                42,
                "b" * 40,
            )
        with self.assertRaisesRegex(ValueError, "full lowercase commit SHA"):
            module.validate_entry(
                f"<!-- auto-generated-pr-changelog:42:{'a' * 40} -->\n"
                "### New Features\n#### Add search\n",
                42,
                "invalid",
            )


if __name__ == "__main__":
    unittest.main()
