from __future__ import annotations

import unittest
from collections.abc import Callable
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
        lifecycle: list[str] = []

        def pause_desktop() -> Callable[[], None]:
            lifecycle.append("paused")
            return lambda: lifecycle.append("resumed")

        added = MODULE.reconcile_tags(
            existing_commit=lambda _tag: None,
            is_reachable=lambda _commit: True,
            create_tag=lambda tag, commit: created.append((tag, commit)),
            pause_desktop_workflow=pause_desktop,
        )

        self.assertEqual(added, list(MODULE.CANONICAL_TAG_TARGETS))
        self.assertEqual(created, list(MODULE.CANONICAL_TAG_TARGETS.items()))
        self.assertEqual(lifecycle, ["paused", "resumed"])

    def test_keeps_matching_existing_tags_unchanged(self) -> None:
        created: list[str] = []
        added = MODULE.reconcile_tags(
            existing_commit=MODULE.CANONICAL_TAG_TARGETS.__getitem__,
            is_reachable=lambda _commit: True,
            create_tag=lambda tag, _commit: created.append(tag),
            pause_desktop_workflow=lambda: self.fail("must not pause workflow"),
        )

        self.assertEqual(added, [])
        self.assertEqual(created, [])

    def test_refuses_a_tag_pointing_to_a_different_commit(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "existing ref points to"):
            MODULE.reconcile_tags(
                existing_commit=lambda _tag: "0" * 40,
                is_reachable=lambda _commit: True,
                create_tag=lambda _tag, _commit: self.fail("must not replace a tag"),
                pause_desktop_workflow=lambda: self.fail("must not pause workflow"),
            )

    def test_refuses_a_target_not_reachable_from_main(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "not reachable from main"):
            MODULE.reconcile_tags(
                existing_commit=lambda _tag: None,
                is_reachable=lambda _commit: False,
                create_tag=lambda _tag, _commit: self.fail("must not create a tag"),
                pause_desktop_workflow=lambda: self.fail("must not pause workflow"),
            )

    def test_resumes_desktop_workflow_when_tag_creation_fails(self) -> None:
        resumed: list[bool] = []
        with self.assertRaisesRegex(RuntimeError, "tag API failed"):
            MODULE.reconcile_tags(
                existing_commit=lambda _tag: None,
                is_reachable=lambda _commit: True,
                create_tag=lambda *_args: (_ for _ in ()).throw(
                    RuntimeError("tag API failed")
                ),
                pause_desktop_workflow=lambda: lambda: resumed.append(True),
            )
        self.assertEqual(resumed, [True])

    @patch.dict(
        "os.environ",
        {"GITHUB_REPOSITORY": "sainibhaowal/AverQel-Kinesis"},
        clear=False,
    )
    @patch.object(MODULE, "_github_api")
    def test_pauses_and_restores_only_an_active_desktop_workflow(self, api):
        api.side_effect = [
            CompletedProcess(
                args=[], returncode=0, stdout='{"state":"active"}', stderr=""
            ),
            CompletedProcess(args=[], returncode=0, stdout="", stderr=""),
            CompletedProcess(args=[], returncode=0, stdout="", stderr=""),
        ]

        restore = MODULE._pause_desktop_workflow()
        restore()

        self.assertEqual(
            [call.args for call in api.call_args_list],
            [
                (
                    "repos/sainibhaowal/AverQel-Kinesis/actions/workflows/desktop-packaging.yml",
                ),
                (
                    "--method",
                    "PUT",
                    "repos/sainibhaowal/AverQel-Kinesis/actions/workflows/desktop-packaging.yml/disable",
                ),
                (
                    "--method",
                    "PUT",
                    "repos/sainibhaowal/AverQel-Kinesis/actions/workflows/desktop-packaging.yml/enable",
                ),
            ],
        )

    @patch.dict(
        "os.environ",
        {"GITHUB_REPOSITORY": "sainibhaowal/AverQel-Kinesis"},
        clear=False,
    )
    @patch.object(MODULE, "_github_api")
    def test_does_not_change_an_already_disabled_desktop_workflow(self, api):
        api.return_value = CompletedProcess(
            args=[], returncode=0, stdout='{"state":"disabled_manually"}', stderr=""
        )

        with self.assertRaisesRegex(RuntimeError, "not active"):
            MODULE._pause_desktop_workflow()

        api.assert_called_once()

    @patch.object(MODULE.subprocess, "run")
    def test_creates_and_pushes_annotated_tag_using_restore_token_auth(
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
