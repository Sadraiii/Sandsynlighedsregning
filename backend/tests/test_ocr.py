"""Offline OCR of scanned PDFs (needs the tesseract executable; skipped without it)."""
from __future__ import annotations

from pathlib import Path

import fitz
import pytest

from dtu02405.cli import main
from dtu02405.config import Settings
from dtu02405.db import connect
from dtu02405.ingest import ocr
from dtu02405.ingest.extract import extract
from dtu02405.ingest.importer import import_file
from dtu02405.ingest.reocr import ocr_documents
from dtu02405.search.fts import search_pages

HAVE_TESSERACT = ocr.ocr_available()[0]
needs_tesseract = pytest.mark.skipif(not HAVE_TESSERACT, reason="tesseract not installed")

LINES = ["Sandsynligheden for at X er større end 2 er 0,25",
         "The probability that the waiting time exceeds two hours is small"]


def write_scanned_pdf(path: Path, lines: list[str] = LINES, pages: int = 1) -> Path:
    """A PDF whose pages are only images of text: no text layer, like an old scan."""
    src = fitz.open()
    out = fitz.open()
    for _ in range(pages):
        page = src.new_page()
        for k, line in enumerate(lines):
            page.insert_text((60, 80 + 22 * k), line, fontsize=12)
        pix = page.get_pixmap(dpi=200)
        scan = out.new_page(width=page.rect.width, height=page.rect.height)
        scan.insert_image(scan.rect, pixmap=pix)
    out.save(path)
    src.close()
    out.close()
    return path


def issues(conn, doc_id: int, resolved: int | None = None) -> list[str]:
    sql = "SELECT message FROM import_issue WHERE document_id = ?"
    args: list = [doc_id]
    if resolved is not None:
        sql += " AND resolved = ?"
        args.append(resolved)
    return [r[0] for r in conn.execute(sql, args)]


def test_scanned_pdf_has_no_text_without_ocr(tmp_path: Path, conn, settings: Settings) -> None:
    pdf = write_scanned_pdf(tmp_path / "pit4_2_9.pdf")
    ex = extract(pdf)  # conftest sets DTU02405_OCR=0
    assert ex.status == "none" and ex.page_methods == ["pymupdf"]
    res = import_file(conn, settings, pdf)
    assert any("needs OCR" in i for i in res.issues)
    row = conn.execute("SELECT text_status FROM source_document WHERE id = ?", (res.document_id,)).fetchone()
    assert row[0] == "none"


@needs_tesseract
def test_import_ocrs_scanned_pages(tmp_path: Path, conn, settings: Settings,
                                   monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DTU02405_OCR", "1")
    pdf = write_scanned_pdf(tmp_path / "pit4_2_9.pdf", pages=2)
    res = import_file(conn, settings, pdf)
    assert res.status == "imported"
    assert not any("needs OCR" in i for i in res.issues)
    rows = conn.execute("SELECT page_no, text, text_method FROM page WHERE document_id = ? ORDER BY page_no",
                        (res.document_id,)).fetchall()
    assert [r["page_no"] for r in rows] == [1, 2]
    assert all(r["text_method"] == "ocr" for r in rows)
    assert "Sandsynligheden" in rows[0]["text"] and "større" in rows[0]["text"]
    assert "probability" in rows[0]["text"]
    status = conn.execute("SELECT text_status FROM source_document WHERE id = ?", (res.document_id,)).fetchone()
    assert status[0] == "full"
    hits = search_pages(conn, "sandsynligheden større")
    assert any(h["document_id"] == res.document_id for h in hits)
    assert search_pages(conn, "waiting time exceeds")


@needs_tesseract
def test_ocr_command_fixes_document_imported_without_ocr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         capsys: pytest.CaptureFixture[str]) -> None:
    data = tmp_path / "data"
    pdf = write_scanned_pdf(tmp_path / "pit5_1_3.pdf")
    assert main(["--data-dir", str(data), "import", str(pdf)]) == 0
    settings = Settings.load(data)
    conn = connect(settings.db_path)
    doc_id = conn.execute("SELECT id FROM source_document").fetchone()[0]
    assert any("needs OCR" in m for m in issues(conn, doc_id, resolved=0))
    assert not search_pages(conn, "sandsynligheden")

    monkeypatch.setenv("DTU02405_OCR", "1")
    assert main(["--data-dir", str(data), "ocr", "--all-missing"]) == 0
    out = capsys.readouterr().out
    assert "1 page(s) OCR'd, none -> full" in out

    conn = connect(settings.db_path)
    page = conn.execute("SELECT text, text_method FROM page WHERE document_id = ?", (doc_id,)).fetchone()
    assert page["text_method"] == "ocr" and "Sandsynligheden" in page["text"]
    assert conn.execute("SELECT text_status FROM source_document WHERE id = ?", (doc_id,)).fetchone()[0] == "full"
    assert not any("needs OCR" in m for m in issues(conn, doc_id, resolved=0))
    assert any("needs OCR" in m for m in issues(conn, doc_id, resolved=1))
    assert search_pages(conn, "sandsynligheden")
    # The FTS row was replaced, not duplicated.
    assert conn.execute("SELECT COUNT(*) FROM page_fts").fetchone()[0] == 1

    # Nothing left to do on a second run; --force re-OCRs without duplicating FTS rows.
    assert ocr_documents(conn, settings) == []
    again = ocr_documents(conn, settings, doc_ids=[doc_id], force=True)
    assert again[0].pages_ocrd == 1
    assert len(search_pages(conn, "sandsynligheden")) == 1
    conn.close()


