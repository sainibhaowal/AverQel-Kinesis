from __future__ import annotations

import hashlib
import html
import json
import re
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
from defusedxml.ElementTree import fromstring

from app.integrations.services.connectors.connector_service import ConnectorService
from app.integrations.services.connectors.health_utils import (
    build_health_report,
    classify_health_status,
)
from app.integrations.services.web.web_connector import _validate_public_crawl_url

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
_PLAYER_RESP_RE = re.compile(r"ytInitialPlayerResponse\s*=\s*(\{.+?\});", re.DOTALL)


def extract_youtube_video_id(raw_url: str) -> str:
    """Extract and validate a YouTube video ID from watch, youtu.be, shorts, or live URLs."""
    text = raw_url.strip()
    if _VIDEO_ID_RE.fullmatch(text):
        return text
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if host == "youtu.be":
        vid = parsed.path.strip("/").split("/")[0]
    elif host in {"youtube.com", "m.youtube.com", "youtube-nocookie.com"}:
        if parsed.path == "/watch":
            vid = parse_qs(parsed.query).get("v", [""])[0]
        else:
            parts = [p for p in parsed.path.strip("/").split("/") if p]
            vid = parts[1] if len(parts) >= 2 and parts[0] in {"shorts", "live", "embed"} else ""
    else:
        raise ValueError("URL must be a valid youtube.com or youtu.be video link.")
    if not _VIDEO_ID_RE.fullmatch(vid):
        raise ValueError("Could not extract a valid YouTube video ID.")
    return vid


def _format_ts(ms: int) -> str:
    total_sec = max(0, ms // 1000)
    hours, rem = divmod(total_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


class YouTubeConnector(ConnectorService):
    """Zero-broker YouTube transcript ingestion connector."""

    def _fetch_transcript(
        self, video_id: str, *, languages: tuple[str, ...], include_timestamps: bool
    ) -> tuple[str, str, str]:
        watch_url = _validate_public_crawl_url(f"https://www.youtube.com/watch?v={video_id}")
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept-Language": "en-US,en;q=0.9",
        }
        with httpx.Client(
            timeout=20.0, follow_redirects=False, trust_env=False, headers=headers
        ) as client:
            resp = client.get(watch_url)
            resp.raise_for_status()
            match = _PLAYER_RESP_RE.search(resp.text)
            if not match:
                raise ValueError("Could not parse YouTube player metadata.")
            player = json.loads(match.group(1))
            details = player.get("videoDetails") or {}
            title = str(details.get("title") or f"YouTube Video {video_id}").strip()
            author = str(details.get("author") or "Unknown Channel").strip()

            tracks = (
                player.get("captions", {})
                .get("playerCaptionsTracklistRenderer", {})
                .get("captionTracks", [])
            )
            if not tracks:
                raise ValueError("No captions or transcripts are available for this video.")

            selected = tracks[0]
            if languages:
                for lang in languages:
                    found = next(
                        (
                            t
                            for t in tracks
                            if str(t.get("languageCode", "")).lower().startswith(lang.lower())
                        ),
                        None,
                    )
                    if found:
                        selected = found
                        break

            base_url = str(selected.get("baseUrl") or "")
            if not base_url:
                raise ValueError("Selected caption track has no download URL.")
            track_url = _validate_public_crawl_url(base_url + "&fmt=json3")
            cap_resp = client.get(track_url)
            cap_resp.raise_for_status()

            lines: list[str] = []
            try:
                data = cap_resp.json()
                for event in data.get("events", []):
                    segs = event.get("segs") or []
                    text = "".join(str(s.get("utf8") or "") for s in segs).strip()
                    text = " ".join(html.unescape(text).split())
                    if not text:
                        continue
                    if include_timestamps and "tStartMs" in event:
                        lines.append(f"[{_format_ts(int(event['tStartMs']))}] {text}")
                    else:
                        lines.append(text)
            except Exception:
                root = fromstring(cap_resp.text)
                for elem in root.findall(".//text"):
                    text = " ".join(html.unescape(elem.text or "").split())
                    if not text:
                        continue
                    if include_timestamps and elem.attrib.get("start"):
                        ms = int(float(elem.attrib["start"]) * 1000)
                        lines.append(f"[{_format_ts(ms)}] {text}")
                    else:
                        lines.append(text)

            if not lines:
                raise ValueError("Caption track returned empty transcript.")
            return title, author, "\n\n".join(lines)

    def sync(self) -> dict[str, Any]:
        cfg = self.connector.config or {}
        raw_url = str(cfg.get("url") or cfg.get("video_url") or "").strip()
        if not raw_url:
            return {"status": "error", "message": "No YouTube URL configured."}
        try:
            video_id = extract_youtube_video_id(raw_url)
            langs = tuple(
                str(x).strip() for x in (cfg.get("languages") or ["en"]) if str(x).strip()
            )
            include_ts = bool(cfg.get("include_timestamps", True))
            title, author, transcript = self._fetch_transcript(
                video_id, languages=langs, include_timestamps=include_ts
            )

            markdown = "\n".join(
                [
                    f"# YouTube Transcript: {title}",
                    "",
                    f"**Channel:** {author}",
                    f"**Video URL:** https://www.youtube.com/watch?v={video_id}",
                    "",
                    "---",
                    "",
                    "## Transcript",
                    "",
                    transcript,
                    "",
                ]
            )
            content_hash = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
            if cfg.get("last_content_hash") == content_hash:
                return {
                    "status": "skipped",
                    "hash": content_hash,
                    "message": "Transcript up-to-date",
                }

            return {
                "status": "success",
                "title": title,
                "payload": markdown,
                "hash": content_hash,
                "filename": f"youtube_{video_id}.md",
                "summary": f"Ingested transcript for '{title}' ({author}).",
                "message": f"Successfully ingested YouTube transcript: {title}",
            }
        except Exception as exc:  # noqa: BLE001
            return {"status": "error", "message": f"YouTube sync failed: {exc}"}

    def validate_config(self) -> bool:
        raw_url = str((self.connector.config or {}).get("url") or "").strip()
        try:
            extract_youtube_video_id(raw_url)
            return True
        except Exception:  # noqa: BLE001
            return False

    def validate_health(self) -> dict[str, Any]:
        raw_url = str((self.connector.config or {}).get("url") or "").strip()
        try:
            video_id = extract_youtube_video_id(raw_url)
            return build_health_report(
                status="healthy",
                healthy=True,
                message=f"Valid YouTube video target ({video_id}).",
                metadata={"provider": "youtube-transcript", "video_id": video_id},
            )
        except Exception as exc:  # noqa: BLE001
            status, error_code = classify_health_status(exception=exc, message=str(exc))
            return build_health_report(
                status=status,
                healthy=False,
                error_code=error_code,
                message=str(exc),
                metadata={"provider": "youtube-transcript"},
            )
