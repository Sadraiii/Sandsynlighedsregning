"""Split DTU 02405 multiple-choice exam papers into questions and options.

The exam PDFs (2003-2025) share one layout:

* ``Opgave N`` introduces a problem (shared context, may hold several questions).
* ``Spørgsmål M`` introduces a question; M runs 1..30 across the paper and can
  differ from N (problem 20 holds question 22 in the 2025 paper).
* Answer options are lines ``k 2`` / ``k □`` (k = 1..6, the box glyph is
  extracted as "2" by most PDF text extractors), followed by the option text.
  Option 6 is always "Ved ikke" (don't know).

English papers use ``Problem N`` / ``Question M`` with the same structure.
The parser works on per-page text so every question keeps its original page
numbers for citations.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..textnorm import fix_pdf_artifacts

_PROBLEM = re.compile(r"^\s*(?:Opgave|Problem)\s+(\d{1,2})\s*$")
_QUESTION = re.compile(r"^\s*(?:Spørgsmål|Question)\s+(\d{1,2})\s*$")
# An option marker: the option number, then the check-box glyph (often "2"), alone on a line.
_OPTION = re.compile(r"^\s*([1-6])\s*(?:2|□|☐|❒|□)\s*$")
# Option marker followed by text on the same line (seen in some older papers).
_OPTION_INLINE = re.compile(r"^\s*([1-6])\s*(?:2|□|☐|□)\s+(\S.*)$")
_FOOTER = re.compile(r"^\s*(?:Fortsæt på side|Continue on page|Slut på opgavesættet|End of exam).*$", re.I)
_PAGE_NO = re.compile(r"^\s*\d{1,2}\s*$")


@dataclass
class ParsedOption:
    number: int
    text: str


@dataclass
class ParsedQuestion:
    question_no: int
    problem_no: int | None
    problem_text: str
    stem_text: str
    options: list[ParsedOption] = field(default_factory=list)
    page_start: int = 0
    page_end: int = 0


@dataclass
class _Line:
    text: str
    page: int


def _page_lines(raw: str) -> list[str]:
    """Non-empty lines of one page without the running footer and page number.

    Page furniture is removed here, positionally, because bare numbers are also
    legitimate content (stacked fractions such as "8" over "15" in an option).
    """
    lines = [ln.rstrip() for ln in fix_pdf_artifacts(raw).splitlines() if ln.strip()]
    # Trailing page number(s), e.g. "... Fortsæt på side\n3\n2" ends a page.
    for i, ln in enumerate(lines):
        if _FOOTER.match(ln):
            lines = lines[:i]
            break
    else:
        while lines and _PAGE_NO.match(lines[-1]):
            lines.pop()
    return lines


def _lines(pages: list[str]) -> list[_Line]:
    return [_Line(ln, page_no) for page_no, raw in enumerate(pages, start=1) for ln in _page_lines(raw)]


def _clean(parts: list[str]) -> str:
    return "\n".join(parts).strip()


_STACKED = re.compile(r"(\d+)\n(\d+)")


def _stacked_fraction(text: str) -> str:
    """An option that is only "8" over "15" (a typeset fraction) becomes "8/15"."""
    m = _STACKED.fullmatch(text)
    return f"{m.group(1)}/{m.group(2)}" if m else text


def split_exam(pages: list[str]) -> list[ParsedQuestion]:
    """Return the questions of one exam paper, in order.

    ``pages`` holds the extracted text of each page (index 0 = page 1).
    Pages before the first problem (the cover page with instructions) are ignored.
    """
    lines = _lines(pages)
    questions: list[ParsedQuestion] = []
    problem_no: int | None = None
    problem_buf: list[str] = []
    current: ParsedQuestion | None = None
    stem_buf: list[str] = []
    option_no: int | None = None
    option_buf: list[str] = []

    def close_option() -> None:
        nonlocal option_no, option_buf
        if current is not None and option_no is not None:
            current.options.append(ParsedOption(option_no, _stacked_fraction(_clean(option_buf))))
        option_no, option_buf = None, []

    def close_question() -> None:
        nonlocal current, stem_buf
        close_option()
        if current is not None:
            current.stem_text = _clean(stem_buf)
            questions.append(current)
        current, stem_buf = None, []

    for line in lines:
        text = line.text
        if m := _PROBLEM.match(text):
            close_question()
            problem_no = int(m.group(1))
            problem_buf = []
            continue
        if m := _QUESTION.match(text):
            close_question()
            current = ParsedQuestion(
                question_no=int(m.group(1)),
                problem_no=problem_no,
                problem_text=_clean(problem_buf),
                stem_text="",
                page_start=line.page,
                page_end=line.page,
            )
            continue
        if current is None:
            if problem_no is not None:
                problem_buf.append(text)
            continue
        current.page_end = line.page
        # Options must appear in order 1, 2, 3, ...; a marker-like line with any
        # other number is part of the text (e.g. a stacked fraction "1 2").
        expected_next = (option_no or len(current.options)) + 1
        if (m := _OPTION.match(text)) and int(m.group(1)) == expected_next:
            close_option()
            option_no = int(m.group(1))
            continue
        if (m := _OPTION_INLINE.match(text)) and int(m.group(1)) == expected_next:
            close_option()
            option_no = int(m.group(1))
            option_buf = [m.group(2)]
            continue
        if option_no is not None:
            option_buf.append(text)
        else:
            stem_buf.append(text)
    close_question()
    return questions


def validate(questions: list[ParsedQuestion], expected: int = 30) -> list[str]:
    """Human-readable problems with a parse, for the indexing report."""
    issues: list[str] = []
    numbers = [q.question_no for q in questions]
    if len(questions) != expected:
        issues.append(f"found {len(questions)} questions, expected {expected}")
    if numbers != sorted(numbers) or len(set(numbers)) != len(numbers):
        issues.append("question numbers are not strictly increasing")
    for q in questions:
        opts = [o.number for o in q.options]
        if opts != list(range(1, len(opts) + 1)) or len(opts) < 5:
            issues.append(f"question {q.question_no}: options parsed as {opts}")
        if not q.stem_text and not q.problem_text:
            issues.append(f"question {q.question_no}: empty question text")
        if any(not o.text for o in q.options):
            issues.append(f"question {q.question_no}: an option has no extractable text")
    return issues
