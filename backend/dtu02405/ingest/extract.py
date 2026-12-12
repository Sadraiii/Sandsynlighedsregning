"""Per-page text extraction. Pages keep their original numbers for citations.

PyMuPDF reads the embedded text layer. Many older scanned solutions have none;
those are flagged ``none``/``partial`` so the indexing report can ask for OCR
instead of the search silently missing them.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

import fitz  # PyMuPDF

# A page with fewer characters than this is treated as having no text layer.
EMPTY_PAGE_CHARS = 40

SUPPORTED_SUFFIXES = {".pdf", ".html", ".htm", ".txt", ".md"}


@dataclass
class Extracted:
    pages: list[str]
    method: str          # pymupdf / html / text
    status: str          # full / partial / none


def _status(pages: list[str]) -> str:
    if not pages:
        return "none"
    empty = sum(1 for p in pages if len(p.strip()) < EMPTY_PAGE_CHARS)
    if empty == len(pages):
        return "none"
    # One blank page (e.g. an empty back page) is normal; flag only real gaps.
    if empty >= 2 and empty / len(pages) > 0.25:
        return "partial"
    return "full"


class _TextOnly(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in ("br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "pre"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(raw: str) -> str:
    p = _TextOnly()
    p.feed(raw)
    text = html.unescape("".join(p.parts))
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def _read_text_file(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def extract(path: Path) -> Extracted:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        with fitz.open(path) as doc:
            pages = [page.get_text() for page in doc]
        return Extracted(pages, "pymupdf", _status(pages))
    if suffix in (".html", ".htm"):
        pages = [html_to_text(_read_text_file(path))]
        return Extracted(pages, "html", _status(pages))
    if suffix in (".txt", ".md") or path.suffix == "":
        pages = [_read_text_file(path)]
        return Extracted(pages, "text", _status(pages))
    raise ValueError(f"unsupported file type: {path.suffix}")


def is_supported(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_SUFFIXES or (path.suffix == "" and path.is_file())
