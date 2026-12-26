from __future__ import annotations

import base64
import hashlib
import re
from typing import Any

import httpx

from app.integrations.services.connectors.connector_service import ConnectorService
from app.integrations.services.connectors.health_utils import (
    ConnectorHealthStatus,
    build_health_report,
    classify_health_status,
)
from app.integrations.services.web.web_connector import (
    WebCrawlSecurityError,
    _validate_public_crawl_url,
    extract_structured_markdown,
)


class ConfluenceConnector(ConnectorService):
    """Zero-broker Atlassian Confluence Cloud/Server space connector."""

    def _auth_headers(self) -> dict[str, str]:
        cfg = self.connector.config or {}
        token = str(cfg.get("api_token") or cfg.get("token") or "").strip()
        email = str(cfg.get("email") or "").strip()
        headers = {"Accept": "application/json", "User-Agent": "AverQel-Kinesis/1.0"}
        if email and token:
            encoded = base64.b64encode(f"{email}:{token}".encode()).decode("ascii")
            headers["Authorization"] = f"Basic {encoded}"
        elif token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _api_root(self) -> tuple[str, str]:
        cfg = self.connector.config or {}
        base_url = _validate_public_crawl_url(str(cfg.get("base_url") or "").strip()).rstrip("/")
        space_key = str(cfg.get("space_key") or "").strip()
        if not space_key:
            raise ValueError("Confluence space_key is required.")
        return base_url, space_key

    def sync(self) -> dict[str, Any]:
        cfg = self.connector.config or {}
        max_pages = max(1, min(200, int(cfg.get("max_pages") or 50)))
        try:
            base_url, space_key = self._api_root()
            api_prefix = (
                f"{base_url}/wiki/rest/api"
                if "atlassian.net" in base_url
                else f"{base_url}/rest/api"
            )
            with httpx.Client(
                timeout=20.0,
                follow_redirects=False,
                trust_env=False,
                headers=self._auth_headers(),
            ) as client:
                resp = client.get(
                    f"{api_prefix}/content",
                    params={
                        "spaceKey": space_key,
                        "type": "page",
                        "status": "current",
                        "limit": max_pages,
                        "expand": "body.storage,version,space",
                    },
                )
                resp.raise_for_status()
                results = resp.json().get("results", [])

            if not results:
                return {
                    "status": "error",
                    "message": f"No pages found in Confluence space '{space_key}'.",
                }

            lines = [
                f"# Confluence Space: {space_key}",
                "",
                f"**Base URL:** {base_url}",
                f"**Pages Ingested:** {len(results)}",
                "",
                "---",
            ]
            for item in results:
                title = str(item.get("title") or "Untitled").strip()
                storage_html = str((item.get("body") or {}).get("storage", {}).get("value") or "")
                _, _, md, _ = extract_structured_markdown(storage_html, base_url)
                if not md.strip():
                    continue
                lines.extend(["", f"## Page: {title}", "", md, "", "---"])

            markdown = "\n".join(lines).strip() + "\n"
            content_hash = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
            if cfg.get("last_content_hash") == content_hash:
                return {
                    "status": "skipped",
                    "hash": content_hash,
                    "message": "Confluence space up-to-date",
                }

            safe_space = re.sub(r"[^A-Za-z0-9._-]+", "_", space_key).strip("_")
            return {
                "status": "success",
                "title": f"Confluence: {space_key}",
                "payload": markdown,
                "hash": content_hash,
                "filename": f"confluence_{safe_space[:40]}.md",
                "summary": f"Ingested {len(results)} page(s) from Confluence space '{space_key}'.",
                "pages_ingested": len(results),
                "message": f"Successfully synced {len(results)} Confluence page(s).",
            }
        except Exception as exc:  # noqa: BLE001
            return {"status": "error", "message": f"Confluence sync failed: {exc}"}

    def validate_config(self) -> bool:
        try:
            self._api_root()
            return True
        except Exception:  # noqa: BLE001
            return False

    def validate_health(self) -> dict[str, Any]:
        try:
            base_url, space_key = self._api_root()
            api_prefix = (
                f"{base_url}/wiki/rest/api"
                if "atlassian.net" in base_url
                else f"{base_url}/rest/api"
            )
            with httpx.Client(
                timeout=10.0,
                follow_redirects=False,
                trust_env=False,
                headers=self._auth_headers(),
            ) as client:
                resp = client.get(f"{api_prefix}/space/{space_key}")
            if resp.status_code < 400:
                return build_health_report(
                    status="healthy",
                    healthy=True,
                    http_status=resp.status_code,
                    metadata={"provider": "confluence"},
                )
            status: ConnectorHealthStatus = "offline" if resp.status_code >= 500 else "degraded"
            return build_health_report(
                status=status,
                healthy=False,
                http_status=resp.status_code,
                error_code=f"http_{resp.status_code}",
                message=f"Confluence API returned {resp.status_code}.",
                metadata={"provider": "confluence"},
            )
        except WebCrawlSecurityError as exc:
            return build_health_report(
                status="degraded",
                healthy=False,
                error_code="invalid_url",
                message=str(exc),
                metadata={"provider": "confluence"},
            )
        except Exception as exc:  # noqa: BLE001
            status, error_code = classify_health_status(exception=exc, message=str(exc))
            return build_health_report(
                status=status,
                healthy=False,
                error_code=error_code,
                message=str(exc),
                metadata={"provider": "confluence"},
            )
