from __future__ import annotations

import socket
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.integrations.services.web.web_connector import (
    WebConnector,
    WebCrawlSecurityError,
    _validate_public_crawl_url,
    extract_structured_markdown,
)

pytestmark = pytest.mark.unit_no_db


def _connector(config: dict[str, object]) -> WebConnector:
    fake_model = SimpleNamespace(config=dict(config))
    return WebConnector(connector=fake_model, session=MagicMock())  # type: ignore[arg-type]


def _mock_public_dns(monkeypatch: pytest.MonkeyPatch, ip: str = "93.184.216.34") -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port, type=None: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, int(port or 443)))
        ],
    )


def test_ssrf_blocks_private_loopback_metadata_and_bad_schemes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(WebCrawlSecurityError):
        _validate_public_crawl_url("file:///etc/passwd")
    with pytest.raises(WebCrawlSecurityError):
        _validate_public_crawl_url("https://user:pass@example.com/docs")

    for bad_ip in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "192.168.1.10"):
        _mock_public_dns(monkeypatch, bad_ip)
        with pytest.raises(WebCrawlSecurityError):
            _validate_public_crawl_url("https://internal.example.com/secret")

    conn = _connector({"url": "https://internal.example.com/secret"})
    assert conn.validate_config() is False
    health = conn.validate_health()
    assert health["healthy"] is False
    assert health["error_code"] == "invalid_url"


def test_extract_structured_markdown_preserves_headings_lists_code_and_tables() -> None:
    html = """
    <html>
      <head>
        <title>API Guide</title>
        <meta name="description" content="Reference docs" />
      </head>
      <body>
        <nav><a href="/nav-only">Nav</a></nav>
        <main>
          <h1>API Guide</h1>
          <p>Intro paragraph.</p>
          <h2>Endpoints</h2>
          <ul>
            <li>GET /items</li>
            <li>POST /items</li>
          </ul>
          <pre><code>curl https://example.com/api</code></pre>
          <table>
            <tr><th>Code</th><th>Meaning</th></tr>
            <tr><td>200</td><td>OK</td></tr>
          </table>
          <a href="/docs/auth#section">Auth</a>
          <a href="/logo.png">Logo</a>
          <a href="mailto:hi@example.com">Mail</a>
        </main>
        <footer>Copyright</footer>
      </body>
    </html>
    """
    title, desc, md, links = extract_structured_markdown(html, "https://example.com/docs")
    assert title == "API Guide"
    assert desc == "Reference docs"
    assert "# API Guide" in md
    assert "## Endpoints" in md
    assert "- GET /items" in md
    assert "```\ncurl https://example.com/api\n```" in md
    assert "| Code | Meaning |" in md
    assert "| 200 | OK |" in md
    assert "Copyright" not in md
    assert "https://example.com/docs/auth" in links
    assert "https://example.com/logo.png" not in links


def test_bfs_crawl_depth_origin_dedup_robots_and_skip_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_public_dns(monkeypatch)
    pages = {
        "https://docs.example.com/robots.txt": (
            "text/plain",
            "User-agent: *\nDisallow: /private\n",
        ),
        "https://docs.example.com/": (
            "text/html",
            """
            <html><head><title>Home</title></head><body><main>
              <h1>Home</h1>
              <p>Welcome to the docs home page with plenty of text.</p>
              <a href="/guide">Guide</a>
              <a href="/guide-dup">Guide Duplicate</a>
              <a href="/private/secret">Private</a>
              <a href="https://other.example.com/ext">External</a>
            </main></body></html>
            """,
        ),
        "https://docs.example.com/guide": (
            "text/html",
            """
            <html><head><title>Guide</title></head><body><main>
              <h1>Guide</h1>
              <p>Detailed guide content that should be crawled at depth 1.</p>
              <a href="/deep">Deep</a>
            </main></body></html>
            """,
        ),
        "https://docs.example.com/guide-dup": (
            "text/html",
            """
            <html><head><title>Guide</title></head><body><main>
              <h1>Guide</h1>
              <p>Detailed guide content that should be crawled at depth 1.</p>
              <a href="/deep">Deep</a>
            </main></body></html>
            """,
        ),
        "https://docs.example.com/deep": (
            "text/html",
            "<html><head><title>Deep</title></head><body><main><h1>Deep</h1></main></body></html>",
        ),
    }

    def fake_fetch(
        _self: WebConnector,
        url: str,
        *,
        allowed_domains: tuple[str, ...],
        timeout_seconds: float,
    ) -> tuple[str, str, str]:
        del allowed_domains, timeout_seconds
        if url not in pages:
            raise ValueError(f"404 for {url}")
        ctype, body = pages[url]
        return url, ctype, body

    monkeypatch.setattr(WebConnector, "_fetch_static_page", fake_fetch)

    conn = _connector(
        {
            "url": "https://docs.example.com/",
            "max_depth": 1,
            "max_pages": 10,
            "same_origin_only": True,
            "respect_robots_txt": True,
            "render_js": "never",
        }
    )
    res = conn.sync()
    assert res["status"] == "success"
    assert (
        res["pages_crawled"] == 2
    )  # root + /guide (/guide-dup deduplicated, /deep beyond depth 1)
    assert res["crawled_urls"] == [
        "https://docs.example.com/",
        "https://docs.example.com/guide",
    ]
    assert "## Page 1: Home" in res["payload"]
    assert "## Page 2: Guide" in res["payload"]
    assert any(err["reason"] == "blocked_by_robots_txt" for err in res["errors"])

    # Second run with same hash skips cleanly
    conn.connector.config["last_content_hash"] = res["hash"]
    skipped = conn.sync()
    assert skipped["status"] == "skipped"
    assert skipped["hash"] == res["hash"]


def test_spa_auto_render_uses_playwright_when_static_shell_is_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_public_dns(monkeypatch)

    monkeypatch.setattr(
        WebConnector,
        "_fetch_static_page",
        lambda _self, url, **_kw: (
            url,
            "text/html",
            '<html><body><div id="root"></div><script src="/app.js"></script></body></html>',
        ),
    )
    monkeypatch.setattr(
        WebConnector,
        "_load_robots_parser",
        lambda _self, _url, **_kw: None,
    )
    monkeypatch.setattr(
        WebConnector,
        "_render_with_playwright",
        lambda _self, _url, **_kw: (
            "<html><head><title>SPA Docs</title></head><body><main>"
            "<h1>SPA Docs</h1><p>Client-rendered content loaded via Playwright.</p>"
            "</main></body></html>"
        ),
    )

    conn = _connector({"url": "https://spa.example.com/", "max_depth": 0, "render_js": "auto"})
    res = conn.sync()
    assert res["status"] == "success"
    assert res["js_rendered_pages"] == 1
    assert "Client-rendered content loaded via Playwright." in res["payload"]
