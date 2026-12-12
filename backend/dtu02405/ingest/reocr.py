"""OCR pages of documents that are already in the library (``python -m dtu02405 ocr``).

For each selected PDF document, pages whose stored text is shorter than
``EMPTY_PAGE_CHARS`` and not already OCR'd are OCR'd (``force`` also redoes
pages OCR'd before) from the original in the content store. The ``page`` row and its ``page_fts`` entry
are replaced, ``text_status`` is recomputed, the old "needs OCR" issue is
resolved, and exam splitting / answer extraction is re-run for documents that
produced no questions / answers from their missing text layer.
"""
from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from ..config import Settings
from ..textnorm import fix_pdf_artifacts, for_search
from . import ocr as ocr_mod
from . import store
from .answers import extract_answers
from .extract import EMPTY_PAGE_CHARS, _status
from .importer import (LOW_CONF_MARK, NEEDS_OCR_MARK, FileResult, _import_answers, _import_exam,
                       _issue, low_confidence_message, needs_ocr_message)
from .metadata import classify


@dataclass
class DocOcrResult:
    document_id: int
    filename: str
    pages_ocrd: int = 0
    status_before: str = ""
    status_after: str = ""
    answers_added: int = 0
    questions_added: int = 0
    seconds: float = 0.0
    errors: list[str] = field(default_factory=list)


Progress = Callable[[DocOcrResult], None]


def _candidate_docs(conn: sqlite3.Connection, doc_ids: list[int] | None) -> list[sqlite3.Row]:
    sql = "SELECT id, sha256, original_filename, kind, exam_date, text_status FROM source_document"
    if doc_ids:
        return conn.execute(f"{sql} WHERE id IN ({','.join('?' * len(doc_ids))}) ORDER BY id", doc_ids).fetchall()
    return conn.execute(f"{sql} WHERE text_status != 'full' ORDER BY id").fetchall()


def ocr_documents(conn: sqlite3.Connection, settings: Settings, doc_ids: list[int] | None = None,
                  force: bool = False, progress: Progress | None = None) -> list[DocOcrResult]:
    """OCR missing page text of imported documents. ``doc_ids=None`` means every
    document whose ``text_status`` is not ``full``. ``force`` re-OCRs pages that
    were OCR'd before. Raises RuntimeError when Tesseract is unavailable."""
    ok, info = ocr_mod.ocr_available()
    if not ok:
        raise RuntimeError(f"OCR unavailable: {info.get('error')}")
    results: list[DocOcrResult] = []
    for doc in _candidate_docs(conn, doc_ids):
        try:
            res = _ocr_document(conn, settings, doc, force)
        except Exception as exc:  # one broken document must not stop the rest
            res = DocOcrResult(int(doc["id"]), doc["original_filename"], status_before=doc["text_status"],
                               status_after=doc["text_status"], errors=[f"OCR failed: {exc}"])
        results.append(res)
        if progress:
            progress(res)
    return results


