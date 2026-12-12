"""``python -m dtu02405 ocr``: OCR already-imported documents and print progress."""
from __future__ import annotations

import sqlite3

from .config import Settings
from .ingest.ocr import ocr_available, worker_count
from .ingest.reocr import DocOcrResult, ocr_documents


def run_ocr(conn: sqlite3.Connection, settings: Settings, doc_ids: list[int], all_missing: bool,
            force: bool) -> int:
    if not doc_ids and not all_missing:
        print("nothing to do: pass --all-missing or --doc ID ...")
        return 2
    ok, info = ocr_available()
    if not ok:
        print(f"OCR unavailable: {info.get('error')}")
        return 1
    print(f"tesseract {info['version']} at {info['path']} languages={','.join(info['languages'])} "
          f"workers={worker_count()}")

    def show(r: DocOcrResult) -> None:
        line = f"[{r.document_id}] {r.filename}: {r.pages_ocrd} page(s) OCR'd, {r.status_before} -> {r.status_after}"
        if r.pages_ocrd:
            line += f", {r.seconds:.1f}s ({r.seconds / r.pages_ocrd:.2f}s/page)"
        if r.answers_added:
            line += f", answers={r.answers_added}"
        if r.questions_added:
            line += f", questions={r.questions_added}"
        print(line, flush=True)
        for e in r.errors:
            print(f"    ! {e}")

    results = ocr_documents(conn, settings, doc_ids or None, force=force, progress=show)
    pages = sum(r.pages_ocrd for r in results)
    secs = sum(r.seconds for r in results)
    print(f"documents={len(results)} pages_ocrd={pages} seconds={secs:.1f}"
          + (f" ({secs / pages:.2f}s/page)" if pages else ""))
    return 0
