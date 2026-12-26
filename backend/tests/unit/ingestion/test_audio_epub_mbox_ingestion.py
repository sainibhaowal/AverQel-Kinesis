from __future__ import annotations

import io
import zipfile

import httpx
import pytest
from defusedxml.common import DefusedXmlException

from app.core.config import get_settings
from app.core.errors import ApiError
from app.ingestion.services.extractors.audio_extractor import (
    AUDIO_EXTENSIONS,
    AudioTranscriptionExtractor,
)
from app.ingestion.services.extractors.base import ExtractionRequest
from app.ingestion.services.extractors.epub_extractor import EpubExtractor
from app.ingestion.services.extractors.mbox_extractor import MboxExtractor
from app.ingestion.services.extractors.router import ExtractorRouter
from app.ingestion.services.pipeline.ingestion_service import IngestionService

pytestmark = pytest.mark.unit_no_db


def test_supported_formats_and_config_include_audio_epub_and_mbox() -> None:
    settings = get_settings()
    allowed = {ext.lower() for ext in settings.upload_allowed_extensions}
    assert ".epub" in allowed
    assert ".mbox" in allowed
    assert AUDIO_EXTENSIONS.issubset(allowed)

    router = ExtractorRouter(settings)
    formats = {item.extension: item for item in router.describe_supported_formats()}
    assert formats[".epub"].category == "ebook"
    assert formats[".mbox"].category == "email"
    for ext in AUDIO_EXTENSIONS:
        assert formats[ext].category == "audio"
        assert formats[ext].extraction_method == "audio_transcription"


def test_ingestion_service_mime_checks_for_audio_epub_mbox() -> None:
    service = object.__new__(IngestionService)
    assert service._is_mime_compatible_with_extension(extension=".mp3", mime_type="audio/mpeg")
    assert service._is_mime_compatible_with_extension(extension=".webm", mime_type="video/webm")
    assert service._is_mime_compatible_with_extension(
        extension=".epub", mime_type="application/epub+zip"
    )
    assert service._is_mime_compatible_with_extension(
        extension=".epub", mime_type="application/zip"
    )
    assert service._is_mime_compatible_with_extension(
        extension=".mbox", mime_type="application/mbox"
    )
    assert service._is_mime_compatible_with_extension(extension=".mbox", mime_type="text/plain")


def test_audio_extractor_transcribes_via_openai_stt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")

    def fake_post(self, url: str, **_kwargs: object) -> httpx.Response:
        req = httpx.Request("POST", url)
        return httpx.Response(200, request=req, json={"text": "Quarterly revenue grew 18 percent."})

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    extractor = AudioTranscriptionExtractor(settings=get_settings())
    req = ExtractionRequest(
        filename="earnings.mp3",
        content_type="audio/mpeg",
        payload=b"FAKE-MP3-BYTES",
    )
    assert extractor.can_handle(req) is True
    res = extractor.extract(req)
    assert res.extraction_method == "audio_transcription"
    assert "Quarterly revenue grew 18 percent." in res.text
    assert res.layout_blocks[0]["stt_provider"] == "openai"


def test_epub_extractor_reads_spine_chapters_and_blocks_unsafe_archive() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        )
        zf.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf">'
            "<manifest>"
            '<item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/>'
            '<item id="ch2" href="ch2.xhtml" media-type="application/xhtml+xml"/>'
            "</manifest>"
            '<spine><itemref idref="ch2"/><itemref idref="ch1"/></spine>'
            "</package>",
        )
        zf.writestr(
            "OEBPS/ch1.xhtml", "<html><body><h1>Chapter One</h1><p>First.</p></body></html>"
        )
        zf.writestr(
            "OEBPS/ch2.xhtml",
            "<html><body><script>bad()</script><h1>Chapter Two</h1><p>Second.</p></body></html>",
        )

    extractor = EpubExtractor()
    res = extractor.extract(
        ExtractionRequest(
            filename="book.epub",
            content_type="application/epub+zip",
            payload=buf.getvalue(),
        )
    )
    assert res.page_count == 2
    assert res.text.index("Chapter Two") < res.text.index("Chapter One")
    assert "bad()" not in res.text

    with pytest.raises(ApiError) as exc_info:
        extractor.extract(
            ExtractionRequest(
                filename="bad.epub",
                content_type="application/epub+zip",
                payload=b"not-a-zip",
            )
        )
    assert exc_info.value.code == "VALIDATION_ERROR"


def test_epub_extractor_rejects_xml_entities() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "META-INF/container.xml",
            '<!DOCTYPE container [<!ENTITY x "expanded">]>'
            '<container><rootfiles><rootfile full-path="book.opf" />'
            "</rootfiles></container>",
        )

    with pytest.raises(DefusedXmlException):
        EpubExtractor().extract(
            ExtractionRequest(
                filename="entity.epub",
                content_type="application/epub+zip",
                payload=buf.getvalue(),
            )
        )


def test_mbox_extractor_parses_plain_and_html_emails() -> None:
    raw_mbox = (
        b"From alice@example.com Mon Dec  7 00:00:00 2026\n"
        b"From: alice@example.com\n"
        b"Subject: Budget Review\n"
        b"Date: Mon, 7 Dec 2026 00:00:00 +0000\n"
        b"Content-Type: text/plain; charset=utf-8\n\n"
        b"Please review Q4 numbers.\n\n"
        b"From bob@example.com Mon Dec  7 01:00:00 2026\n"
        b"From: bob@example.com\n"
        b"Subject: HTML Update\n"
        b"Content-Type: text/html; charset=utf-8\n\n"
        b"<html><body><p>Deployed <b>v2.1</b>.</p></body></html>\n"
    )
    extractor = MboxExtractor()
    res = extractor.extract(
        ExtractionRequest(
            filename="archive.mbox",
            content_type="application/mbox",
            payload=raw_mbox,
        )
    )
    assert res.page_count == 2
    assert "## Email 1: Budget Review" in res.text
    assert "Please review Q4 numbers." in res.text
    assert "## Email 2: HTML Update" in res.text
    assert "Deployed v2.1." in res.text
