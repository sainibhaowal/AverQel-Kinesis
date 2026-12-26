from __future__ import annotations

import base64
import json
import socket
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from defusedxml.common import DefusedXmlException

from app.integrations.services.builtin import (
    BUILTIN_INTEGRATIONS,
    ConfluenceConnector,
    GitRepoConnector,
    ObsidianConnector,
    PaperlessConnector,
    YouTubeConnector,
)
from app.integrations.services.connectors.connector_orchestrator import ConnectorOrchestrator

pytestmark = pytest.mark.unit_no_db


def _mock_public_dns(monkeypatch: pytest.MonkeyPatch, ip: str = "93.184.216.34") -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, type=None: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, int(port or 443)))
        ],
    )


def _conn(cls: type, config: dict[str, object]):
    return cls(connector=SimpleNamespace(config=dict(config)), session=MagicMock())


def test_orchestrator_registers_all_builtin_zero_broker_connectors() -> None:
    expected = {item["slug"] for item in BUILTIN_INTEGRATIONS}
    assert expected == {
        "web-crawler",
        "git-repo",
        "youtube-transcript",
        "obsidian-vault",
        "confluence",
        "paperless-ngx",
    }
    assert expected.issubset(ConnectorOrchestrator._REGISTRY.keys())


def test_obsidian_connector_syncs_notes_frontmatter_and_wikilinks(tmp_path: Path) -> None:
    vault = tmp_path / "MyVault"
    (vault / ".obsidian").mkdir(parents=True)
    (vault / "note1.md").write_text(
        "---\ntags:\n  - architecture\n  - rag\n---\n# Design\nSee [[Other Note|Alias]].\n",
        encoding="utf-8",
    )
    (vault / ".obsidian" / "ignored.md").write_text("should be skipped", encoding="utf-8")

    conn = _conn(ObsidianConnector, {"vault_path": str(vault)})
    assert conn.validate_config() is True
    assert conn.validate_health()["healthy"] is True

    res = conn.sync()
    assert res["status"] == "success"
    assert res["notes_ingested"] == 1
    assert "**Tags:** architecture, rag" in res["payload"]
    assert "See Alias." in res["payload"]
    assert "should be skipped" not in res["payload"]

    conn.connector.config["last_content_hash"] = res["hash"]
    assert conn.sync()["status"] == "skipped"


def test_git_repo_connector_syncs_github_tree_and_filters_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_public_dns(monkeypatch)

    def fake_get(self, url: str, **_kwargs: object) -> httpx.Response:
        req = httpx.Request("GET", url)
        if url.endswith("/repos/acme/docs"):
            return httpx.Response(200, request=req, json={"default_branch": "main"})
        if "/git/trees/main" in url:
            return httpx.Response(
                200,
                request=req,
                json={
                    "tree": [
                        {"type": "blob", "path": "README.md", "size": 20},
                        {"type": "blob", "path": "node_modules/pkg/index.js", "size": 20},
                        {"type": "blob", "path": "src/app.py", "size": 30},
                    ]
                },
            )
        if "/contents/README.md" in url:
            return httpx.Response(
                200,
                request=req,
                json={"content": base64.b64encode(b"# Acme Docs\n").decode("ascii")},
            )
        if "/contents/src/app.py" in url:
            return httpx.Response(
                200,
                request=req,
                json={"content": base64.b64encode(b"print('hello')\n").decode("ascii")},
            )
        return httpx.Response(404, request=req)

    monkeypatch.setattr(httpx.Client, "get", fake_get)
    conn = _conn(
        GitRepoConnector,
        {"provider": "github", "repo_url": "acme/docs", "access_token": "ghp_test"},
    )
    res = conn.sync()
    assert res["status"] == "success"
    assert res["files_ingested"] == 2
    assert "## File: README.md" in res["payload"]
    assert "## File: src/app.py" in res["payload"]
    assert "node_modules" not in res["payload"]


