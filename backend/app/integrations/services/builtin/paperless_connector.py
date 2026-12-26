from __future__ import annotations

import hashlib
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
)


class PaperlessConnector(ConnectorService):
    """Zero-broker Paperless-ngx document archive connector."""

    def _headers(self) -> dict[str, str]:
        token = str(
            (self.connector.config or {}).get("api_token")
            or (self.connector.config or {}).get("token")
            or ""
        ).strip()
        headers = {"Accept": "application/json", "User-Agent": "AverQel-Kinesis/1.0"}
        if token:
            headers["Authorization"] = f"Token {token}"
        return headers

    def _base_url(self) -> str:
        raw = str((self.connector.config or {}).get("base_url") or "").strip()
        return _validate_public_crawl_url(raw).rstrip("/")

    def sync(self) -> dict[str, Any]:
        cfg = self.connector.config or {}
        max_docs = max(1, min(200, int(cfg.get("max_documents") or 50)))
        query = str(cfg.get("query") or "").strip()
        try:
            base_url = self._base_url()
            params: dict[str, Any] = {"page_size": max_docs}
            if query:
                params["query"] = query

            with httpx.Client(
                timeout=20.0,
                follow_redirects=False,
                trust_env=False,
                headers=self._headers(),
            ) as client:
                docs_resp = client.get(f"{base_url}/api/documents/", params=params)
                docs_resp.raise_for_status()
                results = docs_resp.json().get("results", [])

            if not results:
                return {"status": "error", "message": "No documents returned from Paperless-ngx."}

            lines = [
                "# Paperless-ngx Archive",
                "",
                f"**Instance:** {base_url}",
                f"**Documents Ingested:** {len(results)}",
                "",
                "---",
            ]
            for doc in results:
                title = str(doc.get("title") or f"Document {doc.get('id')}").strip()
                created = str(doc.get("created") or "").strip()
                content = str(doc.get("content") or "").strip()
                if not content:
                    continue
                lines.extend(["", f"## Document: {title}"])
                if created:
                    lines.append(f"**Created:** {created}")
                lines.extend(["", content, "", "---"])

            markdown = "\n".join(lines).strip() + "\n"
            content_hash = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
            if cfg.get("last_content_hash") == content_hash:
                return {
                    "status": "skipped",
                    "hash": content_hash,
                    "message": "Paperless archive up-to-date",
                }

            return {
                "status": "success",
                "title": "Paperless-ngx Archive",
                "payload": markdown,
                "hash": content_hash,
                "filename": "paperless_ngx_archive.md",
                "summary": f"Ingested {len(results)} document(s) from Paperless-ngx.",
                "documents_ingested": len(results),
                "message": f"Successfully synced {len(results)} Paperless-ngx document(s).",
            }
        except Exception as exc:  # noqa: BLE001
            return {"status": "error", "message": f"Paperless-ngx sync failed: {exc}"}

    def validate_config(self) -> bool:
        try:
            self._base_url()
            return True
        except Exception:  # noqa: BLE001
            return False

    def validate_health(self) -> dict[str, Any]:
        try:
            base_url = self._base_url()
            with httpx.Client(
                timeout=10.0,
                follow_redirects=False,
                trust_env=False,
                headers=self._headers(),
            ) as client:
                resp = client.get(f"{base_url}/api/documents/", params={"page_size": 1})
            if resp.status_code < 400:
                return build_health_report(
                    status="healthy",
                    healthy=True,
                    http_status=resp.status_code,
                    metadata={"provider": "paperless-ngx"},
                )
            status: ConnectorHealthStatus = "offline" if resp.status_code >= 500 else "degraded"
            return build_health_report(
                status=status,
                healthy=False,
                http_status=resp.status_code,
                error_code=f"http_{resp.status_code}",
                message=f"Paperless-ngx returned {resp.status_code}.",
                metadata={"provider": "paperless-ngx"},
            )
        except WebCrawlSecurityError as exc:
            return build_health_report(
                status="degraded",
                healthy=False,
                error_code="invalid_url",
                message=str(exc),
                metadata={"provider": "paperless-ngx"},
            )
        except Exception as exc:  # noqa: BLE001
            status, error_code = classify_health_status(exception=exc, message=str(exc))
            return build_health_report(
                status=status,
                healthy=False,
                error_code=error_code,
                message=str(exc),
                metadata={"provider": "paperless-ngx"},
            )
