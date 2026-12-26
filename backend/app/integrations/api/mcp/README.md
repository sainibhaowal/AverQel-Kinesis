# MCP API (`app/integrations/api/mcp`)

Decomposes the former 2,233-line `mcp.py` into 5 focused modules under the shared `APIRouter(prefix="/mcp")`:
`__init__.py` (façade), `shared.py`, `servers.py`, `oauth.py`, `composio.py`, `catalog_and_events.py`.
