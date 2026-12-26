# Local SearXNG Configuration (`backend/searxng`)

## Overview

`backend/searxng/` contains configuration for the optional locally managed SearXNG metasearch engine controlled by `app/providers/services/searxng_runtime.py`.

## Directory Layout

| File | Responsibility |
| --- | --- |
| `settings.yml` | SearXNG engine, interface, and security settings for local runtime startup. |

## Operational Notes

- Local SearXNG binds to loopback interfaces for local-first desktop execution.
- Startup failures in `app/main.py` are logged and surfaced via provider diagnostics without blocking core API availability.
