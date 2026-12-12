"""Question loading shared by practice mode, the exam simulator and statistics.

Topic codes come from the `classification` table, which the Phase 2
classification work fills. Until it does, `topic_codes` falls back to
`topic_guess.guess_topics` (keyword rules) so filters and statistics still work;
guessed topics are reported with method "guess".
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from ..search.fts import official_answers


@dataclass
class QuestionTopic:
    code: str
    name_en: str
    method: str            # manual / rule / model / guess
    confidence: float | None = None


@dataclass
class LoadedQuestion:
    id: int
    exam_id: int
    exam_label: str
    exam_date: str
    question_no: int
    problem_no: int | None
    language: str
    problem_text: str
    stem_text: str
    options: list[dict]
    parse_ok: bool
    citation: dict
    official_answers: list[dict]
    correct_option: int | None      # agreed official answer, None if missing or disagreeing
    pct_correct: int | None         # share of students who answered correctly, when published
    difficulty: str                 # easy / medium / hard / unknown
    topics: list[QuestionTopic] = field(default_factory=list)

    def to_dict(self, reveal: bool = True) -> dict:
        """Serialise for the API. With reveal=False the answer and its sources are hidden."""
        d = {
            "id": self.id, "exam": {"id": self.exam_id, "label": self.exam_label, "date": self.exam_date},
            "question_no": self.question_no, "problem_no": self.problem_no, "language": self.language,
            "problem_text": self.problem_text, "stem_text": self.stem_text, "options": self.options,
            "parse_ok": self.parse_ok, "citation": self.citation, "difficulty": self.difficulty,
            "pct_correct": self.pct_correct if reveal else None,
            "topics": [vars(t) for t in self.topics],
            "has_answer": self.correct_option is not None,
        }
        if reveal:
            d["correct_option"] = self.correct_option
            d["official_answers"] = self.official_answers
        return d


def difficulty_from_pct(pct: int | None) -> str:
    """Difficulty from the published share of students answering correctly."""
    if pct is None:
        return "unknown"
    if pct >= 70:
        return "easy"
    if pct >= 40:
        return "medium"
    return "hard"


def agreed_option(answers: list[dict]) -> int | None:
    options = {a["option"] for a in answers}
    return next(iter(options)) if len(options) == 1 else None


def topic_codes(conn: sqlite3.Connection, question_id: int) -> list[QuestionTopic]:
    rows = conn.execute(
        """SELECT t.code, t.name_en, c.method, c.confidence FROM classification c
           JOIN topic t ON t.id = c.topic_id
           WHERE c.target_type = 'question' AND c.target_id = ?
           ORDER BY CASE c.role WHEN 'primary' THEN 0 ELSE 1 END, c.confidence DESC""",
        (question_id,),
    ).fetchall()
    if rows:
        return [QuestionTopic(r["code"], r["name_en"], r["method"], r["confidence"]) for r in rows]
    try:
        from .topic_guess import guess_topics
    except ImportError:  # pragma: no cover - fallback module not present
        return []
    return guess_topics(conn, question_id)


def load_question(conn: sqlite3.Connection, question_id: int) -> LoadedQuestion | None:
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
    pct = next((a["pct_correct"] for a in answers if a["pct_correct"] is not None), None)
    return LoadedQuestion(
        id=q["id"], exam_id=q["exam_id"], exam_label=q["exam_label"], exam_date=q["exam_date"],
        question_no=q["question_no"], problem_no=q["problem_no"], language=q["language"],
        problem_text=q["problem_text"], stem_text=q["stem_text"], options=options,
        parse_ok=bool(q["parse_ok"]),
        citation={"document_id": q["document_id"], "filename": q["original_filename"],
                  "page": q["page_start"], "page_end": q["page_end"]},
        official_answers=answers, correct_option=agreed_option(answers), pct_correct=pct,
        difficulty=difficulty_from_pct(pct), topics=topic_codes(conn, question_id),
    )
