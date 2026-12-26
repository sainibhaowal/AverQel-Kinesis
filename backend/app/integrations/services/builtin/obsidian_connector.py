from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import yaml

from app.integrations.services.connectors.connector_service import ConnectorService
from app.integrations.services.connectors.health_utils import build_health_report

_WIKILINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")
_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


def _normalize_wikilinks(text: str) -> str:
    return _WIKILINK_RE.sub(lambda m: m.group(2) or m.group(1), text)


class ObsidianConnector(ConnectorService):
    """Zero-broker local Obsidian Vault Markdown connector."""

    def _resolve_vault(self) -> Path:
        raw_path = str((self.connector.config or {}).get("vault_path") or "").strip()
        if not raw_path:
            raise ValueError("Obsidian vault_path is required.")
        vault_root = Path(raw_path).expanduser().resolve()
        if not vault_root.is_dir():
            raise ValueError(f"Obsidian vault directory does not exist: {vault_root}")
        return vault_root

    def sync(self) -> dict[str, Any]:
        cfg = self.connector.config or {}
        max_notes = max(1, min(1000, int(cfg.get("max_notes") or 200)))
        exclude_folders = set(cfg.get("exclude_folders") or [".obsidian", ".trash", ".git"])
        include_fm = bool(cfg.get("include_frontmatter", True))

        try:
            vault_root = self._resolve_vault()
            notes: list[tuple[str, list[str], str]] = []
            for path in sorted(vault_root.rglob("*.md")):
                resolved = path.resolve()
                if not resolved.is_relative_to(vault_root):
                    continue
                rel = resolved.relative_to(vault_root)
                if any(part in exclude_folders for part in rel.parts[:-1]):
                    continue
                raw_text = resolved.read_text(encoding="utf-8", errors="replace")
                tags: list[str] = []
                body = raw_text
                fm_match = _FRONTMATTER_RE.match(raw_text)
                if fm_match:
                    body = raw_text[fm_match.end() :]
                    try:
                        meta = yaml.safe_load(fm_match.group(1)) or {}
                        if isinstance(meta, dict) and isinstance(meta.get("tags"), list):
                            tags = [str(t).strip() for t in meta["tags"] if str(t).strip()]
                    except Exception:  # noqa: BLE001
                        pass

                clean_body = _normalize_wikilinks(body).strip()
                if not clean_body:
                    continue
                notes.append((rel.as_posix(), tags, clean_body))
                if len(notes) >= max_notes:
                    break

            if not notes:
                return {"status": "error", "message": "No Markdown notes found in Obsidian vault."}

            lines = [
                f"# Obsidian Vault: {vault_root.name}",
                "",
                f"**Vault Path:** {vault_root}",
                f"**Notes Ingested:** {len(notes)}",
                "",
                "---",
            ]
            for rel_path, tags, body in notes:
                lines.extend(["", f"## Note: {rel_path}"])
                if include_fm and tags:
                    lines.append(f"**Tags:** {', '.join(tags)}")
                lines.extend(["", body, "", "---"])

            markdown = "\n".join(lines).strip() + "\n"
            content_hash = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
            if cfg.get("last_content_hash") == content_hash:
                return {
                    "status": "skipped",
                    "hash": content_hash,
                    "message": "Obsidian vault up-to-date",
                }

            safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", vault_root.name).strip("_") or "vault"
            return {
                "status": "success",
                "title": f"Obsidian: {vault_root.name}",
                "payload": markdown,
                "hash": content_hash,
                "filename": f"obsidian_{safe_name[:40]}.md",
                "summary": f"Ingested {len(notes)} note(s) from Obsidian vault '{vault_root.name}'.",
                "notes_ingested": len(notes),
                "message": f"Successfully synced {len(notes)} Obsidian note(s).",
            }
        except Exception as exc:  # noqa: BLE001
            return {"status": "error", "message": f"Obsidian sync failed: {exc}"}

    def validate_config(self) -> bool:
        try:
            self._resolve_vault()
            return True
        except Exception:  # noqa: BLE001
            return False

    def validate_health(self) -> dict[str, Any]:
        try:
            vault = self._resolve_vault()
            return build_health_report(
                status="healthy",
                healthy=True,
                message=f"Obsidian vault accessible at {vault}.",
                metadata={"provider": "obsidian-vault"},
            )
        except Exception as exc:  # noqa: BLE001
            return build_health_report(
                status="degraded",
                healthy=False,
                error_code="invalid_vault_path",
                message=str(exc),
                metadata={"provider": "obsidian-vault"},
            )
