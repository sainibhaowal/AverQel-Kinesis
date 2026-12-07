from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.models.integration import Integration

BUILTIN_INTEGRATIONS: tuple[dict[str, Any], ...] = (
    {
        "slug": "web-crawler",
        "name": "Web Crawler",
        "description": "SSRF-safe BFS website crawler with structured Markdown extraction and optional JS SPA rendering.",
        "ui_metadata": {
            "category": "web",
            "icon_key": "web-crawler",
            "zero_broker": True,
        },
    },
    {
        "slug": "git-repo",
        "name": "Git Repositories",
        "description": "Zero-broker GitHub, GitLab, and Gitea repository loader with branch, path, and extension filters.",
        "ui_metadata": {
            "category": "code",
            "icon_key": "git-repo",
            "zero_broker": True,
        },
    },
    {
        "slug": "youtube-transcript",
        "name": "YouTube Transcripts",
        "description": "Direct YouTube caption & transcript ingestion with optional timestamps and language selection.",
        "ui_metadata": {
            "category": "media",
            "icon_key": "youtube-transcript",
            "zero_broker": True,
        },
    },
    {
        "slug": "obsidian-vault",
        "name": "Obsidian Vault",
        "description": "Local Obsidian vault sync preserving YAML frontmatter tags, headings, and [[wikilinks]].",
        "ui_metadata": {
            "category": "knowledge",
            "icon_key": "obsidian-vault",
            "zero_broker": True,
        },
    },
    {
        "slug": "confluence",
        "name": "Confluence",
        "description": "Atlassian Confluence Cloud & Server space sync with XHTML-to-Markdown conversion.",
        "ui_metadata": {
            "category": "knowledge",
            "icon_key": "confluence",
            "zero_broker": True,
        },
    },
    {
        "slug": "paperless-ngx",
        "name": "Paperless-ngx",
        "description": "Paperless-ngx document archive sync importing OCR text and document metadata.",
        "ui_metadata": {
            "category": "documents",
            "icon_key": "paperless-ngx",
            "zero_broker": True,
        },
    },
)


def ensure_builtin_integrations(session: Session) -> None:
    """Idempotently seed built-in zero-broker integrations into the global registry."""
    slugs = [item["slug"] for item in BUILTIN_INTEGRATIONS]
    existing = (
        session.execute(select(Integration).where(Integration.slug.in_(slugs))).scalars().all()
    )
    by_slug = {row.slug: row for row in existing}
    changed = False
    for spec in BUILTIN_INTEGRATIONS:
        row = by_slug.get(spec["slug"])
        if row is None:
            session.add(
                Integration(
                    name=spec["name"],
                    slug=spec["slug"],
                    description=spec["description"],
                    is_active=True,
                    ui_metadata=dict(spec["ui_metadata"]),
                )
            )
            changed = True
        elif not row.is_active or row.ui_metadata != spec["ui_metadata"]:
            row.is_active = True
            row.description = spec["description"]
            row.ui_metadata = dict(spec["ui_metadata"])
            changed = True
    if changed:
        session.flush()
