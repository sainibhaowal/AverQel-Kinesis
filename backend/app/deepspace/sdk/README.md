# DeepSpace SDK (`app/deepspace/sdk`)

## Overview

`app/deepspace/sdk/` provides the programmatic protocol, client, and server boundary used to invoke DeepSpace sessions from Python callers and child SDK subagents.

## Module Layout

| File | Responsibility |
| --- | --- |
| `__init__.py` | Package marker. |
| `protocol.py` | Wire message schemas and protocol definitions. |
| `client.py` | SDK client implementation. |
| `server.py` | SDK server handler implementation. |
