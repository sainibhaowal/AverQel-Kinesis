# MCP Services (`app/integrations/services/mcp`)

## Modules

- `mcp_runtime.py` — Runtime MCP session and tool invocation manager.
- `mcp_catalog_service.py` — MCP registry catalog governance.
- `mcp_endpoint_security.py` — SSRF/allowlist validation for remote MCP endpoints.
- `mcp_http_client.py` — Managed HTTP transport for remote MCP servers.
- `mcp_stdio_launch.py` — Safe subprocess launcher for stdio MCP servers.
- `mcp_oauth_service.py` — MCP OAuth transaction handling.
- `mcp_provider_auth.py` — Provider-specific MCP auth helpers.
