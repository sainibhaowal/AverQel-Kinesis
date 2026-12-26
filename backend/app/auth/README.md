# Auth Package (`backend/app/auth`)

## Overview

`app/auth/` owns authentication, role-based access control (RBAC), tenant isolation primitives, API keys, OAuth identity records, refresh token lifecycle, and access-token revocation.

## Directory Layout

```text
app/auth/
├── __init__.py
├── api.py                     # Authentication & session HTTP router (mounted at api_prefix)
├── dependencies.py            # AuthContext, get_auth_context, permission/role guards
├── rbac.py                    # Role-to-permission matrix and authorization checks
├── roles.py                   # Canonical role definitions and hierarchy helpers
├── security.py                # Password hashing, JWT signing/verification, crypto primitives
├── tenancy.py                 # Tenant context validation and isolation helpers
├── models/
│   ├── __init__.py
│   ├── api_key.py             # API key ORM entity
│   ├── auth_session.py        # Authenticated session entity
│   ├── oauth_identity.py      # External OAuth identity link entity
│   ├── refresh_token.py       # Rotating refresh token entity
│   ├── revoked_access_token.py# Access token revocation denylist entity
│   ├── role.py                # Role definition entity
│   ├── tenant.py              # Tenant entity
│   ├── user.py                # User account entity (profile, 2FA, onboarding)
│   └── user_role.py           # User-to-role association entity
├── repositories/
│   ├── __init__.py
│   ├── api_keys.py            # API key persistence queries
│   ├── refresh_tokens.py      # Refresh token rotation/revocation queries
│   ├── revoked_access_tokens.py # Token denylist queries
│   ├── roles.py               # Role persistence queries
│   ├── tenants.py             # Tenant persistence queries
│   └── users.py               # User lookup and lifecycle queries
├── schemas/
│   ├── __init__.py
│   ├── admin.py               # Administrative user/role schemas
│   ├── auth.py                # Login, registration, token, 2FA, profile schemas
│   └── capabilities.py        # Authenticated capability contract schemas
└── services/
    ├── __init__.py
    ├── admin_user_service.py  # Privileged user and role management workflows
    └── auth_service.py        # Registration, login, refresh, logout, 2FA, session orchestration
```

## Security Invariants

- All domain endpoints requiring authentication must resolve `AuthContext` via `app.auth.dependencies` and enforce `tenant_id` scoping on every read and write query.
- Password hashes, JWT signing secrets, refresh tokens, and API key raw values must never be logged or serialized in API responses after issuance.
- Token revocation and session invalidation logic must remain fail-closed.

## Structural Note

Unlike `documents/`, `query/`, and `system/`, this package keeps `api.py` and core security helpers (`dependencies.py`, `rbac.py`, `roles.py`, `security.py`, `tenancy.py`) directly under `app/auth/` rather than in an `api/` subpackage. This layout is intentional and referenced directly across all domain routers and `app/main.py`.
