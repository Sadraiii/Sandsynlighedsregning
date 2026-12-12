"""Official DTU material for one archive question: the question itself, its
answer-key/solution answers and the worked solution page(s), verbatim.

Shared by ``GET /questions/{id}`` and the solver (section E.official) so both
show exactly the same pages.
"""
from __future__ import annotations

import sqlite3

from ..search.fts import official_answers


def solution_pages(conn: sqlite3.Connection, answers: list[dict]) -> list[dict]:
    """Page text of each official worked solution cited in ``answers``.

    The answer phrase is often at the end of a section that started on the
    previous page boundary, so the cited page and the next one are returned.
    """
    pages: list[dict] = []
    seen: set[tuple[int, int]] = set()
    for a in answers:
        if a["provenance"] != "official_exam_solution":
            continue
        c = a["citation"]
        for page_no in (c["page"], c["page"] + 1):
            if (c["document_id"], page_no) in seen:
                continue
            row = conn.execute("SELECT text FROM page WHERE document_id = ? AND page_no = ?",
                               (c["document_id"], page_no)).fetchone()
            if row:
                seen.add((c["document_id"], page_no))
                pages.append({"document_id": c["document_id"], "filename": c["filename"],
                              "page": page_no, "text": row["text"]})
    return pages


def question_detail(conn: sqlite3.Connection, question_id: int) -> dict | None:
    """The archive question with options, official answers and solution pages; None if unknown."""
    q = conn.execute(
        """SELECT q.*, e.label AS exam_label, e.exam_date, d.original_filename
           FROM question q JOIN exam e ON e.id = q.exam_id JOIN source_document d ON d.id = q.document_id
           WHERE q.id = ?""",
        (question_id,),
    ).fetchone()
    if q is None:
        return None
    options = [dict(r) for r in conn.execute(
        "SELECT option_no, text FROM answer_option WHERE question_id = ? ORDER BY option_no", (question_id,))]
    answers = official_answers(conn, q["exam_id"], q["question_no"])
    return {
        "id": q["id"], "exam": {"id": q["exam_id"], "label": q["exam_label"], "date": q["exam_date"]},
        "question_no": q["question_no"], "problem_no": q["problem_no"], "language": q["language"],
        "problem_text": q["problem_text"], "stem_text": q["stem_text"], "options": options,
        "parse_ok": bool(q["parse_ok"]),
        "citation": {"document_id": q["document_id"], "filename": q["original_filename"],
                     "page": q["page_start"], "page_end": q["page_end"]},
        "official_answers": answers, "solution_pages": solution_pages(conn, answers),
    }
