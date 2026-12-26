# DeepSpace Memory (`app/deepspace/memory`)

## Overview

`app/deepspace/memory/` owns scoped agent memory persistence, preferences, and retrieval integration backed by the `agent_memory` and `agent_memory_preferences` ORM models.

## Module Layout

| File | Responsibility |
| --- | --- |
| `__init__.py` | Package marker. |
| `memory_service.py` | Memory CRUD, tenant/user scoping, and retrieval service. |
