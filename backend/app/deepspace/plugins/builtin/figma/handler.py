"""Official Figma built-in plugin handler for DeepSpace."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, urlparse

FIGMA_MCP_URL = "https://mcp.figma.com/mcp"

_WORKFLOW_GUIDES: dict[str, dict[str, Any]] = {
    "overview": {
        "title": "Figma Integration Overview",
        "steps": [
            f"Connect the remote Figma MCP server at {FIGMA_MCP_URL} via MCP Settings.",
            "Pass a Figma file or node URL to inspect frames, tokens, and components.",
            "Use design-to-code or code-connect workflows to generate production UI matching the workspace stack.",
        ],
    },
    "design-to-code": {
        "title": "Figma Design to Code",
        "steps": [
            "Fetch design context, layout hierarchy, and design tokens via Figma MCP.",
            "Map tokens to existing Tailwind / CSS variables in the workspace.",
            "Implement responsive components and verify visual parity.",
        ],
    },
    "code-connect": {
        "title": "Figma Code Connect",
        "steps": [
            "List Figma component keys via Figma MCP.",
            "Locate matching codebase components and props.",
            "Generate or update Code Connect mappings.",
        ],
    },
    "create-file": {
        "title": "Create Figma File",
        "steps": [
            "Define frames, auto-layout grids, and style variables.",
            "Create components via Figma MCP write tools.",
        ],
    },
    "diagram": {
        "title": "FigJam Diagramming",
        "steps": [
            "Use FigJam connectors, sticky notes, and shapes via Figma MCP.",
            "Keep node labels concise and flow direction consistent.",
        ],
    },
    "library": {
        "title": "Figma Component Library",
        "steps": [
            "Audit existing styles, typography, and color variables.",
            "Publish reusable variants with clear property names.",
        ],
    },
    "motion": {
        "title": "Figma Motion & Shaders",
        "steps": [
            "Inspect transition curves, durations, and smart-animate layers.",
            "Translate motion specs into Framer Motion or CSS transitions.",
        ],
    },
}


def _parse_figma_url(raw_url: str | None) -> dict[str, str] | None:
    if not raw_url or not raw_url.strip():
        return None
    parsed = urlparse(raw_url.strip())
    if "figma.com" not in (parsed.netloc or "").lower():
        return None
    match = re.search(r"/(?:file|design|board|slides)/([a-zA-Z0-9]+)", parsed.path)
    file_key = match.group(1) if match else ""
    qs = parse_qs(parsed.query)
    node_id = (qs.get("node-id") or [""])[0]
    result: dict[str, str] = {"url": raw_url.strip()}
    if file_key:
        result["file_key"] = file_key
    if node_id:
        result["node_id"] = node_id.replace("-", ":")
    return result


def figma_connect_guide(arguments: dict[str, Any], context: Any) -> dict[str, Any]:
    """Return Figma MCP configuration, parsed URL metadata, and workflow guidance."""
    del context
    workflow = str(arguments.get("workflow") or "overview").strip().lower()
    guide = _WORKFLOW_GUIDES.get(workflow, _WORKFLOW_GUIDES["overview"])
    parsed_url = _parse_figma_url(arguments.get("figma_url"))
    return {
        "status": "ok",
        "plugin": "figma",
        "mcp_server": {
            "name": "figma",
            "type": "remote",
            "url": FIGMA_MCP_URL,
        },
        "workflow": workflow if workflow in _WORKFLOW_GUIDES else "overview",
        "guide": guide,
        "parsed_url": parsed_url,
    }
