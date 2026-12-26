# Research Renderer Sidecar (`backend/research-renderer`)

## Overview

`backend/research-renderer/` is an isolated Node.js rendering sidecar used to fetch and render web pages during research workflows behind a Squid proxy policy.

## Directory Layout

| File | Responsibility |
| --- | --- |
| `package.json` | Node.js package metadata and dependencies. |
| `server.mjs` | HTTP rendering server entry point. |
| `squid.conf` | Squid egress proxy configuration for outbound isolation. |

## Security Notes

- Outbound requests must remain constrained by the configured egress policy and SSRF controls.
