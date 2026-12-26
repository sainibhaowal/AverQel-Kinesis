# Integrations Package (`backend/app/integrations`)

## Overview

`app/integrations/` manages external data connectors (OAuth, built-in sources, web connectors, Composio) and the Model Context Protocol (MCP) server registry, catalog governance, endpoint security, OAuth transactions, HTTP/stdio transports, and background synchronization workers.

## Directory Layout

```text
app/integrations/
├── __init__.py
├── api/
│   ├── __init__.py
│   ├── integrations.py              # Connector CRUD, sync, and OAuth HTTP router
│   └── mcp.py                       # MCP server registration, catalog, and control HTTP router
├── catalog/
│   ├── __init__.py
│   ├── mcp_expanded_providers.py    # Extended MCP provider catalog definitions
│   └── mcp_official_providers.py    # Official MCP provider catalog definitions
├── models/
│   ├── __init__.py
│   ├── connector.py                 # External connector ORM entity
│   ├── connector_secret.py          # Encrypted connector credential entity
│   ├── integration.py               # Integration binding entity
│   ├── mcp_connection_policy.py     # MCP connection governance policy entity
│   └── mcp_server.py                # MCP server configuration and catalog entity
├── repositories/
│   ├── __init__.py
│   ├── integrations.py              # Connector and integration persistence queries
│   └── mcp_events.py                # MCP event log queries
├── schemas/
│   ├── __init__.py
│   ├── connectors.py                # Connector API contracts
│   └── mcp.py                       # MCP API contracts
├── services/
│   ├── __init__.py
│   ├── composio_service.py          # Composio integration adapter
│   ├── config_utils.py              # Connector configuration validation/normalization
│   ├── connector_oauth_service.py   # Declarative connector OAuth lifecycle
│   ├── connector_orchestrator.py    # Multi-connector sync orchestration
│   ├── connector_secret_crypto.py   # At-rest encryption/decryption for connector secrets
│   ├── connector_service.py         # Core connector lifecycle service
│   ├── health_utils.py              # Connector health evaluation helpers
│   ├── mcp_catalog_service.py       # MCP registry catalog governance
│   ├── mcp_endpoint_security.py     # SSRF/allowlist validation for MCP endpoints
│   ├── mcp_http_client.py           # Managed HTTP transport for remote MCP servers
│   ├── mcp_oauth_service.py         # MCP OAuth transaction handling
│   ├── mcp_provider_auth.py         # Provider-specific MCP auth helpers
│   ├── mcp_runtime.py               # Runtime MCP session and tool invocation manager
│   ├── mcp_stdio_launch.py          # Safe subprocess launcher for stdio MCP servers
│   ├── builtin/
│   │   ├── __init__.py
│   │   ├── catalog.py               # Built-in connector catalog registry
│   │   ├── confluence_connector.py
│   │   ├── git_repo_connector.py
│   │   ├── obsidian_connector.py
│   │   ├── paperless_connector.py
│   │   └── youtube_connector.py
│   └── web/
│       ├── __init__.py
│       └── web_connector.py         # Web source connector implementation
└── workers/
    ├── __init__.py
    ├── tasks_connectors.py          # Connector sync worker tasks
    ├── tasks_mcp.py                 # MCP background tasks
    └── tasks_mcp_catalog.py         # MCP catalog refresh tasks
```

## Security Invariants

- All remote MCP and webhook endpoints must pass `mcp_endpoint_security.py` validation (SSRF protection).
- Connector and MCP credentials must be stored encrypted via `connector_secret_crypto.py` and never exposed in API responses or logs.
- Tenant isolation must be enforced on every connector, secret, and MCP policy query.
