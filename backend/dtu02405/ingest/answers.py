"""Extract official correct answers from DTU 02405 solution documents.

Three formats occur in the archive:

1. Short answer keys (``kort*.pdf``): a grid
   ``Spørgsmål 1 2 ... 15`` / ``Svar 3 4 ...`` (two blocks of 15).
2. Older Danish solutions (2003-2004, practice exams):
   ``Spørgsmål 7) 4 56%`` – question, correct option, share of students correct.
   The 2004 solutions say ``Korrekt svar er 4, procent korrekte var 93 %``.
3. Worked solutions 2016+ (mostly English): ``Problem N`` sections whose text
   contains phrases like "Answer 5 is correct", "option 2 is correct",
   "the correct answer is 3", "giving answer 4" or "mulighed 5 er korrekt".

The result maps a solution *label number* to an answer. Worked solutions number
their sections by question (30 sections for 30 questions) in every file checked,
but the importer still records the label so a mismatch can be reviewed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..textnorm import fix_pdf_artifacts


@dataclass
class ExtractedAnswer:
    label_no: int
    option: int
    pct_correct: int | None
    page: int
    excerpt: str


_OLD_STYLE = re.compile(r"^\s*Spørgsmål\s+(\d{1,2})\s*\)\s*([1-6])\b(?:\s+(\d{1,3})\s*%)?")
_SECTION = re.compile(r"^\s*(?:Problem|Opgave|Question|Spørgsmål)\s+(\d{1,2})\s*\)?\s*$")
_KORREKT = re.compile(r"Korrekt svar er\s+([1-6])(?:\s*,\s*procent korrekte var\s+(\d{1,3})\s*%)?", re.I)

# Ordered from most to least explicit; the first match inside a section wins.
_PHRASES = [
    re.compile(r"\banswer\s+([1-6])\s+is\s+(?:the\s+)?correct", re.I),
    re.compile(r"\boption\s+([1-6])\s+is\s+(?:the\s+)?correct", re.I),
    re.compile(r"\bcorrect\s+(?:answer|option)\s+is\s+(?:option\s+|answer\s+|number\s+)?([1-6])\b", re.I),
    re.compile(r"\bmulighed\s+([1-6])\s+er\s+(?:den\s+)?korrekt", re.I),
    re.compile(r"\bsvar(?:mulighed)?\s+([1-6])\s+er\s+(?:det\s+)?(?:korrekt|rigtig)", re.I),
    re.compile(r"\b(?:gives|giving|yields|is)\s+(?:answer|option)\s+([1-6])\b", re.I),
    re.compile(r"\b(?:is|gives|giving|yields)\s+the\s+([1-6])(?:st|nd|rd|th)\s+(?:option|answer)", re.I),
    re.compile(r"\b(?:answer|option)\s+([1-6])\s*\.\s*$", re.I | re.M),
]


def _lines_with_pages(pages: list[str]) -> list[tuple[str, int]]:
    return [
        (ln, n)
        for n, raw in enumerate(pages, start=1)
        for ln in fix_pdf_artifacts(raw).splitlines()
        if ln.strip()
    ]


def parse_answer_grid(pages: list[str]) -> list[ExtractedAnswer]:
    """Format 1: short answer key grids.

    Extractors emit the grid either row-wise ("Spørgsmål 1 2 3 ...") or one cell
    per line, so the grid is read as a token stream: the word "Spørgsmål", a run
    of question numbers, the word "Svar", then the same number of answers.
    """
    out: list[ExtractedAnswer] = []
    tokens: list[tuple[str, int]] = []
    for line, page in _lines_with_pages(pages):
        tokens.extend((tok, page) for tok in line.split())
    i = 0
    while i < len(tokens):
        if tokens[i][0] != "Spørgsmål":
            i += 1
            continue
        page = tokens[i][1]
        j = i + 1
        qs: list[int] = []
        while j < len(tokens) and tokens[j][0].isdigit():
            qs.append(int(tokens[j][0]))
            j += 1
        if len(qs) >= 3 and j < len(tokens) and tokens[j][0] == "Svar":
            ans = [t for t, _ in tokens[j + 1 : j + 1 + len(qs)]]
            if all(a in "123456" and len(a) == 1 for a in ans):
                for q, a in zip(qs, ans):
                    out.append(ExtractedAnswer(q, int(a), None, page, f"Spørgsmål {q}: Svar {a}"))
                i = j + 1 + len(qs)
                continue
        i = j
    return out


def parse_old_style(pages: list[str]) -> list[ExtractedAnswer]:
    """Format 2: 'Spørgsmål N) A P%' and 'Korrekt svar er A, procent korrekte var P %'."""
    out: list[ExtractedAnswer] = []
    current: int | None = None
    for line, page in _lines_with_pages(pages):
        if m := _OLD_STYLE.match(line):
            pct = int(m.group(3)) if m.group(3) else None
            out.append(ExtractedAnswer(int(m.group(1)), int(m.group(2)), pct, page, line.strip()))
            current = None
            continue
        if m := re.match(r"^\s*Spørgsmål\s+(\d{1,2})\s*\)", line):
            current = int(m.group(1))
        if current is not None and (m := _KORREKT.search(line)):
            pct = int(m.group(2)) if m.group(2) else None
            out.append(ExtractedAnswer(current, int(m.group(1)), pct, page, line.strip()))
            current = None
    return out


def parse_worked_solution(pages: list[str]) -> list[ExtractedAnswer]:
    """Format 3: sectioned worked solutions with an answer phrase per section."""
    sections: list[tuple[int, int, list[str]]] = []
    for line, page in _lines_with_pages(pages):
        if m := _SECTION.match(line):
            sections.append((int(m.group(1)), page, []))
        elif sections:
            sections[-1][2].append(line)
    out: list[ExtractedAnswer] = []
    for label, page, body in sections:
        text = "\n".join(body)
        for rx in _PHRASES:
            m = rx.search(text)
            if m:
                start = max(0, m.start() - 60)
                out.append(ExtractedAnswer(label, int(m.group(1)), None, page, text[start : m.end()].replace("\n", " ")))
                break
    return out


def extract_answers(pages: list[str]) -> list[ExtractedAnswer]:
    """Try every format and keep the one that yields the most answers.

    Duplicate labels keep their first occurrence (screen versions repeat pages).
    """
    candidates = [parse_answer_grid(pages), parse_old_style(pages), parse_worked_solution(pages)]
    best = max(candidates, key=len)
    seen: set[int] = set()
    unique: list[ExtractedAnswer] = []
    for a in best:
        if a.label_no not in seen:
            seen.add(a.label_no)
            unique.append(a)
    return sorted(unique, key=lambda a: a.label_no)
