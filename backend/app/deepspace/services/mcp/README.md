# DeepSpace MCP Services (`services/mcp`)

## Overview

`app/deepspace/services/mcp/` implements DeepSpace's runtime bridge, event handling, connection intent tracking, result storage, and tool broker for Model Context Protocol (MCP) servers.

## Module Layout

| File | Responsibility |
| --- | --- |
| `__init__.py` | Package marker. |
| `mcp_bridge.py` | Adapter connecting DeepSpace turns to managed MCP servers in `app/integrations/`. |
| `mcp_connection_intent.py` | Connection intent validation and lifecycle tracking. |
| `mcp_events.py` | Structured MCP event emission and streaming helpers. |
| `mcp_result_store.py` | Bounded persistence/spill handling for large MCP tool outputs. |
| `mcp_tool_broker.py` | Broker enforcing authorization, scoping, and tool invocation routing. |

## Security Invariants

- All remote MCP endpoint validation and credential decryption remain owned by `app/integrations/services/`.
- Tool invocations must respect active tenant and user scope boundaries.
