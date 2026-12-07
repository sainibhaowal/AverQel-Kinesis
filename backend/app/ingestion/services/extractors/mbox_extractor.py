from __future__ import annotations

import email.message
import mailbox
import tempfile
from pathlib import Path

from bs4 import BeautifulSoup

from app.core.errors import ApiError
from app.ingestion.services.extractors.base import (
    BaseExtractor,
    ExtractionRequest,
    ExtractionResult,
)


class MboxExtractor(BaseExtractor):
    """Extract emails from .mbox archives using Python stdlib mailbox + email."""

    supported_extensions = frozenset({".mbox"})
    extraction_method = "mbox_email_parser"

    def __init__(self, *, max_text_chars: int = 2_000_000) -> None:
        self.max_text_chars = max_text_chars

    def can_handle(self, request: ExtractionRequest) -> bool:
        return (
            Path(request.filename).suffix.lower() == ".mbox"
            or request.content_type.lower() == "application/mbox"
        )

    @staticmethod
    def _extract_body(msg: email.message.Message) -> str:
        plain_parts: list[str] = []
        html_parts: list[str] = []
        if msg.is_multipart():
            for part in msg.walk():
                disp = str(part.get_content_disposition() or "").lower()
                if disp == "attachment":
                    continue
                ctype = part.get_content_type()
                raw = part.get_payload(decode=True)
                if not isinstance(raw, bytes):
                    continue
                charset = part.get_content_charset() or "utf-8"
                decoded = raw.decode(charset, errors="replace")
                if ctype == "text/plain":
                    plain_parts.append(decoded.strip())
                elif ctype == "text/html":
                    html_parts.append(decoded)
        else:
            raw = msg.get_payload(decode=True)
            if isinstance(raw, bytes):
                charset = msg.get_content_charset() or "utf-8"
                decoded = raw.decode(charset, errors="replace")
                if msg.get_content_type() == "text/html":
                    html_parts.append(decoded)
                else:
                    plain_parts.append(decoded.strip())

        if plain_parts:
            return "\n\n".join(p for p in plain_parts if p)
        if html_parts:
            soup = BeautifulSoup("\n".join(html_parts), "html.parser")
            for tag in soup(["script", "style"]):
                tag.decompose()
            return " ".join(soup.get_text().split())
        return ""

    def extract(self, request: ExtractionRequest) -> ExtractionResult:
        with tempfile.NamedTemporaryFile(suffix=".mbox") as tmp:
            tmp.write(request.payload)
            tmp.flush()
            mbox = mailbox.mbox(tmp.name)
            try:
                sections: list[str] = []
                pages: list[dict[str, object]] = []
                for idx, msg in enumerate(mbox, start=1):
                    subject = str(msg.get("Subject") or "(No Subject)").strip()
                    sender = str(msg.get("From") or "Unknown").strip()
                    date = str(msg.get("Date") or "").strip()
                    body = self._extract_body(msg)
                    if not body:
                        continue
                    block = "\n".join(
                        [
                            f"## Email {idx}: {subject}",
                            f"**From:** {sender}",
                            f"**Date:** {date}" if date else "",
                            "",
                            body,
                        ]
                    ).strip()
                    sections.append(block)
                    pages.append({"page": idx, "text": block})
            finally:
                mbox.close()

        full_text = "\n\n---\n\n".join(sections)[: self.max_text_chars]
        if not full_text.strip():
            raise ApiError(
                code="VALIDATION_ERROR",
                message="No readable messages found in MBOX archive.",
                status_code=422,
            )
        return ExtractionResult(
            text=full_text,
            extraction_method=self.extraction_method,
            page_count=len(pages) or 1,
            coverage_score=1.0,
            layout_blocks=pages,
        )