def _ocr_document(conn: sqlite3.Connection, settings: Settings, doc: sqlite3.Row, force: bool) -> DocOcrResult:
    t0 = time.perf_counter()
    doc_id = int(doc["id"])
    res = DocOcrResult(doc_id, doc["original_filename"], status_before=doc["text_status"],
                       status_after=doc["text_status"])
    path = store.find(settings.store_dir, doc["sha256"])
    if path is None or path.suffix.lower() != ".pdf":
        res.errors.append("original not in store" if path is None else "not a PDF")
        return res
    pages = conn.execute(
        "SELECT id, page_no, text, text_method FROM page WHERE document_id = ? ORDER BY page_no", (doc_id,)
    ).fetchall()
    if force:
        todo = [p for p in pages if p["text_method"] == "ocr" or len(p["text"].strip()) < EMPTY_PAGE_CHARS]
    else:
        todo = [p for p in pages if p["text_method"] != "ocr" and len(p["text"].strip()) < EMPTY_PAGE_CHARS]
    if not todo:
        res.seconds = time.perf_counter() - t0
        return res
    ocr_results = ocr_mod.ocr_pdf_pages(path, [p["page_no"] - 1 for p in todo])
    texts = {p["page_no"]: p["text"] for p in pages}
    conf: dict[int, float | None] = {}
    with conn:
        for p in todo:
            r = ocr_results.get(p["page_no"] - 1)
            if isinstance(r, Exception) or r is None:
                res.errors.append(f"page {p['page_no']}: OCR failed: {r}")
                continue
            new = fix_pdf_artifacts(r.text)
            if p["text_method"] != "ocr" and len(new.strip()) < len(p["text"].strip()):
                continue
            # page_fts is contentless with contentless_delete=1: delete by rowid, then re-insert.
            conn.execute("DELETE FROM page_fts WHERE rowid = ?", (p["id"],))
            conn.execute("UPDATE page SET text = ?, text_method = 'ocr', char_count = ? WHERE id = ?",
                         (new, len(new.strip()), p["id"]))
            conn.execute("INSERT INTO page_fts(rowid, text) VALUES (?,?)", (p["id"], for_search(new)))
            texts[p["page_no"]] = new
            conf[p["page_no"]] = r.confidence
            res.pages_ocrd += 1
        all_pages = [texts[no] for no in sorted(texts)]
        status = _status(all_pages)
        res.status_after = status
        conn.execute("UPDATE source_document SET text_status = ? WHERE id = ?", (status, doc_id))
        if res.pages_ocrd:
            _refresh_issues(conn, doc_id, res.filename, all_pages, status, conf)
            _rerun_parsers(conn, settings, doc, all_pages, res)
    res.seconds = time.perf_counter() - t0
    return res


def _refresh_issues(conn: sqlite3.Connection, doc_id: int, name: str, pages: list[str], status: str,
                    conf: dict[int, float | None]) -> None:
    old = conn.execute(
        "SELECT id, message FROM import_issue WHERE document_id = ? AND resolved = 0 AND message LIKE ?",
        (doc_id, f"%{NEEDS_OCR_MARK}%"),
    ).fetchall()
    conn.executemany("UPDATE import_issue SET resolved = 1 WHERE id = ?", [(r["id"],) for r in old])
    # Confidence notes from an earlier OCR run (e.g. before --force) no longer apply.
    conn.execute("UPDATE import_issue SET resolved = 1 WHERE document_id = ? AND resolved = 0 "
                 "AND severity = 'info' AND message LIKE ?", (doc_id, f"%{LOW_CONF_MARK}%"))
    if status != "full":
        _issue(conn, doc_id, name, "review", needs_ocr_message(pages))
    if msg := low_confidence_message(conf):
        _issue(conn, doc_id, name, "info", msg)


def _rerun_parsers(conn: sqlite3.Connection, settings: Settings, doc: sqlite3.Row, pages: list[str],
                   res: DocOcrResult) -> None:
    doc_id = int(doc["id"])
    meta = classify(doc["original_filename"])
    if not meta.exam_key:
        return
    fr = FileResult(filename=doc["original_filename"], status="imported", document_id=doc_id)
    if doc["kind"] in ("exam_solution", "answer_key"):
        has = conn.execute("SELECT 1 FROM official_answer WHERE document_id = ? LIMIT 1", (doc_id,)).fetchone()
        if has or not extract_answers(pages):
            return
        conn.execute(
            "UPDATE import_issue SET resolved = 1 WHERE document_id = ? AND resolved = 0 "
            "AND message LIKE 'no answers recognised%'", (doc_id,))
        _import_answers(conn, fr, meta, doc_id, pages)
        res.answers_added = fr.answers
    elif doc["kind"] == "exam":
        has = conn.execute("SELECT 1 FROM question WHERE document_id = ? LIMIT 1", (doc_id,)).fetchone()
        if not has:
            _import_exam(conn, fr, meta, doc_id, pages)
            res.questions_added = fr.questions
