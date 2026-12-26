from __future__ import annotations

import base64
import hashlib
import re
from typing import Any
from urllib.parse import quote, urlparse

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

_DEFAULT_EXTENSIONS = frozenset(
    {
        ".md",
        ".mdx",
        ".txt",
        ".rst",
        ".py",
        ".ts",
        ".tsx",
        ".js",
        ".jsx",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".go",
        ".rs",
        ".java",
        ".kt",
        ".c",
        ".cpp",
        ".h",
        ".cs",
        ".rb",
        ".php",
        ".sql",
        ".sh",
    }
)
_DEFAULT_EXCLUDES = (
    "node_modules/",
    ".git/",
    "dist/",
    "build/",
    "__pycache__/",
    ".venv/",
    "venv/",
    "target/",
)
_LANG_BY_EXT = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "jsx",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".sql": "sql",
    ".sh": "bash",
    ".md": "markdown",
    ".mdx": "markdown",
}


class GitRepoConnector(ConnectorService):
    """Zero-broker GitHub, GitLab, and Gitea repository ingestion connector."""

    def _parse_repo(self) -> tuple[str, str, str, str]:
        cfg = self.connector.config or {}
        provider = str(cfg.get("provider") or "github").strip().lower()
        raw_repo = str(cfg.get("repo_url") or cfg.get("repository") or "").strip()
        base_url = str(cfg.get("base_url") or "").strip().rstrip("/")
        if not raw_repo:
            raise ValueError("Repository URL or owner/repo is required.")

        if raw_repo.startswith(("http://", "https://")):
            validated = _validate_public_crawl_url(raw_repo)
            parsed = urlparse(validated)
            if not base_url:
                base_url = f"{parsed.scheme}://{parsed.netloc}"
            parts = [p for p in parsed.path.strip("/").removesuffix(".git").split("/") if p]
            if len(parts) < 2:
                raise ValueError("Repository URL must include owner and repository name.")
            owner_repo = "/".join(parts[:2]) if provider != "gitlab" else "/".join(parts)
            if "gitlab" in parsed.netloc.lower() and not cfg.get("provider"):
                provider = "gitlab"
        else:
            owner_repo = raw_repo.strip("/").removesuffix(".git")
            if "/" not in owner_repo:
                raise ValueError("Repository must be in 'owner/repo' format.")

        if not base_url:
            if provider == "github":
                base_url = "https://api.github.com"
            elif provider == "gitlab":
                base_url = "https://gitlab.com"
            else:
                raise ValueError("Self-hosted base_url is required for Gitea.")
        else:
            _validate_public_crawl_url(base_url)
            if provider == "github" and urlparse(base_url).netloc == "github.com":
                base_url = "https://api.github.com"

        branch = str(cfg.get("branch") or "").strip()
        return provider, base_url, owner_repo, branch

    def _headers(self, provider: str) -> dict[str, str]:
        token = str(
            (self.connector.config or {}).get("access_token")
            or (self.connector.config or {}).get("token")
            or ""
        ).strip()
        headers = {"User-Agent": "AverQel-Kinesis/1.0", "Accept": "application/json"}
        if token:
            if provider == "gitlab":
                headers["PRIVATE-TOKEN"] = token
            elif provider == "gitea":
                headers["Authorization"] = f"token {token}"
            else:
                headers["Authorization"] = f"Bearer {token}"
        return headers

    def _filter_path(self, path: str) -> bool:
        cfg = self.connector.config or {}
        excludes = tuple(cfg.get("exclude_paths") or _DEFAULT_EXCLUDES)
        if any(ex in path or path.startswith(ex.rstrip("/") + "/") for ex in excludes):
            return False
        raw_exts = cfg.get("include_extensions")
        allowed_exts = (
            {str(e).lower() if str(e).startswith(".") else f".{str(e).lower()}" for e in raw_exts}
            if isinstance(raw_exts, list | tuple | set) and raw_exts
            else _DEFAULT_EXTENSIONS
        )
        lower = path.lower()
        return any(lower.endswith(ext) for ext in allowed_exts) or lower.endswith("readme")

    def _fetch_github_or_gitea(
        self,
        client: httpx.Client,
        provider: str,
        base_url: str,
        owner_repo: str,
        branch: str,
        max_files: int,
        max_bytes: int,
    ) -> tuple[str, list[tuple[str, str]]]:
        api_base = (
            base_url
            if base_url.endswith("/api/v1") or "api.github.com" in base_url
            else (f"{base_url}/api/v3" if provider == "github" else f"{base_url}/api/v1")
        )
        repo_meta = client.get(f"{api_base}/repos/{owner_repo}")
        repo_meta.raise_for_status()
        target_branch = branch or str(repo_meta.json().get("default_branch") or "main")

        tree_resp = client.get(
            f"{api_base}/repos/{owner_repo}/git/trees/{quote(target_branch, safe='')}?recursive=1"
        )
        tree_resp.raise_for_status()
        tree = tree_resp.json().get("tree", [])
        blobs = [
            item
            for item in tree
            if item.get("type") == "blob"
            and int(item.get("size") or 0) <= max_bytes
            and self._filter_path(str(item.get("path") or ""))
        ][:max_files]

        files: list[tuple[str, str]] = []
        for item in blobs:
            path = str(item["path"])
            if provider == "github":
                blob_resp = client.get(
                    f"{api_base}/repos/{owner_repo}/contents/{quote(path, safe='/')}?ref={quote(target_branch, safe='')}"
                )
                blob_resp.raise_for_status()
                data = blob_resp.json()
                encoded = str(data.get("content") or "")
                text = base64.b64decode(encoded).decode("utf-8", errors="replace")
            else:
                raw_resp = client.get(
                    f"{api_base}/repos/{owner_repo}/raw/{quote(path, safe='/')}?ref={quote(target_branch, safe='')}"
                )
                raw_resp.raise_for_status()
                text = raw_resp.text
            if text.strip():
                files.append((path, text[:max_bytes]))
        return target_branch, files

    def _fetch_gitlab(
        self,
        client: httpx.Client,
        base_url: str,
        owner_repo: str,
        branch: str,
        max_files: int,
        max_bytes: int,
    ) -> tuple[str, list[tuple[str, str]]]:
        proj_id = quote(owner_repo, safe="")
        meta_resp = client.get(f"{base_url}/api/v4/projects/{proj_id}")
        meta_resp.raise_for_status()
        target_branch = branch or str(meta_resp.json().get("default_branch") or "main")

        tree_resp = client.get(
            f"{base_url}/api/v4/projects/{proj_id}/repository/tree",
            params={"recursive": "true", "ref": target_branch, "per_page": 100},
        )
        tree_resp.raise_for_status()
        blobs = [
            item
            for item in tree_resp.json()
            if item.get("type") == "blob" and self._filter_path(str(item.get("path") or ""))
        ][:max_files]

        files: list[tuple[str, str]] = []
        for item in blobs:
            path = str(item["path"])
            raw_resp = client.get(
                f"{base_url}/api/v4/projects/{proj_id}/repository/files/{quote(path, safe='')}/raw",
                params={"ref": target_branch},
            )
            raw_resp.raise_for_status()
            if len(raw_resp.content) <= max_bytes and raw_resp.text.strip():
                files.append((path, raw_resp.text))
        return target_branch, files

    def sync(self) -> dict[str, Any]:
        cfg = self.connector.config or {}
        max_files = max(1, min(250, int(cfg.get("max_files") or 80)))
        max_bytes = max(4096, min(512 * 1024, int(cfg.get("max_file_bytes") or 128 * 1024)))
        try:
            provider, base_url, owner_repo, branch = self._parse_repo()
            with httpx.Client(
                timeout=20.0,
                follow_redirects=False,
                trust_env=False,
                headers=self._headers(provider),
            ) as client:
                if provider == "gitlab":
                    resolved_branch, files = self._fetch_gitlab(
                        client, base_url, owner_repo, branch, max_files, max_bytes
                    )
                else:
                    resolved_branch, files = self._fetch_github_or_gitea(
                        client, provider, base_url, owner_repo, branch, max_files, max_bytes
                    )

            if not files:
                return {"status": "error", "message": f"No matching files found in {owner_repo}."}

            lines = [
                f"# Git Repository: {owner_repo}",
                "",
                f"**Provider:** {provider}",
                f"**Branch:** {resolved_branch}",
                f"**Files Ingested:** {len(files)}",
                "",
                "---",
            ]
            for path, content in files:
                ext = f".{path.rsplit('.', 1)[-1].lower()}" if "." in path else ""
                lang = _LANG_BY_EXT.get(ext, "")
                lines.extend(["", f"## File: {path}", f"```{lang}", content.rstrip(), "```", ""])

            markdown = "\n".join(lines).strip() + "\n"
            content_hash = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
            if cfg.get("last_content_hash") == content_hash:
                return {
                    "status": "skipped",
                    "hash": content_hash,
                    "message": "Repository is up-to-date",
                }

            safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", owner_repo).strip("_")
            return {
                "status": "success",
                "title": f"{owner_repo} ({resolved_branch})",
                "payload": markdown,
                "hash": content_hash,
                "filename": f"repo_{safe_name[:48]}.md",
                "summary": f"Ingested {len(files)} file(s) from {owner_repo}@{resolved_branch}.",
                "files_ingested": len(files),
                "message": f"Successfully synced {len(files)} file(s) from {owner_repo}.",
            }
        except Exception as exc:  # noqa: BLE001
            return {"status": "error", "message": f"Repository sync failed: {exc}"}

    def validate_config(self) -> bool:
        try:
            self._parse_repo()
            return True
        except Exception:  # noqa: BLE001
            return False

    def validate_health(self) -> dict[str, Any]:
        try:
            provider, base_url, owner_repo, _ = self._parse_repo()
            with httpx.Client(
                timeout=10.0,
                follow_redirects=False,
                trust_env=False,
                headers=self._headers(provider),
            ) as client:
                if provider == "gitlab":
                    resp = client.get(f"{base_url}/api/v4/projects/{quote(owner_repo, safe='')}")
                else:
                    api_base = (
                        base_url
                        if base_url.endswith("/api/v1") or "api.github.com" in base_url
                        else (
                            f"{base_url}/api/v3" if provider == "github" else f"{base_url}/api/v1"
                        )
                    )
                    resp = client.get(f"{api_base}/repos/{owner_repo}")
            if resp.status_code < 400:
                return build_health_report(
                    status="healthy",
                    healthy=True,
                    http_status=resp.status_code,
                    metadata={"provider": "git-repo", "git_provider": provider},
                )
            status: ConnectorHealthStatus = "offline" if resp.status_code >= 500 else "degraded"
            return build_health_report(
                status=status,
                healthy=False,
                http_status=resp.status_code,
                error_code=f"http_{resp.status_code}",
                message=f"Git API returned {resp.status_code}.",
                metadata={"provider": "git-repo"},
            )
        except WebCrawlSecurityError as exc:
            return build_health_report(
                status="degraded",
                healthy=False,
                error_code="invalid_url",
                message=str(exc),
                metadata={"provider": "git-repo"},
            )
        except Exception as exc:  # noqa: BLE001
            status, error_code = classify_health_status(exception=exc, message=str(exc))
            return build_health_report(
                status=status,
                healthy=False,
                error_code=error_code,
                message=str(exc),
                metadata={"provider": "git-repo"},
            )
