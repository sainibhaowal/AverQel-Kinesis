# End-to-End Tests (`backend/tests/e2e`)

## Overview

`tests/e2e/` contains end-to-end validation suites covering document ingestion, format acceptance, dataset indexing, grounded query citations, security/reliability, and failure recovery paths.

## Current Contents

- `test_dataset_indexing_pipeline_e2e.py` — CSV/TSV dataset indexing and query pipeline end-to-end verification.
- `test_document_format_acceptance_e2e.py` — Multi-format document acceptance matrix verification.
- `test_document_ingestion_pipeline_e2e.py` — End-to-end document ingestion, chunking, and embedding pipeline.
- `test_pipeline_failure_recovery_e2e.py` — Failure-path handling, error propagation, and recovery verification.
- `test_query_citation_grounding_e2e.py` — End-to-end grounded query execution and citation verification.
- `test_security_and_reliability_e2e.py` — Tenant isolation, security boundary, and reliability verification.

## Isolation Requirement

Run only against explicitly disposable test infrastructure as defined in [`../../docs/security/isolated-test-runs.md`](../../docs/security/isolated-test-runs.md).
