@../AGENTS.md

Use the repository's `AGENTS.md` and `AGENT_ENGINEERING_STANDARD.md` as the
canonical engineering requirements. Preserve all existing user changes.

For code or workflow changes:

1. Inspect the working tree, relevant implementation, tests, and current docs.
2. Present a concrete plan before editing; proceed without waiting for routine
   approval.
3. Keep Kinesis a standalone local desktop app. Do not bundle or launch a
   NeoSIS runtime, and do not add VPS deployment to desktop release workflows.
4. Preserve authentication, authorization, tenant isolation, encryption, and
   API compatibility.
5. Add focused behavioral tests for changed logic. Never test against active
   development, staging, or production services.
6. Update applicable documentation in the same change and validate changed
   workflows with Actionlint.
7. Review the final diff and report exact checks, failures, skips, and limits.

Do not commit, push, publish, deploy, or release unless the user explicitly
authorizes that operation. Read `.github/RELEASE_SECURITY.md` before changing
CI, release, signing, or branch-protection configuration.
