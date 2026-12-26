# Backend scripts

Scripts are grouped by operational purpose. Run them from the repository root
or `backend/` as their usage text specifies. Moving a script does not make it
safe to run against a shared service; inspect its options and target first.

## Benchmarks

| Script | Purpose |
| --- | --- |
| `benchmarks/deepspace_latency.py` | Measure DeepSpace API latency against an explicitly selected target. |
| `benchmarks/library_concurrency.py` | Exercise bounded Library API concurrency. |
| `benchmarks/ocr_vision_quality.py` | Measure OCR and vision processing. |
| `benchmarks/query_throughput.py` | Measure Query throughput. |
| `benchmarks/ingestion_throughput.py` | Measure ingestion throughput. |
| `benchmarks/ingestion_benchmark_dataset.py` | Build the ingestion fixture used by `ingestion_throughput.py`. |
| `benchmarks/staging_durable_load.py` | Run durable-load and reconnect checks against an isolated staging stack. |

Network benchmarks must use disposable local services or an explicitly
approved isolated target. Do not use active development, staging, or
production services. The repository's database isolation requirements are in
[`../docs/security/isolated-test-runs.md`](../docs/security/isolated-test-runs.md).

## Database and catalog operations

- `database/add_user_avatar_column.py` — add the user avatar column.
- `database/backfill_document_chunk_metadata.py` — fill missing chunk headers.
- `database/bootstrap_initial_workspace.py` — create initial workspace data.
- `database/inspect_connectors.py`, `inspect_providers.py`,
  `inspect_provider_assignments.py`, and `inspect_provider_configurations.py`
  — inspect persisted configuration.
- `database/purge_retired_mcp_connectors.py` — delete retired connector rows
  and dependent records. Review its confirmation and user-selection options
  before use.
- `database/seed_builtin_integrations.py` and
  `database/seed_reviewed_mcp_catalog.py` — seed catalog data.

These commands may read or mutate persistent data. They are never part of a
routine test run.

## Runtime and local environment

- `runtime/start_api_server.sh`, `start_inference_server.sh`,
  `start_task_scheduler.sh`, and `start_task_worker.sh` start backend services.
- `runtime/configure_local_https.sh` configures local HTTPS certificates.
- `runtime/generate_runtime_manifest.py` writes a runtime payload manifest.

## Security and environment maintenance

- `security/backup_production_config.sh` creates a protected configuration
  backup; review the target and output before running.
- `security/restrict_env_file_permissions.sh` changes environment-file mode.
- `security/validate_production_environment.sh` validates a production env
  file without starting services.

## Diagnostics, DeepSpace, and test support

- `diagnostics/smoke_test_connector_providers.py` makes connector/provider
  requests to its configured target.
- `deepspace/generate_typert_artifacts.py` generates or checks Typert artifacts.
- `deepspace/replay_sanitized_trace.py` replays a sanitized local fixture.
- `test-support/generate_document_fixtures.py`,
  `initialize_test_object_storage.py`, and `staging_mock_provider.py` support
  tests and isolated staging checks.
- `debug/` contains one-off investigation and refactor helpers. These are not
  supported operational entry points.