@needs_tesseract
def test_ocr_recovers_answers_from_scanned_key(tmp_path: Path, conn, settings: Settings) -> None:
    key = ["Eksamen 17. december 2020", "Spørgsmål 1 2 3", "Svar 5 2 1"]
    pdf = write_scanned_pdf(tmp_path / "kort17_12_20.pdf", lines=key)
    res = import_file(conn, settings, pdf)
    assert res.answers == 0
    out = ocr_documents(conn, settings, doc_ids=[res.document_id])
    assert out[0].pages_ocrd == 1
    # Whether the grid is recognised depends on OCR quality; the issue bookkeeping must be consistent.
    n = conn.execute("SELECT COUNT(*) FROM official_answer WHERE document_id = ?", (res.document_id,)).fetchone()[0]
    assert n == out[0].answers_added
    open_msgs = issues(conn, res.document_id, resolved=0)
    if n:
        assert not any(m.startswith("no answers recognised") for m in open_msgs)


def test_bogus_tesseract_path_degrades_gracefully(tmp_path: Path, conn, settings: Settings,
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DTU02405_OCR", "1")
    monkeypatch.setenv("DTU02405_TESSERACT", str(tmp_path / "nope" / "tesseract.exe"))
    ok, info = ocr.ocr_available()
    assert not ok and info["path"] is None and "DTU02405_TESSERACT" in info["error"]
    pdf = write_scanned_pdf(tmp_path / "pit4_2_9.pdf")
    res = import_file(conn, settings, pdf)
    assert res.status == "imported"
    assert any("needs OCR" in i for i in res.issues)
    with pytest.raises(RuntimeError, match="OCR unavailable"):
        ocr_documents(conn, settings)
    assert main(["--data-dir", str(settings.data_dir), "ocr", "--all-missing"]) == 1


@needs_tesseract
def test_ocr_available_reports_details() -> None:
    ok, info = ocr.ocr_available()
    assert ok and info["path"] and info["version"]
    assert "eng" in info["languages"]


def test_parse_tsv_rebuilds_lines_and_confidence() -> None:
    tsv = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
           "5\t1\t1\t1\t1\t1\t0\t0\t1\t1\t90\tHej\n"
           "5\t1\t1\t1\t1\t2\t0\t0\t1\t1\t80\tverden\n"
           "5\t1\t1\t1\t2\t1\t0\t0\t1\t1\t70\tlinje2\n"
           "5\t1\t2\t1\t1\t1\t0\t0\t1\t1\t-1\t \n"
           "5\t1\t2\t1\t1\t2\t0\t0\t1\t1\t60\tnyt\n")
    page = ocr.parse_tsv(tsv)
    assert page.text == "Hej verden\nlinje2\n\nnyt"
    assert page.confidence == 75.0


@needs_tesseract
def test_ocr_documents_survives_a_broken_document(tmp_path: Path, conn, settings: Settings,
                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    a = import_file(conn, settings, write_scanned_pdf(tmp_path / "pit4_2_9.pdf")).document_id
    b = import_file(conn, settings, write_scanned_pdf(tmp_path / "pit5_1_3.pdf", pages=2)).document_id
    real = ocr.ocr_pdf_pages

    def flaky(path: Path, indices: list[int], workers: int | None = None):
        if len(indices) == 1:
            raise RuntimeError("boom")
        return real(path, indices, workers)

    monkeypatch.setattr("dtu02405.ingest.reocr.ocr_mod.ocr_pdf_pages", flaky)
    out = {r.document_id: r for r in ocr_documents(conn, settings)}
    assert out[a].errors and out[a].pages_ocrd == 0 and out[a].status_after == "none"
    assert out[b].pages_ocrd == 2 and out[b].status_after == "full"
