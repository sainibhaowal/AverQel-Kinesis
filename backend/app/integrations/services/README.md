# Integrations Services (`app/integrations/services`)

## Overview

`app/integrations/services/` organizes external connectors, OAuth/secrets, MCP runtime/catalog/security, built-in zero-broker sources, and web connectors into **4 cohesive subpackages**. Only `__init__.py` and `README.md` remain at root.

## Directory Tree

```text
app/integrations/services/
├── __init__.py
├── README.md
├── connectors/               # Core connector lifecycle, OAuth, secrets, orchestration, Composio
│   ├── __init__.py
│   ├── README.md
│   ├── composio_service.py
│   ├── config_utils.py
│   ├── connector_oauth_service.py
│   ├── connector_orchestrator.py
│   ├── connector_secret_crypto.py
│   ├── connector_service.py
│   └── health_utils.py
├── mcp/                      # MCP catalog, endpoint security, HTTP/stdio transport, OAuth, runtime
│   ├── __init__.py
│   ├── README.md
│   ├── mcp_catalog_service.py
│   ├── mcp_endpoint_security.py
│   ├── mcp_http_client.py
│   ├── mcp_oauth_service.py
│   ├── mcp_provider_auth.py
│   ├── mcp_runtime.py
│   └── mcp_stdio_launch.py
├── builtin/                  # Built-in source connectors (Confluence, Git, Obsidian, Paperless, YouTube)
│   ├── __init__.py
│   ├── catalog.py
│   ├── confluence_connector.py
│   ├── git_repo_connector.py
│   ├── obsidian_connector.py
│   ├── paperless_connector.py
│   └── youtube_connector.py
└── web/                      # Web source connector
    ├── __init__.py
    └── web_connector.py
```
