"""Practice mode queries: archived exam questions filtered by topic, difficulty, exam,
language and the user's own attempt history."""
from __future__ import annotations

import random
import sqlite3
from dataclasses import dataclass

from .questions import LoadedQuestion, load_question

DIFFICULTIES = ("easy", "medium", "hard", "unknown")


@dataclass
class PracticeFilters:
    chapter: str | None = None       # "4" matches every topic code in chapter 4
    section: str | None = None       # "4.2"
    difficulty: str | None = None    # easy / medium / hard / unknown
    exam_id: int | None = None
    language: str | None = None
    only_unanswered: bool = False    # never attempted (any mode)
    only_wrong: bool = False         # last attempt was wrong
    include_unparsed: bool = False   # parse_ok = 0 questions are skipped by default


def attempt_stats(conn: sqlite3.Connection) -> dict[int, dict]:
    """Per question: attempt count and the last attempt's result."""
    rows = conn.execute(
        """SELECT a.question_id, COUNT(*) OVER (PARTITION BY a.question_id) AS n, a.chosen_option, a.is_correct,
                  a.score, a.answered_at,
                  ROW_NUMBER() OVER (PARTITION BY a.question_id ORDER BY a.answered_at DESC, a.id DESC) AS rn
           FROM attempt a"""
    ).fetchall()
    out: dict[int, dict] = {}
    for r in rows:
        if r["rn"] != 1:
            continue
        ok = r["is_correct"]
        if r["chosen_option"] == 6:
            result = "dont_know"
        elif ok is None:
            result = "unscored"
        else:
            result = "correct" if ok else "wrong"
        out[r["question_id"]] = {"count": r["n"], "last_result": result, "last_score": r["score"],
                                 "last_answered_at": r["answered_at"]}
    return out


def _topic_match(q: LoadedQuestion, chapter: str | None, section: str | None) -> bool:
    codes = [t.code for t in q.topics]
    if chapter and not any(c == chapter or c.startswith(chapter + ".") for c in codes):
        return False
    if section and not any(c == section or c.startswith(section + ".") for c in codes):
        return False
    return True


def matching_questions(conn: sqlite3.Connection, f: PracticeFilters,
                       stats: dict[int, dict] | None = None) -> list[LoadedQuestion]:
    if f.difficulty and f.difficulty not in DIFFICULTIES:
        raise ValueError(f"difficulty must be one of {', '.join(DIFFICULTIES)}")
    stats = attempt_stats(conn) if stats is None else stats
    where, args = ["1 = 1"], []
    if not f.include_unparsed:
        where.append("q.parse_ok = 1")
    if f.exam_id is not None:
        where.append("q.exam_id = ?")
        args.append(f.exam_id)
    if f.language:
        where.append("q.language = ?")
        args.append(f.language)
    ids = [r[0] for r in conn.execute(
        f"""SELECT q.id FROM question q JOIN exam e ON e.id = q.exam_id WHERE {' AND '.join(where)}
            ORDER BY e.exam_date DESC, q.language, q.question_no""", args)]
    out: list[LoadedQuestion] = []
    for qid in ids:
        s = stats.get(qid)
        if f.only_unanswered and s is not None:
            continue
        if f.only_wrong and (s is None or s["last_result"] != "wrong"):
            continue
        q = load_question(conn, qid)
        if q is None or not _topic_match(q, f.chapter, f.section):
            continue
        if f.difficulty and q.difficulty != f.difficulty:
            continue
        out.append(q)
    return out


def summary(q: LoadedQuestion, s: dict | None) -> dict:
    stem = q.stem_text.strip().replace("\n", " ")
    return {
        "id": q.id, "exam": {"id": q.exam_id, "label": q.exam_label, "date": q.exam_date},
        "question_no": q.question_no, "problem_no": q.problem_no, "language": q.language,
        "stem_preview": stem[:200] + ("…" if len(stem) > 200 else ""),
        "parse_ok": q.parse_ok, "difficulty": q.difficulty, "has_answer": q.correct_option is not None,
        "topics": [vars(t) for t in q.topics],
        "attempts": s["count"] if s else 0,
        "last_result": s["last_result"] if s else None,
    }


def list_practice_questions(conn: sqlite3.Connection, chapter: str | None = None, section: str | None = None,
                            difficulty: str | None = None, exam_id: int | None = None,
                            language: str | None = None, only_unanswered: bool = False,
                            only_wrong: bool = False, limit: int = 50, offset: int = 0,
                            include_unparsed: bool = False) -> dict:
    """{"total", "limit", "offset", "items": [summary, ...]}"""
    stats = attempt_stats(conn)
    f = PracticeFilters(chapter, section, difficulty, exam_id, language, only_unanswered, only_wrong,
                        include_unparsed)
    qs = matching_questions(conn, f, stats)
    page = qs[offset:offset + limit]
    return {"total": len(qs), "limit": limit, "offset": offset,
            "items": [summary(q, stats.get(q.id)) for q in page]}


def next_question(conn: sqlite3.Connection, chapter: str | None = None, section: str | None = None,
                  difficulty: str | None = None, exam_id: int | None = None, language: str | None = None,
                  only_unanswered: bool = False, only_wrong: bool = False, include_unparsed: bool = False,
                  exclude: list[int] | None = None, rng: random.Random | None = None
                  ) -> tuple[LoadedQuestion | None, int]:
    """A random matching question and the number of matches.

    Preference: unseen or last-wrong questions with an agreed answer, then any unseen or
    last-wrong question, then anything matching. `exclude` (e.g. the question just shown)
    is skipped unless it is the only match.
    """
    rng = rng or random.Random()
    stats = attempt_stats(conn)
    f = PracticeFilters(chapter, section, difficulty, exam_id, language, only_unanswered, only_wrong,
                        include_unparsed)
    qs = matching_questions(conn, f, stats)
    if not qs:
        return None, 0
    skip = set(exclude or [])
    pool = [q for q in qs if q.id not in skip] or qs

    def fresh(q: LoadedQuestion) -> bool:
        s = stats.get(q.id)
        return s is None or s["last_result"] == "wrong"

    for tier in ([q for q in pool if fresh(q) and q.correct_option is not None],
                 [q for q in pool if fresh(q)], pool):
        if tier:
            return rng.choice(tier), len(qs)
    return None, len(qs)  # pragma: no cover - pool is never empty here
