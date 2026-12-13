"""Recognise DTU 02405 course files from their file names.

The course website uses stable naming (``eks17_12_20.pdf``, ``kort17_12_24.pdf``,
``pit4_2_9.pdf``, ``slide6.pdf`` ...). Files fetched by ``scripts/fetch_sources.ps1``
are saved as ``02405__<folder>__<name>``; that prefix is ignored here.
Unknown files are still imported, as kind ``other`` with the lowest priority.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

# Source priority from the project brief: lower number wins.
PRIORITY = {
    "website": 1,
    "course_intro": 2,
    "lecture": 3,
    "exercise": 4,
    "exam": 5,
    "pitman": 6,
    "external": 7,
}

# Lecture weeks of autumn 2026 -> Pitman sections (from the weekly newsletters).
WEEK_SECTIONS = {
    1: "1.1-1.6", 2: "2.1,2.2,2.5,App.1", 3: "3.1,3.2", 4: "3.3,3.4", 5: "3.5,3.6,4.1",
    6: "4.2,4.3,4.4", 7: "4.5,4.6", 8: "5.1,5.2", 9: "5.3,5.4", 10: "6.1,6.2",
    11: "6.3,6.4", 12: "6.5", 13: "review",
}

_MONTH_SITTING = {12: "december", 5: "may", 8: "august"}


@dataclass
class DocMeta:
    name: str
    category: str
    kind: str
    source_priority: int
    language: str | None = None
    academic_year: int | None = None
    exam_key: str | None = None        # ISO date or practice-N; links papers and solutions
    identifier: str | None = None
    pitman_ref: str | None = None
    week: int | None = None
    is_official: bool = True


def strip_prefix(filename: str) -> str:
    return re.sub(r"^\d{5}__(?:[^_]+(?:_[^_]+)*__)*", "", filename) if "__" in filename else filename


def _exam_date(d: str, m: str, y: str) -> date:
    year = int(y) + 2000 if len(y) == 2 else int(y)
    return date(year, int(m), int(d))


def exam_label(key: str) -> tuple[str, str]:
    """Human label and sitting for an exam key."""
    if key.startswith("practice-"):
        return f"Practice exam {key.split('-')[1]}", "practice"
    dt = date.fromisoformat(key)
    return f"{dt.day} {dt.strftime('%b')} {dt.year}", _MONTH_SITTING.get(dt.month, "other")


_EXAM = re.compile(r"^(eks|exam|losnu|losneks|losn|kort)(\d{1,2})_(\d{1,2})_(\d{2,4})(modfors)?\.pdf$", re.I)
_PIT = re.compile(r"^(trinvis|pitu|pitn|pitreu|pitre|pit)_?(\d+)_(\d+)(?:_(\d+))?\.pdf$", re.I)


def classify(filename: str) -> DocMeta:
    name = strip_prefix(filename)
    low = name.lower()

    if m := _EXAM.match(low):
        prefix, d, mo, y, annotated = m.groups()
        dt = _exam_date(d, mo, y)
        key = dt.isoformat()
        ident = f"Exam {dt.day}/{dt.month}/{dt.year}"
        if prefix in ("eks", "exam"):
            if annotated:
                return DocMeta(name, "Exam annotated for review lecture", "exam_annotated", PRIORITY["exam"],
                               "da", dt.year, key, ident)
            lang = "da" if prefix == "eks" else "en"
            return DocMeta(name, "Historical exam", "exam", PRIORITY["exam"], lang, dt.year, key, ident)
        if prefix == "kort":
            return DocMeta(name, "Exam answer key (short)", "answer_key", PRIORITY["exam"], None, dt.year, key,
                           ident + " answer key")
        return DocMeta(name, "Exam solution (worked)", "exam_solution", PRIORITY["exam"], None, dt.year, key,
                       ident + " solution")

    if low in ("prveks.pdf", "prveks1.pdf"):
        n = "1" if low == "prveks.pdf" else "2"
        return DocMeta(name, "Practice exam", "exam", PRIORITY["exam"], "da", None, f"practice-{n}",
                       f"Practice exam {n}")
    if low in ("losnprveks.pdf", "losnprveks1.pdf"):
        n = "1" if low == "losnprveks.pdf" else "2"
        return DocMeta(name, "Practice exam solution", "exam_solution", PRIORITY["exam"], None, None,
                       f"practice-{n}", f"Practice exam {n} solution")

    if m := _PIT.match(low):
        kind, *nums = m.groups()
        nums = [x for x in nums if x]
        ref = ("R." if kind.startswith("pitre") else "") + ".".join(nums)
        cat = "Exercise solution, step by step" if kind == "trinvis" else "Exercise solution"
        return DocMeta(name, cat, "exercise_solution", PRIORITY["exercise"], None, None, None,
                       f"Pitman {ref}", pitman_ref=ref)

    if m := re.match(r"^slide(\d+)(c1?|m)?\.pdf$", low):
        w = int(m.group(1))
        return DocMeta(name, "Lecture slides", "slides", PRIORITY["lecture"], None, None, None,
                       f"Lecture {w}", pitman_ref=WEEK_SECTIONS.get(w), week=w)
    if m := re.match(r"^uge(\d+)\.laesevejledning\.(html|pdf)$", low):
        w = int(m.group(1))
        return DocMeta(name, "Weekly newsletter", "newsletter", PRIORITY["lecture"], "da", None, None,
                       f"Week {w}", pitman_ref=WEEK_SECTIONS.get(w), week=w)
    if m := re.match(r"^multiple-(\d+)\.html$", low):
        w = int(m.group(1))
        return DocMeta(name, "Lecture quiz solutions", "quiz_solution", PRIORITY["lecture"], None, None, None,
                       f"Lecture {w} quiz", pitman_ref=WEEK_SECTIONS.get(w), week=w)
    if m := re.match(r"^lesson(\d+)\.pdf$", low):
        return DocMeta(name, "Weekly exam-style exercises", "lesson", PRIORITY["exercise"], "da", 2004, None,
                       f"Lesson {m.group(1)}")
    if m := re.match(r"^solles(\d+)\.pdf$", low):
        return DocMeta(name, "Weekly exam-style exercise solutions", "lesson_solution", PRIORITY["exercise"],
                       "da", 2004, None, f"Lesson {m.group(1)} solution")
    if low.startswith("velkomsttekst"):
        return DocMeta(name, "Course introduction", "course_intro", PRIORITY["course_intro"], "da", None, None,
                       "Course introduction")
    if low in ("index.html", "solutions.html"):
        return DocMeta(name, "Course website", "website", PRIORITY["website"], None, None, None, name)
    if low == "pensum.pdf":
        return DocMeta(name, "Syllabus", "syllabus", PRIORITY["website"], "da", None, None, "Syllabus")
    if "shortdic" in low:
        return DocMeta(name, "Glossary EN-DA", "glossary", PRIORITY["lecture"], None, None, None, "Glossary")
    if "fordelinger02402" in low:
        # Secondary: 02402 parameterises exponential/gamma by the mean, Pitman by the rate.
        return DocMeta(name, "Distribution sheet (02402, other parameterisation)", "distribution_sheet",
                       PRIORITY["external"], "da", None, None, "02402 distribution sheet")
    if low == "pitman.pdf":
        return DocMeta(name, "Compiled exercise solutions (2006)", "exercise_solution", PRIORITY["exercise"],
                       None, 2006, None, "Compiled Pitman solutions")
    if low.startswith("hjemmeopgave"):
        return DocMeta(name, "Home assignment", "exercise", PRIORITY["exercise"], "da", None, None, name)
    if low == "opgaveloesning":
        return DocMeta(name, "Problem-solving notes", "notes", PRIORITY["lecture"], "da", None, None, name)
    return DocMeta(name, "Other", "other", PRIORITY["external"], None, None, None, name, is_official=False)
