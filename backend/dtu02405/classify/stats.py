"""Descriptive exam statistics over stored classifications.

Counts only. There are no significance tests, trend lines or predictions here:
years differ in how many exams and questions they have, and rule-based labels can
be wrong, so the numbers describe the library and nothing more.

A question that exists in both Danish and English (same exam, same question
number) is one exam question and is counted once.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict

NOTE = ("Descriptive counts of classified exam questions. Years have different numbers of exams and questions, "
        "and rule-based labels can be wrong, so differences between years are not evidence of a trend.")

PRACTICE_YEAR = "practice"
_YEAR = re.compile(r"^(\d{4})-\d{2}-\d{2}$")
LEVELS = ("section", "chapter")


def exam_year(exam_date: str) -> str | None:
    """'2020-12-17' -> '2020'; 'practice-1' -> None."""
    m = _YEAR.match(exam_date or "")
    return m.group(1) if m else None


def _topics(conn: sqlite3.Connection) -> dict[int, sqlite3.Row]:
    return {r["id"]: r for r in conn.execute("SELECT id, parent_id, level, code, name_en, name_da FROM topic")}


def _at_level(topics: dict[int, sqlite3.Row], topic_id: int, level: str) -> int:
    """Walk up from a topic to its ancestor at `level` (or the topic itself if it sits higher)."""
    order = {"chapter": 0, "section": 1, "problem_type": 2}
    tid = topic_id
    while tid in topics and order.get(topics[tid]["level"], 0) > order[level] and topics[tid]["parent_id"]:
        tid = topics[tid]["parent_id"]
    return tid


def _chosen(rows: list[sqlite3.Row]) -> sqlite3.Row | None:
    """Pick one primary classification among a question's language versions."""
    if not rows:
        return None
    manual = [r for r in rows if r["method"] == "manual" or r["reviewed"]]
    pool = manual or rows
    return sorted(pool, key=lambda r: (-(r["confidence"] or 0.0), r["question_id"]))[0]


def topic_frequency(conn: sqlite3.Connection, level: str = "section", include_review: bool = True,
                    include_practice: bool = False) -> dict:
    if level not in LEVELS:
        raise ValueError(f"level must be one of {LEVELS}")
    topics = _topics(conn)
    exams = conn.execute("SELECT id, exam_date, label, sitting FROM exam ORDER BY exam_date").fetchall()
    exam_info: dict[int, tuple[str, sqlite3.Row]] = {}
    for e in exams:
        year = exam_year(e["exam_date"])
        if year is None:
            if not include_practice:
                continue
            year = PRACTICE_YEAR
        exam_info[e["id"]] = (year, e)

    questions = conn.execute("SELECT id, exam_id, question_no FROM question").fetchall()
    groups: dict[tuple[int, int], list[int]] = defaultdict(list)
    for q in questions:
        if q["exam_id"] in exam_info:
            groups[(q["exam_id"], q["question_no"])].append(q["id"])

    primaries: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for r in conn.execute("""SELECT target_id AS question_id, topic_id, method, confidence, reviewed, needs_review
                             FROM classification WHERE target_type = 'question' AND role = 'primary'"""):
        primaries[r["question_id"]].append(r)
    run_review = {r["question_id"]: bool(r["needs_review"])
                  for r in conn.execute("SELECT question_id, needs_review FROM classification_run")}

    years = sorted({y for y, _ in exam_info.values()}, key=lambda y: (y == PRACTICE_YEAR, y))
    totals = dict.fromkeys(years, 0)
    unclassified = dict.fromkeys(years, 0)
    needs_review = dict.fromkeys(years, 0)
    counts: dict[int, dict[str, int]] = defaultdict(lambda: dict.fromkeys(years, 0))
    exams_with: dict[int, set[int]] = defaultdict(set)
    per_exam_questions: dict[int, int] = defaultdict(int)

    for (exam_id, _qno), qids in groups.items():
        year = exam_info[exam_id][0]
        totals[year] += 1
        per_exam_questions[exam_id] += 1
        chosen = _chosen([r for qid in qids for r in primaries.get(qid, [])])
        if chosen is None:
            unclassified[year] += 1
            continue
        is_manual = chosen["method"] == "manual" or bool(chosen["reviewed"])
        flagged = not is_manual and (bool(chosen["needs_review"]) or run_review.get(chosen["question_id"], False))
        if flagged:
            needs_review[year] += 1
            if not include_review:
                continue
        tid = _at_level(topics, chosen["topic_id"], level)
        counts[tid][year] += 1
        exams_with[tid].add(exam_id)

    all_classified = sum(sum(c.values()) for c in counts.values())
    out_topics = []
    for tid, c in counts.items():
        t = topics.get(tid)
        total = sum(c.values())
        out_topics.append({
            "code": t["code"] if t else str(tid),
            "name_en": t["name_en"] if t else None,
            "name_da": t["name_da"] if t else None,
            "counts": c,
            "total": total,
            "share": round(total / all_classified, 4) if all_classified else 0.0,
            "exams_with_topic": len(exams_with[tid]),
            "exam_count": len(exam_info),
        })
    out_topics.sort(key=lambda t: (-t["total"], t["code"]))
    return {
        "level": level,
        "years": years,
        "exams": [{"exam_date": e["exam_date"], "label": e["label"], "sitting": e["sitting"],
                   "questions": per_exam_questions.get(eid, 0)} for eid, (_y, e) in exam_info.items()],
        "topics": out_topics,
        "unclassified": unclassified,
        "needs_review": needs_review,
        "totals": totals,
        "note": NOTE,
    }


