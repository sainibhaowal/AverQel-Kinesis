from __future__ import annotations

import unittest
from subprocess import CompletedProcess
from unittest.mock import patch

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "restore-canonical-release-tags.py"
SPEC = spec_from_file_location("restore_canonical_release_tags", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
MODULE = module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class RestoreCanonicalReleaseTagsTests(unittest.TestCase):
    def test_only_the_three_reviewed_tags_and_commits_are_allowed(self) -> None:
        self.assertEqual(
            MODULE.CANONICAL_TAG_TARGETS,
            {
                "v1.0.0": "6a1ba86ac0551515675933cf58aa271d7fbdc9d4",
                "v1.0.1": "e91d570c6a47a6b2198210b8d60fbc1032459aa2",
                "v1.0.2": "c91bed882527342e5ed7743df25869882147005e",
            },
        )

    def test_creates_only_missing_tags_after_reachability_checks(self) -> None:
        created: list[tuple[str, str]] = []
        added = MODULE.reconcile_tags(
            existing_commit=lambda _tag: None,
            is_reachable=lambda _commit: True,
            create_tag=lambda tag, commit: created.append((tag, commit)),
        )

        self.assertEqual(added, list(MODULE.CANONICAL_TAG_TARGETS))
        self.assertEqual(created, list(MODULE.CANONICAL_TAG_TARGETS.items()))

    def test_keeps_matching_existing_tags_unchanged(self) -> None:
        created: list[str] = []
        added = MODULE.reconcile_tags(
            existing_commit=MODULE.CANONICAL_TAG_TARGETS.__getitem__,
            is_reachable=lambda _commit: True,
            create_tag=lambda tag, _commit: created.append(tag),
        )

        self.assertEqual(added, [])
        self.assertEqual(created, [])

    def test_refuses_a_tag_pointing_to_a_different_commit(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "existing ref points to"):
            MODULE.reconcile_tags(
                existing_commit=lambda _tag: "0" * 40,
                is_reachable=lambda _commit: True,
                create_tag=lambda _tag, _commit: self.fail("must not replace a tag"),
            )

    def test_refuses_a_target_not_reachable_from_main(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "not reachable from main"):
            MODULE.reconcile_tags(
                existing_commit=lambda _tag: None,
                is_reachable=lambda _commit: False,
                create_tag=lambda _tag, _commit: self.fail("must not create a tag"),
            )

    @patch.object(MODULE.subprocess, "run")
    def test_creates_and_pushes_annotated_tag_using_github_token_auth(
        self, run
    ) -> None:
        run.return_value = CompletedProcess(args=[], returncode=0, stdout="", stderr="")

        MODULE._create_github_tag("v1.0.1", MODULE.CANONICAL_TAG_TARGETS["v1.0.1"])

        calls = [call.args[0] for call in run.call_args_list]
        self.assertEqual(calls[0], ["gh", "auth", "setup-git"])
        self.assertEqual(calls[1][0:2], ["git", "-c"])
        self.assertIn("tag", calls[1])
        self.assertIn("--annotate", calls[1])
        self.assertEqual(
            calls[2],
            [
                "git",
                "push",
                "origin",
                "refs/tags/v1.0.1:refs/tags/v1.0.1",
            ],
        )

    @patch.object(MODULE, "_git")
    @patch.object(MODULE.subprocess, "run")
    def test_includes_git_push_error_when_tag_ref_push_fails(self, run, git):
        run.return_value = CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        git.side_effect = [
            CompletedProcess(args=[], returncode=0, stdout="", stderr=""),
            CompletedProcess(
                args=[], returncode=1, stdout="", stderr="permission denied"
            ),
        ]

        with self.assertRaisesRegex(RuntimeError, "permission denied"):
            MODULE._create_github_tag("v1.0.1", MODULE.CANONICAL_TAG_TARGETS["v1.0.1"])


if __name__ == "__main__":
    unittest.main()
