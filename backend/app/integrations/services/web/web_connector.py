from __future__ import annotations

import fnmatch
import hashlib
import ipaddress
import logging
import re
import socket
from collections import deque
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urldefrag, urljoin, urlparse, urlunparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup
from bs4.element import NavigableString, Tag

from app.integrations.services.connectors.connector_service import ConnectorService
from app.integrations.services.connectors.health_utils import (
    ConnectorHealthStatus,
    build_health_report,
    classify_health_status,
)

logger = logging.getLogger(__name__)

_DEFAULT_USER_AGENT = "Mozilla/5.0 (compatible; AverQel-Bot/1.0; +https://averqel.com/bot)"
_MAX_DEPTH_LIMIT = 3
_DEFAULT_MAX_DEPTH = 1
_MAX_PAGES_LIMIT = 50
_DEFAULT_MAX_PAGES = 20
_MAX_REDIRECTS = 5
_MAX_PAGE_BYTES = 2 * 1024 * 1024
_DEFAULT_TIMEOUT_SECONDS = 20.0
_ALLOWED_SCHEMES = frozenset({"http", "https"})
_ALLOWED_CONTENT_TYPES = (
    "text/html",
    "application/xhtml+xml",
    "text/plain",
    "text/markdown",
    "application/xml",
    "text/xml",
)
_SKIPPED_EXTENSIONS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".svg",
        ".ico",
        ".bmp",
        ".pdf",
        ".zip",
        ".tar",
        ".gz",
        ".bz2",
        ".7z",
        ".rar",
        ".mp3",
        ".wav",
        ".ogg",
        ".mp4",
        ".webm",
        ".avi",
        ".mov",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".exe",
        ".dmg",
        ".deb",
        ".rpm",
        ".apk",
        ".css",
        ".js",
        ".mjs",
    }
)
_BLOCKED_IPS = frozenset(
    {
        ipaddress.ip_address("169.254.169.254"),
        ipaddress.ip_address("100.100.100.200"),
    }
)
_BOILERPLATE_TAGS = (
    "script",
    "style",
    "noscript",
    "svg",
    "nav",
    "footer",
    "header",
    "aside",
    "form",
    "iframe",
    "button",
)


class WebCrawlSecurityError(ValueError):
    """Raised when a crawl target violates SSRF or scheme safety rules."""


@dataclass(frozen=True, slots=True)
class CrawlOptions:
    """Normalized crawl configuration derived from connector.config."""

    start_url: str
    max_depth: int = _DEFAULT_MAX_DEPTH
    max_pages: int = _DEFAULT_MAX_PAGES
    same_origin_only: bool = True
    allowed_domains: tuple[str, ...] = ()
    include_patterns: tuple[str, ...] = ()
    exclude_patterns: tuple[str, ...] = ()
    respect_robots_txt: bool = True
    render_js: Literal["auto", "never", "always"] = "auto"
    timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS


@dataclass(frozen=True, slots=True)
class CrawledPage:
    """Extracted representation of one crawled web page."""

    url: str
    depth: int
    title: str
    description: str
    markdown: str
    content_hash: str
    js_rendered: bool = False


