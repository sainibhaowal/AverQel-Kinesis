from __future__ import annotations

import io
import posixpath
import zipfile
from pathlib import Path

from bs4 import BeautifulSoup
from defusedxml.ElementTree import fromstring

from app.core.errors import ApiError
from app.ingestion.services.extractors.base import (
    BaseExtractor,
    ExtractionRequest,
    ExtractionResult,
)

_MAX_EPUB_UNCOMPRESSED_BYTES = 100 * 1024 * 1024


class EpubExtractor(BaseExtractor):
    """Extract ordered chapter text from EPUB archives using stdlib zipfile + BeautifulSoup."""

    supported_extensions = frozenset({".epub"})
    extraction_method = "epub_spine_text"

    def __init__(self, *, max_text_chars: int = 2_000_000) -> None:
        self.max_text_chars = max_text_chars

    def can_handle(self, request: ExtractionRequest) -> bool:
        return (
            Path(request.filename).suffix.lower() == ".epub"
            or request.content_type.lower() == "application/epub+zip"
        )

    @staticmethod
    def _safe_read(zf: zipfile.ZipFile, member: str) -> bytes:
        normalized = posixpath.normpath(member.lstrip("/"))
        if normalized.startswith("..") or posixpath.isabs(normalized):
            raise ApiError(
                code="VALIDATION_ERROR",
                message="EPUB contains unsafe internal path.",
                status_code=400,
            )
        info = zf.getinfo(normalized)
        if info.file_size > _MAX_EPUB_UNCOMPRESSED_BYTES:
            raise ApiError(
                code="VALIDATION_ERROR",
                message="EPUB entry exceeds maximum safe size.",
                status_code=400,
            )
        return zf.read(info)

    def extract(self, request: ExtractionRequest) -> ExtractionResult:
        try:
            zf = zipfile.ZipFile(io.BytesIO(request.payload))
        except zipfile.BadZipFile as exc:
            raise ApiError(
                code="VALIDATION_ERROR",
                message="Uploaded file is not a valid EPUB archive.",
                status_code=422,
            ) from exc

        with zf:
            total_uncompressed = sum(info.file_size for info in zf.infolist())
            if total_uncompressed > _MAX_EPUB_UNCOMPRESSED_BYTES:
                raise ApiError(
                    code="VALIDATION_ERROR",
                    message="EPUB archive exceeds uncompressed size limit.",
                    status_code=422,
                )

            opf_path = ""
            if "META-INF/container.xml" in zf.namelist():
                container_xml = self._safe_read(zf, "META-INF/container.xml")
                root = fromstring(container_xml)
                rootfile = root.find(".//{*}rootfile")
                if rootfile is not None:
                    opf_path = str(rootfile.attrib.get("full-path") or "")

            chapter_paths: list[str] = []
            if opf_path and opf_path in zf.namelist():
                opf_dir = posixpath.dirname(opf_path)
                opf_root = fromstring(self._safe_read(zf, opf_path))
                manifest = {
                    str(item.attrib.get("id")): str(item.attrib.get("href"))
                    for item in opf_root.findall(".//{*}manifest/{*}item")
                    if item.attrib.get("id") and item.attrib.get("href")
                }
                for itemref in opf_root.findall(".//{*}spine/{*}itemref"):
                    idref = itemref.attrib.get("idref")
                    if idref and idref in manifest:
                        joined = posixpath.normpath(posixpath.join(opf_dir, manifest[idref]))
                        if joined in zf.namelist():
                            chapter_paths.append(joined)

            if not chapter_paths:
                chapter_paths = sorted(
                    name
                    for name in zf.namelist()
                    if name.lower().endswith((".xhtml", ".html", ".htm"))
                )

            chapters: list[str] = []
            pages: list[dict[str, object]] = []
            for idx, path in enumerate(chapter_paths, start=1):
                raw_html = self._safe_read(zf, path).decode("utf-8", errors="replace")
                soup = BeautifulSoup(raw_html, "html.parser")
                for tag in soup(["script", "style"]):
                    tag.decompose()
                text = soup.get_text(separator="\n", strip=True)
                if text:
                    chapters.append(text)
                    pages.append({"page": idx, "text": text})

            full_text = "\n\n---\n\n".join(chapters)[: self.max_text_chars]
            if not full_text.strip():
                raise ApiError(
                    code="VALIDATION_ERROR",
                    message="No readable text content found in EPUB.",
                    status_code=422,
                )
            return ExtractionResult(
                text=full_text,
                extraction_method=self.extraction_method,
                page_count=len(pages) or 1,
                coverage_score=1.0,
                layout_blocks=pages,
            )
