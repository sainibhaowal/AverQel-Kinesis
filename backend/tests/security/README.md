# Security Tests (`backend/tests/security`)

## Overview

`tests/security/` contains 17 security-focused test modules validating tenant isolation, authentication, RBAC, rate limiting, audit redaction, upload security, MCP cross-user/tenant boundaries, OAuth secret handling, metrics boundary safety, error contract enforcement, and release pipeline blocking rules.

## Key Coverage Areas

- **Tenant & User Isolation:** `test_tenant_isolation_auth.py`, `test_retrieval_tenant_isolation.py`, `test_connector_tenant_isolation.py`, `test_deletion_tenant_isolation.py`, `test_upload_security_tenancy.py`, `test_mcp_tenant_isolation.py`, `test_mcp_cross_user_access.py`.
- **Auth, Secrets & Redaction:** `test_auth_rate_limiting.py`, `test_rate_limiting.py`, `test_audit_log_redaction.py`, `test_mcp_oauth_secrets.py`, `test_mcp_tool_policy.py`.
- **Observability & Release Gates:** `test_metrics_capabilities_auth.py`, `test_metrics_deployment_boundary.py`, `test_metrics_no_sensitive_labels.py`, `test_error_contract_enforcement.py`, `test_release_pipeline_blocking_rules.py`.
