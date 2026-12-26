# Sandbox Executor Sidecar (`backend/sandbox-executor`)

## Overview

`backend/sandbox-executor/` provides the isolated Python execution server used to run sandboxed code on behalf of the backend runtime.

## Directory Layout

| File | Responsibility |
| --- | --- |
| `server.py` | HTTP/RPC execution server entry point for sandboxed workloads. |

## Security Notes

- The executor must remain isolated from the main API process credentials, database sessions, and host filesystem boundaries outside explicitly permitted scratch directories.