def _clamp_int(value: Any, *, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _normalize_str_tuple(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list | tuple | set):
        return ()
    return tuple(str(item).strip() for item in value if str(item).strip())


def _canonicalize_url(raw_url: str) -> str:
    cleaned, _ = urldefrag(raw_url.strip())
    parsed = urlparse(cleaned)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").rstrip(".").lower()
    port = parsed.port
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        netloc = host
    elif port is not None:
        netloc = f"{host}:{port}"
    else:
        netloc = host
    path = parsed.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    return urlunparse((scheme, netloc, path, "", parsed.query, ""))


def _validate_public_crawl_url(
    raw_url: str,
    *,
    allowed_domains: tuple[str, ...] = (),
) -> str:
    """Validate scheme, credentials, domain allowlist, and public IP resolution."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise WebCrawlSecurityError("Crawl URL is empty.")
    parsed = urlparse(raw_url.strip())
    scheme = parsed.scheme.lower()
    if scheme not in _ALLOWED_SCHEMES or not parsed.hostname or parsed.username or parsed.password:
        raise WebCrawlSecurityError(
            "Only HTTP/HTTPS URLs without embedded credentials are allowed."
        )
    host = parsed.hostname.rstrip(".").lower()
    if allowed_domains:
        normalized = [d.lower().lstrip(".") for d in allowed_domains if d.strip()]
        if not any(host == dom or host.endswith(f".{dom}") for dom in normalized):
            raise WebCrawlSecurityError(f"Host '{host}' is outside the allowed domains.")

    port = parsed.port or (443 if scheme == "https" else 80)
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WebCrawlSecurityError(f"Could not resolve host '{host}'.") from exc

    for addr in addresses:
        try:
            ip = ipaddress.ip_address(addr[4][0])
        except ValueError as exc:
            raise WebCrawlSecurityError(f"Invalid resolved IP for host '{host}'.") from exc
        if (
            ip in _BLOCKED_IPS
            or ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_unspecified
            or ip.is_reserved
        ):
            raise WebCrawlSecurityError(
                f"Blocked non-public IP address resolved for host '{host}'."
            )

    return _canonicalize_url(raw_url)


def _should_skip_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        return True
    path_lower = parsed.path.lower()
    return any(path_lower.endswith(ext) for ext in _SKIPPED_EXTENSIONS)


def _matches_filters(
    url: str,
    *,
    include_patterns: tuple[str, ...],
    exclude_patterns: tuple[str, ...],
) -> bool:
    if exclude_patterns and any(fnmatch.fnmatch(url, pat) for pat in exclude_patterns):
        return False
    if include_patterns and not any(fnmatch.fnmatch(url, pat) for pat in include_patterns):
        return False
    return True


def _looks_like_spa_shell(html_content: str, extracted_markdown: str) -> bool:
    """Detect pages whose static HTML is an empty JS application shell."""
    if len(extracted_markdown.strip()) >= 200:
        return False
    lowered = html_content.lower()
    has_scripts = "<script" in lowered
    has_spa_markers = any(
        marker in lowered
        for marker in (
            'id="root"',
            'id="app"',
            'id="__next"',
            'id="__nuxt"',
            "data-reactroot",
            "ng-version",
            "enable javascript",
        )
    )
    return has_scripts and (has_spa_markers or len(extracted_markdown.strip()) < 60)


def _render_table_markdown(table: Tag) -> str:
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        if not isinstance(tr, Tag):
            continue
        cells: list[str] = []
        for cell in tr.find_all(["th", "td"]):
            if isinstance(cell, Tag):
                cells.append(" ".join(cell.get_text(" ", strip=True).split()).replace("|", "\\|"))
        if cells:
            rows.append(cells)
    if not rows:
        return ""
    col_count = max(len(r) for r in rows)
    normalized = [r + [""] * (col_count - len(r)) for r in rows]
    lines = [
        "| " + " | ".join(normalized[0]) + " |",
        "| " + " | ".join("---" for _ in range(col_count)) + " |",
    ]
    for row in normalized[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _node_to_markdown(node: Tag | NavigableString, depth: int = 0) -> list[str]:
    if isinstance(node, NavigableString):
        text = " ".join(str(node).split())
        return [text] if text else []

    name = (node.name or "").lower()
    if name in _BOILERPLATE_TAGS:
        return []
    if node.get("aria-hidden") == "true":
        return []

    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        level = int(name[1])
        text = " ".join(node.get_text(" ", strip=True).split())
        return [f"{'#' * level} {text}"] if text else []

    if name == "pre":
        code_text = node.get_text("\n").strip("\n")
        return [f"```\n{code_text}\n```"] if code_text else []

    if name == "blockquote":
        inner = " ".join(node.get_text(" ", strip=True).split())
        return [f"> {inner}"] if inner else []

    if name == "table":
        rendered = _render_table_markdown(node)
        return [rendered] if rendered else []

    if name in {"ul", "ol"}:
        items: list[str] = []
        indent = "  " * depth
        for idx, li in enumerate(node.find_all("li", recursive=False), start=1):
            if not isinstance(li, Tag):
                continue
            prefix = f"{idx}." if name == "ol" else "-"
            # Extract direct text and nested lists separately for clean hierarchy
            nested_lists = [
                nested
                for nested in li.find_all(["ul", "ol"], recursive=False)
                if isinstance(nested, Tag)
            ]
            for nl in nested_lists:
                nl.extract()
            li_text = " ".join(li.get_text(" ", strip=True).split())
            if li_text:
                items.append(f"{indent}{prefix} {li_text}")
            for nl in nested_lists:
                items.extend(_node_to_markdown(nl, depth=depth + 1))
        return items

    if name in {"p", "li"}:
        text = " ".join(node.get_text(" ", strip=True).split())
        return [text] if text else []

    # Container elements: recurse in document order
    lines: list[str] = []
    for child in node.children:
        if isinstance(child, Tag | NavigableString):
            lines.extend(_node_to_markdown(child, depth=depth))
    return lines


def extract_structured_markdown(html_content: str, url: str) -> tuple[str, str, str, list[str]]:
    """Extract (title, description, markdown, discovered_links) from HTML."""
    soup = BeautifulSoup(html_content, "html.parser")

    # Collect links before decomposing nav/header/footer? Keep main/body links,
    # excluding script/style/iframe, so documentation sidebars & content links work.
    discovered: list[str] = []
    for anchor in soup.find_all("a", href=True):
        if not isinstance(anchor, Tag):
            continue
        href = str(anchor.get("href", "")).strip()
        if not href or href.startswith(("#", "mailto:", "javascript:", "tel:")):
            continue
        resolved = _canonicalize_url(urljoin(url, href))
        if not _should_skip_url(resolved):
            discovered.append(resolved)

    title = ""
    if soup.title and soup.title.string:
        title = " ".join(soup.title.string.split())
    if not title:
        h1 = soup.find("h1")
        if h1:
            title = " ".join(h1.get_text(" ", strip=True).split())
    if not title:
        title = url

    description = ""
    meta_desc = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    if isinstance(meta_desc, Tag) and meta_desc.get("content"):
        description = " ".join(str(meta_desc["content"]).split())

    for tag in soup(_BOILERPLATE_TAGS):
        if isinstance(tag, Tag):
            tag.decompose()
    for hidden in soup.find_all(None, attrs={"aria-hidden": "true"}):
        if isinstance(hidden, Tag):
            hidden.decompose()

    root_candidate = soup.find("main") or soup.find("article") or soup.body
    root = root_candidate if isinstance(root_candidate, Tag) else soup
    blocks = _node_to_markdown(root)
    markdown = "\n\n".join(block for block in blocks if block.strip())
    if not markdown:
        markdown = " ".join(root.get_text(" ", strip=True).split())

    return title, description, markdown, discovered


class WebConnector(ConnectorService):
    """Production-grade BFS Web Crawler Connector with SSRF and SPA support."""

    def _build_options(self) -> CrawlOptions:
        cfg = self.connector.config or {}
        url = str(cfg.get("url") or "").strip()
        render_raw = str(cfg.get("render_js") or "auto").strip().lower()
        render_js: Literal["auto", "never", "always"] = (
            render_raw if render_raw in {"auto", "never", "always"} else "auto"  # type: ignore[assignment]
        )
        timeout = float(cfg.get("timeout_seconds") or _DEFAULT_TIMEOUT_SECONDS)
        timeout = max(3.0, min(60.0, timeout))
        return CrawlOptions(
            start_url=url,
            max_depth=_clamp_int(
                cfg.get("max_depth"),
                default=_DEFAULT_MAX_DEPTH,
                minimum=0,
                maximum=_MAX_DEPTH_LIMIT,
            ),
            max_pages=_clamp_int(
                cfg.get("max_pages"),
                default=_DEFAULT_MAX_PAGES,
                minimum=1,
                maximum=_MAX_PAGES_LIMIT,
            ),
            same_origin_only=bool(cfg.get("same_origin_only", True)),
            allowed_domains=_normalize_str_tuple(cfg.get("allowed_domains")),
            include_patterns=_normalize_str_tuple(cfg.get("include_patterns")),
            exclude_patterns=_normalize_str_tuple(cfg.get("exclude_patterns")),
            respect_robots_txt=bool(cfg.get("respect_robots_txt", True)),
            render_js=render_js,
            timeout_seconds=timeout,
        )

    @staticmethod
    def _headers() -> dict[str, str]:
        return {
            "User-Agent": _DEFAULT_USER_AGENT,
            "Accept": (
                "text/html,application/xhtml+xml,text/plain,text/markdown,"
                "application/xml;q=0.9,*/*;q=0.8"
            ),
            "Accept-Language": "en-US,en;q=0.8",
        }

    def _fetch_static_page(
        self,
        url: str,
        *,
        allowed_domains: tuple[str, ...],
        timeout_seconds: float,
    ) -> tuple[str, str, str]:
        """Fetch one URL safely with manual SSRF-checked redirects and size cap."""
        current = _validate_public_crawl_url(url, allowed_domains=allowed_domains)
        with httpx.Client(
            timeout=httpx.Timeout(timeout_seconds, connect=min(5.0, timeout_seconds)),
            follow_redirects=False,
            trust_env=False,
            headers=self._headers(),
        ) as client:
            for _ in range(_MAX_REDIRECTS + 1):
                with client.stream("GET", current) as response:
                    if 300 <= response.status_code < 400:
                        location = response.headers.get("location")
                        if not location:
                            raise ValueError(f"Redirect without Location header from {current}")
                        current = _validate_public_crawl_url(
                            urljoin(current, location),
                            allowed_domains=allowed_domains,
                        )
                        continue
                    response.raise_for_status()
                    content_type = (
                        response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    )
                    if content_type and not any(
                        content_type.startswith(allowed) for allowed in _ALLOWED_CONTENT_TYPES
                    ):
                        raise ValueError(f"Unsupported content-type: {content_type}")

                    chunks: list[bytes] = []
                    total = 0
                    for chunk in response.iter_bytes():
                        total += len(chunk)
                        if total > _MAX_PAGE_BYTES:
                            raise ValueError(f"Response exceeded {_MAX_PAGE_BYTES} byte limit")
                        chunks.append(chunk)
                    encoding = response.encoding or "utf-8"
                    text = b"".join(chunks).decode(encoding, errors="replace")
                    return current, content_type or "text/html", text

        raise ValueError(f"Exceeded {_MAX_REDIRECTS} redirects for {url}")

    def _probe_url_safe(
        self,
        url: str,
        *,
        allowed_domains: tuple[str, ...],
        timeout_seconds: float = 10.0,
    ) -> int:
        """Perform an SSRF-safe HEAD (or fallback GET) probe for config/health checks."""
        current = _validate_public_crawl_url(url, allowed_domains=allowed_domains)
        with httpx.Client(
            timeout=httpx.Timeout(timeout_seconds, connect=min(5.0, timeout_seconds)),
            follow_redirects=False,
            trust_env=False,
            headers=self._headers(),
        ) as client:
            for _ in range(_MAX_REDIRECTS + 1):
                response = client.head(current)
                if response.status_code == 405:
                    response = client.get(current)
                if 300 <= response.status_code < 400:
                    location = response.headers.get("location")
                    if not location:
                        return response.status_code
                    current = _validate_public_crawl_url(
                        urljoin(current, location),
                        allowed_domains=allowed_domains,
                    )
                    continue
                return response.status_code
        raise ValueError(f"Exceeded {_MAX_REDIRECTS} redirects for {url}")

    def _render_with_playwright(
        self,
        url: str,
        *,
        allowed_domains: tuple[str, ...],
        timeout_seconds: float,
    ) -> str | None:
        """Optionally render a JS-heavy SPA using Playwright if installed."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return None

        validated = _validate_public_crawl_url(url, allowed_domains=allowed_domains)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    context = browser.new_context(user_agent=_DEFAULT_USER_AGENT)
                    page = context.new_page()

                    def _route_guard(route: Any) -> None:
                        req_url = route.request.url
                        if req_url.startswith(("http://", "https://")):
                            try:
                                _validate_public_crawl_url(req_url, allowed_domains=allowed_domains)
                            except WebCrawlSecurityError:
                                route.abort()
                                return
                        route.continue_()

                    page.route("**/*", _route_guard)
                    page.goto(
                        validated,
                        wait_until="networkidle",
                        timeout=int(timeout_seconds * 1000),
                    )
                    return page.content()
                finally:
                    browser.close()
        except Exception as exc:  # noqa: BLE001
            logger.debug("Playwright SPA render fallback for %s: %s", validated, exc)
            return None

    def _load_robots_parser(
        self,
        origin_url: str,
        *,
        allowed_domains: tuple[str, ...],
        timeout_seconds: float,
    ) -> RobotFileParser | None:
        parsed = urlparse(origin_url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        parser = RobotFileParser()
        try:
            _, _, body = self._fetch_static_page(
                robots_url,
                allowed_domains=allowed_domains,
                timeout_seconds=min(5.0, timeout_seconds),
            )
            parser.parse(body.splitlines())
            return parser
        except Exception:  # noqa: BLE001
            return None

    def _crawl_site(self, options: CrawlOptions) -> tuple[list[CrawledPage], list[dict[str, str]]]:
        start_canonical = _validate_public_crawl_url(
            options.start_url, allowed_domains=options.allowed_domains
        )
        start_netloc = urlparse(start_canonical).netloc.lower()

        robots_cache: dict[str, RobotFileParser | None] = {}
        queue: deque[tuple[str, int]] = deque([(start_canonical, 0)])
        visited: set[str] = {start_canonical}
        seen_hashes: set[str] = set()
        pages: list[CrawledPage] = []
        errors: list[dict[str, str]] = []

        while queue and len(pages) < options.max_pages:
            current_url, depth = queue.popleft()
            if not _matches_filters(
                current_url,
                include_patterns=options.include_patterns,
                exclude_patterns=options.exclude_patterns,
            ):
                continue

            if options.respect_robots_txt:
                origin = urlparse(current_url).netloc.lower()
                if origin not in robots_cache:
                    robots_cache[origin] = self._load_robots_parser(
                        current_url,
                        allowed_domains=options.allowed_domains,
                        timeout_seconds=options.timeout_seconds,
                    )
                rp = robots_cache[origin]
                if rp is not None and not rp.can_fetch(_DEFAULT_USER_AGENT, current_url):
                    errors.append({"url": current_url, "reason": "blocked_by_robots_txt"})
                    continue

            try:
                final_url, content_type, raw_body = self._fetch_static_page(
                    current_url,
                    allowed_domains=options.allowed_domains,
                    timeout_seconds=options.timeout_seconds,
                )
                visited.add(final_url)

                js_rendered = False
                if content_type in {"text/plain", "text/markdown"}:
                    title = final_url
                    description = ""
                    markdown = raw_body.strip()
                    discovered_links: list[str] = []
                else:
                    title, description, markdown, discovered_links = extract_structured_markdown(
                        raw_body, final_url
                    )
                    should_render_js = options.render_js == "always" or (
                        options.render_js == "auto" and _looks_like_spa_shell(raw_body, markdown)
                    )
                    if should_render_js:
                        rendered_html = self._render_with_playwright(
                            final_url,
                            allowed_domains=options.allowed_domains,
                            timeout_seconds=options.timeout_seconds,
                        )
                        if rendered_html:
                            r_title, r_desc, r_md, r_links = extract_structured_markdown(
                                rendered_html, final_url
                            )
                            if len(r_md.strip()) > len(markdown.strip()):
                                title, description, markdown, discovered_links = (
                                    r_title,
                                    r_desc,
                                    r_md,
                                    r_links,
                                )
                                js_rendered = True

                if not markdown.strip():
                    errors.append({"url": final_url, "reason": "empty_content"})
                    continue

                page_hash = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
                if page_hash in seen_hashes:
                    continue
                seen_hashes.add(page_hash)

                pages.append(
                    CrawledPage(
                        url=final_url,
                        depth=depth,
                        title=title,
                        description=description,
                        markdown=markdown,
                        content_hash=page_hash,
                        js_rendered=js_rendered,
                    )
                )

                if depth < options.max_depth:
                    for link in discovered_links:
                        if link in visited or len(visited) >= options.max_pages * 4:
                            continue
                        link_netloc = urlparse(link).netloc.lower()
                        if options.same_origin_only and link_netloc != start_netloc:
                            continue
                        visited.add(link)
                        queue.append((link, depth + 1))

            except Exception as exc:  # noqa: BLE001
                errors.append({"url": current_url, "reason": str(exc)})

        return pages, errors

    @staticmethod
    def _compile_crawl_markdown(options: CrawlOptions, pages: list[CrawledPage]) -> tuple[str, str]:
        root_page = pages[0]
        total_chars = sum(len(p.markdown) for p in pages)
        lines: list[str] = [
            f"# Intelligence Source: {root_page.title}",
            "",
            f"**Origin URL:** {options.start_url}",
            f"**Pages Crawled:** {len(pages)}",
            f"**Max Depth:** {options.max_depth}",
            f"**Total Content Length:** {total_chars}",
            "",
            "---",
        ]
        for idx, page in enumerate(pages, start=1):
            lines.extend(
                [
                    "",
                    f"## Page {idx}: {page.title}",
                    f"**URL:** {page.url}",
                    f"**Depth:** {page.depth}",
                ]
            )
            if page.description:
                lines.append(f"**Summary:** {page.description}")
            if page.js_rendered:
                lines.append("**Rendered:** JavaScript SPA")
            lines.extend(["", page.markdown, "", "---"])

        compiled = "\n".join(lines).strip() + "\n"
        return root_page.title, compiled

    def sync(self) -> dict[str, Any]:
        options = self._build_options()
        if not options.start_url:
            return {"status": "error", "error": "No URL configured for web connector"}

        try:
            pages, errors = self._crawl_site(options)
            if not pages:
                detail = errors[0]["reason"] if errors else "No crawlable content found"
                return {"status": "error", "message": f"Crawl failed: {detail}", "errors": errors}

            title, markdown_content = self._compile_crawl_markdown(options, pages)
            payload = markdown_content.encode("utf-8")
            content_hash = hashlib.sha256(payload).hexdigest()

            if self.connector.config.get("last_content_hash") == content_hash:
                return {
                    "status": "skipped",
                    "hash": content_hash,
                    "pages_crawled": len(pages),
                    "pages_failed": len(errors),
                    "message": "Content is already up-to-date",
                }

            parsed = urlparse(options.start_url)
            safe_slug = re.sub(r"[^A-Za-z0-9._-]+", "_", parsed.netloc + parsed.path).strip("_")
            filename = f"web_{safe_slug[:48] or 'site'}.md"

            return {
                "status": "success",
                "title": title,
                "payload": markdown_content,
                "hash": content_hash,
                "filename": filename,
                "summary": (
                    f"Crawled {len(pages)} page(s) from {parsed.netloc} "
                    f"(max depth {max(p.depth for p in pages)})."
                ),
                "pages_crawled": len(pages),
                "pages_failed": len(errors),
                "crawl_depth_reached": max(p.depth for p in pages),
                "js_rendered_pages": sum(1 for p in pages if p.js_rendered),
                "crawled_urls": [p.url for p in pages],
                "errors": errors[:10],
                "message": f"Successfully crawled {len(pages)} page(s): {title}",
            }
        except Exception as exc:  # noqa: BLE001
            logger.error("Web Sync Failure: %s", exc)
            return {"status": "error", "message": f"Crawl failed: {exc}"}

    def validate_config(self) -> bool:
        options = self._build_options()
        if not options.start_url:
            return False
        try:
            status_code = self._probe_url_safe(
                options.start_url,
                allowed_domains=options.allowed_domains,
                timeout_seconds=min(10.0, options.timeout_seconds),
            )
            return status_code < 400
        except Exception:  # noqa: BLE001
            return False

    def validate_health(self) -> dict[str, Any]:
        options = self._build_options()
        if not options.start_url:
            return build_health_report(
                status="degraded",
                healthy=False,
                message="No URL configured for web connector.",
                error_code="missing_url",
                metadata={"provider": "web-crawler"},
            )
        try:
            status_code = self._probe_url_safe(
                options.start_url,
                allowed_domains=options.allowed_domains,
                timeout_seconds=min(10.0, options.timeout_seconds),
            )
            if status_code < 400:
                return build_health_report(
                    status="healthy",
                    healthy=True,
                    http_status=status_code,
                    metadata={"provider": "web-crawler"},
                )
            status: ConnectorHealthStatus = "offline" if status_code >= 500 else "degraded"
            return build_health_report(
                status=status,
                healthy=False,
                message=f"Web crawl endpoint returned {status_code}.",
                error_code=f"http_{status_code}",
                http_status=status_code,
                metadata={"provider": "web-crawler"},
            )
        except WebCrawlSecurityError as exc:
            return build_health_report(
                status="degraded",
                healthy=False,
                message=str(exc),
                error_code="invalid_url",
                metadata={"provider": "web-crawler"},
            )
        except Exception as exc:  # noqa: BLE001
            status, error_code = classify_health_status(exception=exc, message=str(exc))
            return build_health_report(
                status=status,
                healthy=False,
                message=str(exc),
                error_code=error_code,
                metadata={"provider": "web-crawler"},
            )
