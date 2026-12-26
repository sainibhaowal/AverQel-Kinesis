# Backend Operations (`backend/ops`)

## Overview

`backend/ops/` stores operational infrastructure configuration files supporting backend deployment and reverse-proxy routing.

## Directory Layout

```text
backend/ops/
└── caddy/
    └── Caddyfile     # Caddy reverse proxy configuration
```

## Operational Notes

- Review TLS, proxy headers, and allowed origin rules before modifying `Caddyfile`.
- Do not place credentials, private keys, or environment-specific secrets in this directory.
