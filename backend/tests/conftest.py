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
