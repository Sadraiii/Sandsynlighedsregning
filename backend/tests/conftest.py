"""Shared fixtures. Tests build small synthetic PDFs; no DTU material is committed."""
from __future__ import annotations

from pathlib import Path

import fitz
import pytest

from dtu02405.config import Settings
from dtu02405.db import connect


def write_pdf(path: Path, pages: list[list[str]]) -> Path:
    """Write a PDF whose pages hold the given lines, one text line each."""
    doc = fitz.open()
    for lines in pages:
        page = doc.new_page()
        y = 60.0
        for line in lines:
            if line:
                page.insert_text((60, y), line, fontsize=10)
            y += 14
    doc.save(path)
    doc.close()
    return path


EXAM_PAGES = [
    ["Skriftlig prøve, 17. december 2020", "Kursus 02405 Sandsynlighedsregning", "Alle hjælpemidler tilladt",
     "Fortsæt på side 2"],
    ["Opgave 1",
     "En pendler har observeret, at for de morgentog, der kommer til tiden,",
     "er der en sandsynlighed på 1/5 for at finde en siddeplads.",
     "Spørgsmål 1",
     "Hvad er sandsynligheden for at finde en siddeplads?",
     "1 2", "8/15", "2 2", "1/3", "3 2", "1/4", "4 2", "2/15", "5 2", "1/15", "6 2", "Ved ikke",
     "Fortsæt på side 3"],
    ["Opgave 2",
     "Ventetiden er eksponentialfordelt med rate 2.",
     "Spørgsmål 2",
     "Find middelværdien af ventetiden.",
     "1 2", "2", "2 2", "1/2", "3 2", "1/4", "4 2", "4", "5 2", "1", "6 2", "Ved ikke",
     "Spørgsmål 3",
     "Find variansen af ventetiden.",
     "1 2", "1/4", "2 2", "1/2", "3 2", "2", "4 2", "4", "5 2", "1", "6 2", "Ved ikke",
     "Slut på opgavesættet."],
]

KEY_PAGES = [["Eksamen 17. december 2020", "Spørgsmål", "1", "2", "3", "Svar", "5", "2", "1"]]


@pytest.fixture(autouse=True)
def _ocr_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the suite fast: OCR runs only in tests that enable it (test_ocr.py)."""
    monkeypatch.setenv("DTU02405_OCR", "0")


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings.load(tmp_path / "data")


@pytest.fixture()
def conn(settings: Settings):
    c = connect(settings.db_path)
    yield c
    c.close()


@pytest.fixture()
def corpus(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    src.mkdir()
    write_pdf(src / "eks17_12_20.pdf", EXAM_PAGES)
    write_pdf(src / "kort17_12_20.pdf", KEY_PAGES)
    write_pdf(src / "losn16_12_04.pdf", [[], [], []])  # scanned: no text layer
    (src / "notes.xyz").write_text("not importable")
    return src


def seed_learning_rows(c, exams: int = 2, questions: int = 30) -> list[int]:
    """Insert synthetic exams with `questions` questions each, six options, an official
    answer key with pct_correct, directly into the database (no PDFs). Returns exam ids.

    Question n of every exam has correct option ((n - 1) % 5) + 1 and pct_correct
    cycling 85 / 55 / 25 (easy / medium / hard). Question 30 of the first exam has
    two disagreeing sources (no agreed answer).
    """
    exam_ids = []
    with c:
        for e in range(exams):
            date = f"20{20 + e}-12-17"
            doc = c.execute(
                """INSERT INTO source_document(sha256, original_filename, category, kind, language, exam_date,
                       source_priority, page_count, text_status, imported_at)
                   VALUES (?,?,?,?,?,?,1,30,'full','2026-01-01T00:00:00')""",
                (f"sha-exam-{e}", f"eks17_12_{20 + e}.pdf", "exam", "exam", "da", date),
            ).lastrowid
            key = c.execute(
                """INSERT INTO source_document(sha256, original_filename, category, kind, language, exam_date,
                       source_priority, page_count, text_status, imported_at)
                   VALUES (?,?,?,?,?,?,1,1,'full','2026-01-01T00:00:00')""",
                (f"sha-key-{e}", f"kort17_12_{20 + e}.pdf", "exam", "answer_key", "da", date),
            ).lastrowid
            exam_id = c.execute("INSERT INTO exam(exam_date, label, sitting) VALUES (?,?,?)",
                                (date, f"17 Dec 20{20 + e}", "december")).lastrowid
            exam_ids.append(int(exam_id))
            for n in range(1, questions + 1):
                stem = ["Find sandsynligheden for at mindst en er defekt (binomialfordeling).",
                        "Ventetiden er eksponentialfordelt med rate 2. Find middelværdien.",
                        "X og Y er uafhængige normalfordelte. Find variansen af X+Y."][n % 3]
                qid = c.execute(
                    """INSERT INTO question(exam_id, document_id, language, question_no, problem_no, problem_text,
                           stem_text, page_start, page_end) VALUES (?,?,?,?,?,?,?,?,?)""",
                    (exam_id, doc, "da", n, (n + 1) // 2, f"Opgave {(n + 1) // 2}", f"{stem} (spm {n})", n, n),
                ).lastrowid
                for o in range(1, 7):
                    c.execute("INSERT INTO answer_option(question_id, option_no, text) VALUES (?,?,?)",
                              (qid, o, "Ved ikke" if o == 6 else f"svar {o}"))
                correct = ((n - 1) % 5) + 1
                pct = [85, 55, 25][n % 3]
                c.execute(
                    """INSERT INTO official_answer(exam_id, question_no, option_no, pct_correct, document_id, page_no,
                           excerpt, provenance) VALUES (?,?,?,?,?,1,?,'official_answer_key')""",
                    (exam_id, n, correct, pct, key, f"{n} {correct}"),
                )
                if e == 0 and n == questions:
                    c.execute(
                        """INSERT INTO official_answer(exam_id, question_no, option_no, pct_correct, document_id,
                               page_no, excerpt, provenance) VALUES (?,?,?,NULL,?,1,?,'official_exam_solution')""",
                        (exam_id, n, (correct % 5) + 1, doc, "Answer differs"),
                    )
    return exam_ids


@pytest.fixture()
def learning_conn(conn):
    """A connection with two synthetic 30-question exams (see seed_learning_rows)."""
    seed_learning_rows(conn)
    return conn
