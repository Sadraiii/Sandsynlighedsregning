"""Per-page text extraction. Pages keep their original numbers for citations.

PyMuPDF reads the embedded text layer. Many older scanned solutions have none;
PDF pages under ``EMPTY_PAGE_CHARS`` characters are OCR'd with Tesseract when it
is available (see ``ocr.py``; ``DTU02405_OCR=0`` disables it). Pages that are
still empty are flagged ``none``/``partial`` so the indexing report can ask for
OCR instead of the search silently missing them.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

import fitz  # PyMuPDF

from . import ocr as ocr_mod

# A page with fewer characters than this is treated as having no text layer.
EMPTY_PAGE_CHARS = 40

SUPPORTED_SUFFIXES = {".pdf", ".html", ".htm", ".txt", ".md"}


@dataclass
class Extracted:
    pages: list[str]
    method: str          # pymupdf / html / text (method of the file's own text)
    status: str          # full / partial / none, after OCR
    page_methods: list[str] = field(default_factory=list)       # per page: method or 'ocr'
    ocr_confidence: dict[int, float | None] = field(default_factory=dict)  # 1-based page -> mean conf
    ocr_errors: list[str] = field(default_factory=list)         # per-page OCR failures / unavailability

    def __post_init__(self) -> None:
        if not self.page_methods:
            self.page_methods = [self.method] * len(self.pages)


def is_empty(text: str) -> bool:
    return len(text.strip()) < EMPTY_PAGE_CHARS


def _status(pages: list[str]) -> str:
    if not pages:
        return "none"
    empty = sum(1 for p in pages if is_empty(p))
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


def apply_ocr(path: Path, ex: Extracted, indices: list[int] | None = None) -> Extracted:
    """OCR the given 0-based pages (default: the empty ones) in place; never raises."""
    todo = [i for i, p in enumerate(ex.pages) if is_empty(p)] if indices is None else indices
    if not todo:
        return ex
    ok, info = ocr_mod.ocr_available()
    if not ok:
        ex.ocr_errors.append(f"OCR unavailable: {info.get('error')}")
        return ex
    try:
        results = ocr_mod.ocr_pdf_pages(path, todo)
    except Exception as exc:
        ex.ocr_errors.append(f"OCR failed: {exc}")
        return ex
    for i, res in sorted(results.items()):
        if isinstance(res, Exception):
            ex.ocr_errors.append(f"page {i + 1}: OCR failed: {res}")
            continue
        # Keep a short native text layer if OCR found even less (e.g. a page number only).
        if len(res.text.strip()) >= len(ex.pages[i].strip()):
            ex.pages[i] = res.text
            ex.page_methods[i] = "ocr"
            ex.ocr_confidence[i + 1] = res.confidence
    ex.status = _status(ex.pages)
    return ex


def extract(path: Path, ocr: bool | None = None) -> Extracted:
    """Extract per-page text. ``ocr=None`` follows ``DTU02405_OCR`` (default on)."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        with fitz.open(path) as doc:
            pages = [page.get_text() for page in doc]
        ex = Extracted(pages, "pymupdf", _status(pages))
        if ocr if ocr is not None else ocr_mod.ocr_enabled():
            apply_ocr(path, ex)
        return ex
    if suffix in (".html", ".htm"):
        pages = [html_to_text(_read_text_file(path))]
        return Extracted(pages, "html", _status(pages))
    if suffix in (".txt", ".md") or path.suffix == "":
        pages = [_read_text_file(path)]
        return Extracted(pages, "text", _status(pages))
    raise ValueError(f"unsupported file type: {path.suffix}")


def is_supported(path: Path) -> bool:
    return path.suffix.lower() in SUPPORTED_SUFFIXES or (path.suffix == "" and path.is_file())