def test_youtube_connector_parses_json3_transcript(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_public_dns(monkeypatch)
    player = {
        "videoDetails": {"title": "Kinesis Demo", "author": "AverQel"},
        "captions": {
            "playerCaptionsTracklistRenderer": {
                "captionTracks": [
                    {
                        "languageCode": "en",
                        "baseUrl": "https://www.youtube.com/api/timedtext?v=dQw4w9WgXcQ",
                    }
                ]
            }
        },
    }
    html_page = f"<script>var ytInitialPlayerResponse = {json.dumps(player)};</script>"

    def fake_get(self, url: str, **_kwargs: object) -> httpx.Response:
        req = httpx.Request("GET", url)
        if "timedtext" in url:
            return httpx.Response(
                200,
                request=req,
                json={
                    "events": [
                        {"tStartMs": 5000, "segs": [{"utf8": "Hello world."}]},
                        {"tStartMs": 65000, "segs": [{"utf8": "Second minute."}]},
                    ]
                },
            )
        return httpx.Response(200, request=req, text=html_page)

    monkeypatch.setattr(httpx.Client, "get", fake_get)
    conn = _conn(
        YouTubeConnector,
        {"url": "https://youtu.be/dQw4w9WgXcQ", "languages": ["en"]},
    )
    assert conn.validate_config() is True
    res = conn.sync()
    assert res["status"] == "success"
    assert "[00:05] Hello world." in res["payload"]
    assert "[01:05] Second minute." in res["payload"]


def test_youtube_connector_rejects_xml_entities_in_legacy_transcript(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_public_dns(monkeypatch)
    player = {
        "captions": {
            "playerCaptionsTracklistRenderer": {
                "captionTracks": [
                    {
                        "languageCode": "en",
                        "baseUrl": "https://www.youtube.com/api/timedtext?v=dQw4w9WgXcQ",
                    }
                ]
            }
        }
    }
    html_page = f"<script>var ytInitialPlayerResponse = {json.dumps(player)};</script>"
    unsafe_transcript = (
        '<!DOCTYPE text [<!ENTITY x "expanded">]><transcript><text>&x;</text></transcript>'
    )

    def fake_get(self, url: str, **_kwargs: object) -> httpx.Response:
        req = httpx.Request("GET", url)
        if "timedtext" in url:
            return httpx.Response(200, request=req, text=unsafe_transcript)
        return httpx.Response(200, request=req, text=html_page)

    monkeypatch.setattr(httpx.Client, "get", fake_get)
    connector = _conn(YouTubeConnector, {})

    with pytest.raises(DefusedXmlException):
        connector._fetch_transcript("dQw4w9WgXcQ", languages=("en",), include_timestamps=True)


def test_confluence_and_paperless_connectors_sync_structured_markdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_public_dns(monkeypatch)

    def fake_get(self, url: str, **_kwargs: object) -> httpx.Response:
        req = httpx.Request("GET", url)
        if "atlassian.net" in url:
            return httpx.Response(
                200,
                request=req,
                json={
                    "results": [
                        {
                            "title": "Architecture",
                            "body": {
                                "storage": {"value": "<h1>Overview</h1><p>Confluence text.</p>"}
                            },
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            request=req,
            json={
                "results": [
                    {
                        "id": 1,
                        "title": "Invoice 2026",
                        "created": "2026-12-01",
                        "content": "Total $100.",
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.Client, "get", fake_get)

    conf = _conn(
        ConfluenceConnector,
        {
            "base_url": "https://org.atlassian.net",
            "space_key": "ENG",
            "email": "a@b.com",
            "api_token": "tok",
        },
    )
    conf_res = conf.sync()
    assert conf_res["status"] == "success"
    assert "## Page: Architecture" in conf_res["payload"]
    assert "# Overview" in conf_res["payload"]

    paper = _conn(
        PaperlessConnector,
        {"base_url": "https://paperless.example.com", "api_token": "tok"},
    )
    paper_res = paper.sync()
    assert paper_res["status"] == "success"
    assert "## Document: Invoice 2026" in paper_res["payload"]
    assert "Total $100." in paper_res["payload"]
