<!-- auto-generated-pr-changelog:4:453a55fa046775cab1ef574a9beb07922bdcc251 -->
### Other Changes
#### Codex/ci/deepspace runtime validation 2026 11 13 ([#4](https://github.com/sainibhaowal/AverQel-Kinesis/pull/4))

**Included commits**
- chore(release): split desktop installer artifacts
- feat(deepspace): add workflow runtime and production CI gates
- fix(ci): handle workflow lint and dependency graph availability
- fix(ci): satisfy actionlint shellcheck
- fix(ci): keep dependency audit findings visible
- fix(ci): keep desktop artifacts manual only

**Affected areas:** Backend runtime, Build and release automation, Desktop application, Repository files, Web interface

<details>
<summary>Files changed (54)</summary>

- `.github/RELEASE_SECURITY.md` (modified)
- `.github/configure-main-protection.sh` (modified)
- `.github/copilot-instructions.md` (modified)
- `.github/scripts/run-backend-gate.sh` (modified)
- `.github/workflows/ci.yml` (added)
- `.github/workflows/desktop-artifacts.yml` (modified)
- `AGENT_ENGINEERING_STANDARD.md` (modified)
- `CONTRIBUTING.md` (modified)
- `applications/desktop/README.md` (modified)
- `backend/app/deepspace/api/workspace.py` (modified)
- `backend/app/deepspace/services/chat_service.py` (modified)
- `backend/app/deepspace/services/session_query.py` (modified)
- `backend/app/deepspace/services/settings_forms.py` (added)
- `backend/app/deepspace/services/skill_bundle.py` (modified)
- `backend/app/deepspace/services/telemetry_events.py` (modified)
- `backend/app/deepspace/services/tools/workflow.py` (modified)
- `backend/app/deepspace/services/workflow_children.py` (added)
- `backend/app/deepspace/services/workflow_engine.py` (modified)
- `backend/app/deepspace/services/workflow_jobs.py` (modified)
- `backend/app/deepspace/services/workflow_schema.py` (added)
- `backend/app/deepspace/utils/plugin_detail.py` (modified)
- `backend/app/deepspace/workers/workflow_tasks.py` (modified)
- `backend/docs/deepspace/09-the-tool-catalogue.md` (modified)
- `backend/docs/deepspace/11-deepspace-native-tool-surface.md` (modified)
- `backend/docs/deepspace/15-workspaces-and-files.md` (modified)
- `backend/docs/deepspace/19-the-composer-and-start-screen.md` (modified)
- `backend/docs/deepspace/22-configuration-reference.md` (modified)
- `backend/docs/deepspace/38-workflow-orchestration.md` (modified)
- `backend/docs/deepspace/42-manual-e2e-test-playbook.md` (modified)
- `backend/docs/deepspace/43-manual-e2e-test-playbook.md` (modified)
- `backend/docs/platform/03-testing.md` (modified)
- `backend/requirements-dev.txt` (modified)
- `backend/requirements.txt` (modified)
- `backend/tests/security/test_release_pipeline_blocking_rules.py` (modified)
- `backend/tests/unit/test_deepspace_telemetry_events.py` (modified)
- `backend/tests/unit/test_deepspace_utils_plugin_detail.py` (modified)
- `backend/tests/unit/test_deepspace_workflow_documents_api.py` (added)
- `backend/tests/unit/test_deepspace_workflow_jobs.py` (added)
- `backend/tests/unit/test_deepspace_workflow_orchestration.py` (modified)
- `backend/tests/unit/test_deepspace_workflow_schema.py` (added)
- `backend/tests/unit/test_deepspace_workflow_script_hooks.py` (added)
- `backend/tests/unit/test_deepspace_workflow_tool_contract.py` (added)
- `frontend/app/dashboard/deepspace/_components/DeepSpaceChatClient.tsx` (modified)
- `frontend/app/dashboard/deepspace/_components/DeepSpaceComposer.tsx` (modified)
- `frontend/app/dashboard/deepspace/_components/DeepSpaceSidePanel.tsx` (modified)
- `frontend/app/dashboard/deepspace/_components/DeepSpaceWorkflowEditor.tsx` (added)
- `frontend/app/dashboard/deepspace/_lib/workflow-editor-api.ts` (added)
- `frontend/app/documentation/deepspace/page.tsx` (modified)
- `frontend/e2e/deepspace-queue-recovery.spec.ts` (modified)
- `frontend/e2e/documents-hub-workflows.spec.ts` (modified)
- `frontend/e2e/fixtures.ts` (modified)
- `frontend/tests/deepspace-chat-history-sync.test.tsx` (modified)
- `frontend/tests/deepspace-composer-queue.test.tsx` (modified)
- `frontend/tests/deepspace-workflows.test.tsx` (added)

</details>
