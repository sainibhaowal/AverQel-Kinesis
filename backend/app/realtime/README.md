# Realtime Package (`backend/app/realtime`)

## Overview

`app/realtime/` provides WebSocket transport endpoints and an internal publish/subscribe event bus used to push live updates to connected clients.

## Module Layout

| File | Responsibility |
| --- | --- |
| `__init__.py` | Package marker. |
| `api.py` | FastAPI WebSocket router (`router`) mounted in `app/main.py`. Handles authenticated WebSocket upgrade, subscription scoping, and heartbeat/disconnect lifecycle. |
| `event_bus.py` | In-process/broker-backed event dispatch primitives decoupling producers from WebSocket connection handlers. |

## Security Invariants

- WebSocket connections must authenticate callers and enforce tenant/resource authorization before subscribing to event channels.
- Events must never broadcast cross-tenant payloads.