def review_queue(conn: sqlite3.Connection, limit: int = 100) -> list[dict]:
    rows = conn.execute(
        """SELECT q.id, e.exam_date, q.question_no, q.language, q.stem_text, r.confidence, r.review_reason,
                  (SELECT t.code FROM classification c JOIN topic t ON t.id = c.topic_id
                    WHERE c.target_type = 'question' AND c.target_id = q.id AND c.role = 'primary'
                    ORDER BY c.confidence DESC LIMIT 1) AS primary_code
           FROM classification_run r JOIN question q ON q.id = r.question_id JOIN exam e ON e.id = q.exam_id
           WHERE r.needs_review = 1
           ORDER BY r.confidence ASC, e.exam_date, q.question_no, q.language
           LIMIT ?""", (limit,)).fetchall()
    out = []
    for r in rows:
        stem = " ".join((r["stem_text"] or "").split())
        out.append({
            "question_id": r["id"], "exam_date": r["exam_date"], "question_no": r["question_no"],
            "language": r["language"], "primary": r["primary_code"], "confidence": r["confidence"],
            "review_reason": r["review_reason"], "stem_preview": stem[:160],
        })
    return out


def _evidence(raw: str | None) -> list[str]:
    try:
        return json.loads(raw) if raw else []
    except ValueError:
        return []


def question_classification(conn: sqlite3.Connection, question_id: int) -> dict | None:
    """Stored classification of one question, or None if the question does not exist."""
    if conn.execute("SELECT 1 FROM question WHERE id = ?", (question_id,)).fetchone() is None:
        return None
    rows = conn.execute(
        """SELECT c.role, c.method, c.confidence, c.reviewed, c.evidence, c.needs_review,
                  t.code, t.name_en, t.name_da, t.level
           FROM classification c JOIN topic t ON t.id = c.topic_id
           WHERE c.target_type = 'question' AND c.target_id = ?
           ORDER BY c.confidence DESC, t.code""", (question_id,)).fetchall()

    def topic(r: sqlite3.Row) -> dict:
        return {"code": r["code"], "name_en": r["name_en"], "name_da": r["name_da"], "method": r["method"],
                "reviewed": bool(r["reviewed"]), "confidence": r["confidence"], "evidence": _evidence(r["evidence"])}

    primary = next((r for r in rows if r["role"] == "primary"), None)
    ptype = next((r for r in rows if r["role"] == "problem_type"), None)
    tags = [{"kind": r["kind"], "code": r["code"], "name_en": r["name_en"], "name_da": r["name_da"],
             "note": r["note"], "method": r["method"], "confidence": r["confidence"],
             "evidence": _evidence(r["evidence"])}
            for r in conn.execute(
                """SELECT g.kind, g.code, g.name_en, g.name_da, g.note, qt.method, qt.confidence, qt.evidence
                   FROM question_tag qt JOIN tag g ON g.id = qt.tag_id WHERE qt.question_id = ?
                   ORDER BY g.kind, qt.confidence DESC, g.code""", (question_id,))]
    run = conn.execute("SELECT classifier_version, confidence, needs_review, review_reason FROM classification_run "
                       "WHERE question_id = ?", (question_id,)).fetchone()
    if run is not None:
        needs, reason = bool(run["needs_review"]), run["review_reason"]
    else:
        needs, reason = primary is None, None if primary else "not classified yet"
    manual = primary is not None and (primary["method"] == "manual" or bool(primary["reviewed"]))
    return {
        "question_id": question_id,
        "primary": topic(primary) if primary else None,
        "secondary": [topic(r) for r in rows if r["role"] == "secondary"],
        "problem_type": topic(ptype) if ptype else None,
        "tags": tags,
        "confidence": primary["confidence"] if primary else (run["confidence"] if run else None),
        "needs_review": False if manual else needs,
        "review_reason": reason,
        "evidence": _evidence(primary["evidence"]) if primary else [],
        "classifier_version": run["classifier_version"] if run else None,
    }


def tag_table(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute(
        """SELECT g.id, g.kind, g.code, g.name_en, g.name_da, g.note,
                  (SELECT COUNT(*) FROM question_tag qt WHERE qt.tag_id = g.id) AS questions
           FROM tag g ORDER BY g.kind, g.code""")]


def stats_table(data: dict) -> tuple[list[str], list[list]]:
    """Header and rows for a topic x year table (used by the CLI and CSV export)."""
    years = data["years"]
    header = ["code", "name", *years, "total"]
    rows: list[list] = [[t["code"], t["name_en"], *[t["counts"].get(y, 0) for y in years], t["total"]]
                        for t in data["topics"]]
    rows.append(["", "needs review (flagged)", *[data["needs_review"][y] for y in years],
                 sum(data["needs_review"].values())])
    rows.append(["", "unclassified", *[data["unclassified"][y] for y in years], sum(data["unclassified"].values())])
    rows.append(["", "questions", *[data["totals"][y] for y in years], sum(data["totals"].values())])
    return header, rows
