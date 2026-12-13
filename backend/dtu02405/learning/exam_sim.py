"""Exam simulator: a timed 30-question session scored like the real DTU 02405 exam.

Sources:
- ``exam:<id>``: a real past paper, all its questions in one language, in order.
- ``mixed``: about 30 questions sampled across past papers. Questions of one
  problem (Opgave) stay together and in order, topics are spread round-robin,
  and unparsed questions or questions without an agreed official answer are
  only used when there is nothing else.

While a session runs, questions are served without their answers. Time is
kept server-side: the deadline is ``started_at + duration_s``; answers are
accepted until ``deadline + GRACE_S`` (network/clock slack) and any access after
that finishes the session. Finishing writes one ``attempt`` row per question
(mode "exam"); unanswered questions count as "ved ikke".
"""
from __future__ import annotations

import json
import random
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from .attempts import record_attempt
from .questions import LoadedQuestion, load_question
from .scoring import CORRECT_POINTS, DONT_KNOW, EXAM_QUESTIONS, score

DEFAULT_DURATION_S = 4 * 3600
GRACE_S = 30
MAX_DURATION_S = 12 * 3600


class SessionNotFound(LookupError):
    pass


class SessionClosed(Exception):
    """The session is finished (or its time has run out): no more answers."""


class SessionRunning(Exception):
    """Results are only available once the session is finished."""


def _now(now: datetime | None) -> datetime:
    return now if now is not None else datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- selection

def _exam_questions(conn: sqlite3.Connection, exam_id: int, language: str | None) -> tuple[list[int], str]:
    if conn.execute("SELECT 1 FROM exam WHERE id = ?", (exam_id,)).fetchone() is None:
        raise ValueError(f"exam {exam_id} not found")
    if language is None:
        row = conn.execute(
            """SELECT language FROM question WHERE exam_id = ? GROUP BY language
               ORDER BY COUNT(*) DESC, CASE language WHEN 'da' THEN 0 ELSE 1 END LIMIT 1""", (exam_id,)).fetchone()
        if row is None:
            raise ValueError(f"exam {exam_id} has no questions")
        language = str(row["language"])
    ids = [int(r["id"]) for r in conn.execute(
        "SELECT id FROM question WHERE exam_id = ? AND language = ? ORDER BY question_no", (exam_id, language))]
    if not ids:
        raise ValueError(f"exam {exam_id} has no questions in language {language!r}")
    return ids, language


def _matches_chapters(codes: list[str], chapters: list[str] | None) -> bool:
    if not chapters:
        return True
    return any(c == ch or c.startswith(ch + ".") for c in codes for ch in chapters)


def _mixed_questions(conn: sqlite3.Connection, language: str | None, seed: int | None,
                     chapters: list[str] | None, count: int = EXAM_QUESTIONS) -> list[int]:
    language = language or "da"
    rows = conn.execute(
        """SELECT q.id, q.exam_id, q.question_no, q.problem_no, q.parse_ok, e.exam_date
           FROM question q JOIN exam e ON e.id = q.exam_id
           WHERE q.language = ? ORDER BY e.exam_date, q.question_no""", (language,)).fetchall()
    if not rows:
        raise ValueError(f"no questions in language {language!r}")
    # Group by problem (Opgave); questions without a problem number stand alone.
    groups: dict[tuple, list[sqlite3.Row]] = defaultdict(list)
    for r in rows:
        key = (r["exam_id"], r["problem_no"]) if r["problem_no"] is not None else (r["exam_id"], "q", r["question_no"])
        groups[key].append(r)

    good: dict[str, list[list[sqlite3.Row]]] = defaultdict(list)    # topic -> groups
    fallback: list[list[sqlite3.Row]] = []
    for members in groups.values():
        loaded = [load_question(conn, int(m["id"])) for m in members]
        codes = [t.code for lq in loaded if lq for t in lq.topics]
        if not _matches_chapters(codes, chapters):
            continue
        ok = all(lq is not None and lq.parse_ok and lq.correct_option is not None for lq in loaded)
        primary = next((lq.topics[0].code for lq in loaded if lq and lq.topics), "unknown")
        if ok:
            good[primary].append(members)
        else:
            fallback.append(members)
    if not good and not fallback:
        raise ValueError("no questions match the chosen chapters")

    rng = random.Random(seed)
    buckets = []
    for topic in sorted(good):
        lst = good[topic]
        rng.shuffle(lst)
        buckets.append(lst)
    rng.shuffle(buckets)
    rng.shuffle(fallback)

    chosen: list[list[sqlite3.Row]] = []
    remaining = count
    # Round-robin over topics, taking a group only if it still fits.
    while remaining > 0 and any(buckets):
        progressed = False
        for b in buckets:
            if remaining <= 0:
                break
            idx = next((i for i, g in enumerate(b) if len(g) <= remaining), None)
            if idx is None:
                b.clear()
                continue
            g = b.pop(idx)
            chosen.append(g)
            remaining -= len(g)
            progressed = True
        if not progressed:
            break
    for g in fallback:
        if remaining <= 0:
            break
        if len(g) <= remaining:
            chosen.append(g)
            remaining -= len(g)
    flat = [m for g in chosen for m in g]
    flat.sort(key=lambda r: (r["exam_date"], r["question_no"]))
    return [int(r["id"]) for r in flat]


def start_session(conn: sqlite3.Connection, source: str, language: str | None = None,
                  duration_s: int = DEFAULT_DURATION_S, seed: int | None = None,
                  chapters: list[str] | None = None, now: datetime | None = None) -> dict:
    if not 60 <= duration_s <= MAX_DURATION_S:
        raise ValueError("duration must be between 1 minute and 12 hours")
    if source == "mixed":
        if seed is None:
            seed = random.randrange(1 << 30)
        ids = _mixed_questions(conn, language, seed, chapters)
        language = language or "da"
        label = "Mixed exam"
    elif source.startswith("exam:"):
        try:
            exam_id = int(source.split(":", 1)[1])
        except ValueError:
            raise ValueError(f"bad source {source!r}") from None
        ids, language = _exam_questions(conn, exam_id, language)
        exam = conn.execute("SELECT label FROM exam WHERE id = ?", (exam_id,)).fetchone()
        label = f"Exam {exam['label']}"
    else:
        raise ValueError(f"unknown source {source!r}; use 'exam:<id>' or 'mixed'")
    if not ids:
        raise ValueError("no questions available")
    settings = {"seed": seed, "chapters": chapters, "label": label}
    with conn:
        sid = int(conn.execute(
            "INSERT INTO exam_session(source, language, duration_s, started_at, settings_json) VALUES (?,?,?,?,?)",
            (source, language, duration_s, _iso(_now(now)), json.dumps(settings))).lastrowid)
        conn.executemany(
            "INSERT INTO exam_session_question(session_id, position, question_id) VALUES (?,?,?)",
            [(sid, i, qid) for i, qid in enumerate(ids, start=1)])
    return get_session(conn, sid, now=now)


# ---------------------------------------------------------------- session access

def _row(conn: sqlite3.Connection, session_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM exam_session WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise SessionNotFound(f"exam session {session_id} not found")
    return row


def _deadline(row: sqlite3.Row) -> datetime:
    return _parse(row["started_at"]) + timedelta(seconds=int(row["duration_s"]))


def _expire(conn: sqlite3.Connection, row: sqlite3.Row, now: datetime | None) -> sqlite3.Row:
    """Finish the session if its time (plus grace) has run out."""
    if row["finished_at"] is None and _now(now) > _deadline(row) + timedelta(seconds=GRACE_S):
        _finish(conn, row, finished_at=_deadline(row))
        return _row(conn, int(row["id"]))
    return row


def _settings(row: sqlite3.Row) -> dict:
    try:
        return json.loads(row["settings_json"] or "{}")
    except json.JSONDecodeError:
        return {}


def _summary(conn: sqlite3.Connection, row: sqlite3.Row, now: datetime | None) -> dict:
    deadline = _deadline(row)
    finished = row["finished_at"] is not None
    remaining = 0 if finished else max(0, int((deadline - _now(now)).total_seconds()))
    counts = conn.execute(
        """SELECT COUNT(*) AS n, SUM(chosen_option IS NOT NULL) AS answered, SUM(flagged) AS flagged
           FROM exam_session_question WHERE session_id = ?""", (row["id"],)).fetchone()
    return {
        "id": int(row["id"]), "source": row["source"], "label": _settings(row).get("label") or row["source"],
        "language": row["language"], "duration_s": int(row["duration_s"]), "started_at": row["started_at"],
        "deadline": _iso(deadline), "finished_at": row["finished_at"],
        "status": "finished" if finished else "running", "remaining_s": remaining,
        "server_time": _iso(_now(now)), "score": row["score"], "max_score": row["max_score"],
        "question_count": int(counts["n"] or 0), "answered_count": int(counts["answered"] or 0),
        "flagged_count": int(counts["flagged"] or 0),
    }


def _session_questions(conn: sqlite3.Connection, session_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT position, question_id, chosen_option, flagged, answered_at FROM exam_session_question
           WHERE session_id = ? ORDER BY position""", (session_id,)).fetchall()


def get_session(conn: sqlite3.Connection, session_id: int, now: datetime | None = None) -> dict:
    row = _expire(conn, _row(conn, session_id), now)
    out = _summary(conn, row, now)
    reveal = out["status"] == "finished"
    questions = []
    for sq in _session_questions(conn, session_id):
        lq = load_question(conn, int(sq["question_id"]))
        questions.append({
            "position": int(sq["position"]), "question_id": int(sq["question_id"]),
            "chosen_option": sq["chosen_option"], "flagged": bool(sq["flagged"]), "answered_at": sq["answered_at"],
            "question": lq.to_dict(reveal=reveal) if lq else None,
        })
    out["questions"] = questions
    return out


def list_sessions(conn: sqlite3.Connection, now: datetime | None = None) -> list[dict]:
    out = []
    for r in conn.execute("SELECT * FROM exam_session ORDER BY started_at DESC, id DESC").fetchall():
        out.append(_summary(conn, _expire(conn, r, now), now))
    return out


def answer(conn: sqlite3.Connection, session_id: int, position: int, chosen_option: int | None,
           flagged: bool = False, now: datetime | None = None) -> dict:
    row = _expire(conn, _row(conn, session_id), now)
    if row["finished_at"] is not None:
        raise SessionClosed("the exam is finished; answers can no longer be changed")
    if chosen_option is not None and not 1 <= chosen_option <= DONT_KNOW:
        raise ValueError("chosen_option must be 1..6 or null")
    with conn:
        cur = conn.execute(
            """UPDATE exam_session_question SET chosen_option = ?, flagged = ?, answered_at = ?
               WHERE session_id = ? AND position = ?""",
            (chosen_option, int(bool(flagged)), _iso(_now(now)) if chosen_option is not None else None,
             session_id, position))
    if cur.rowcount == 0:
        raise SessionNotFound(f"position {position} not in session {session_id}")
    summary = _summary(conn, row, now)
    summary["saved"] = {"position": position, "chosen_option": chosen_option, "flagged": bool(flagged)}
    return summary


# ---------------------------------------------------------------- finishing and results

def _finish(conn: sqlite3.Connection, row: sqlite3.Row, finished_at: datetime) -> None:
    sid = int(row["id"])
    with conn:
        # Claim the session first so a concurrent finish cannot write attempts twice.
        cur = conn.execute("UPDATE exam_session SET finished_at = ? WHERE id = ? AND finished_at IS NULL",
                           (_iso(finished_at), sid))
        if cur.rowcount == 0:
            return
        total = 0
        sqs = _session_questions(conn, sid)
        for sq in sqs:
            lq = load_question(conn, int(sq["question_id"]))
            correct = lq.correct_option if lq else None
            chosen = sq["chosen_option"] if sq["chosen_option"] is not None else DONT_KNOW
            a = record_attempt(conn, question_id=int(sq["question_id"]), mode="exam", chosen_option=chosen,
                               correct_option=correct, exam_session_id=sid,
                               answered_at=sq["answered_at"] or _iso(finished_at))
            total += a["score"]
        conn.execute("UPDATE exam_session SET score = ?, max_score = ? WHERE id = ?",
                     (total, CORRECT_POINTS * len(sqs), sid))


def finish(conn: sqlite3.Connection, session_id: int, now: datetime | None = None) -> dict:
    """Finish the session (idempotent) and return its results."""
    row = _row(conn, session_id)
    if row["finished_at"] is None:
        deadline = _deadline(row)
        _finish(conn, row, finished_at=min(_now(now), deadline))
    return results(conn, session_id, now=now)


def _solution_pages(conn: sqlite3.Connection, lq: LoadedQuestion) -> list[dict]:
    pages = []
    seen = set()
    for a in lq.official_answers:
        if a["provenance"] != "official_exam_solution":
            continue
        c = a["citation"]
        for page_no in (c["page"], c["page"] + 1):
            if (c["document_id"], page_no) in seen:
                continue
            seen.add((c["document_id"], page_no))
            r = conn.execute("SELECT text FROM page WHERE document_id = ? AND page_no = ?",
                             (c["document_id"], page_no)).fetchone()
            if r:
                pages.append({"document_id": c["document_id"], "filename": c["filename"], "page": page_no,
                              "text": r["text"], "official": True})
    return pages


def _hints(conn: sqlite3.Connection, lq: LoadedQuestion) -> list[dict]:
    try:
        from .hints import build_hints
    except ImportError:
        return []
    try:
        hints = build_hints(conn, lq)
    except Exception:  # noqa: BLE001 - hints are optional; results must still load
        return []
    return [{**h, "generated": bool(h.get("generated", True))} for h in hints]


def _outcome(chosen: int | None, correct: int | None) -> str:
    if correct is None:
        return "unscored"
    if chosen is None or chosen == DONT_KNOW:
        return "ved_ikke"
    return "correct" if chosen == correct else "wrong"


def results(conn: sqlite3.Connection, session_id: int, now: datetime | None = None) -> dict:
    row = _expire(conn, _row(conn, session_id), now)
    if row["finished_at"] is None:
        raise SessionRunning("results are available once the exam is finished")
    summary = _summary(conn, row, now)
    counts = {"correct": 0, "wrong": 0, "ved_ikke": 0, "unscored": 0}
    topics: dict[str, dict] = {}
    cohort_pct: list[int] = []
    cohort_correct = 0
    questions = []
    for sq in _session_questions(conn, session_id):
        lq = load_question(conn, int(sq["question_id"]))
        if lq is None:
            continue
        chosen = sq["chosen_option"]
        correct = lq.correct_option
        outcome = _outcome(chosen, correct)
        pts = score(chosen, correct)
        counts[outcome] += 1
        t = lq.topics[0] if lq.topics else None
        code = t.code if t else "unknown"
        tb = topics.setdefault(code, {"code": code, "name_en": t.name_en if t else "Unclassified",
                                      "method": t.method if t else None, "questions": 0, "correct": 0,
                                      "wrong": 0, "ved_ikke": 0, "unscored": 0, "points": 0, "max_points": 0})
        tb["questions"] += 1
        tb[outcome] += 1
        tb["points"] += pts
        if correct is not None:
            tb["max_points"] += CORRECT_POINTS
        if lq.pct_correct is not None and correct is not None:
            cohort_pct.append(lq.pct_correct)
            cohort_correct += outcome == "correct"
        questions.append({
            "position": int(sq["position"]), "question_id": lq.id, "question": lq.to_dict(reveal=True),
            "chosen_option": chosen, "effective_option": chosen if chosen is not None else DONT_KNOW,
            "correct_option": correct, "outcome": outcome, "points": pts, "flagged": bool(sq["flagged"]),
            "pct_correct": lq.pct_correct,
            "official_answers": [{**a, "official": True} for a in lq.official_answers],
            "solution_pages": _solution_pages(conn, lq),
            "hints": _hints(conn, lq),
        })
    started = _parse(row["started_at"])
    used = int((_parse(row["finished_at"]) - started).total_seconds())
    scorable = sum(1 for q in questions if q["correct_option"] is not None)
    n_cohort = len(cohort_pct)
    return {
        **summary,
        "score": row["score"], "max_score": row["max_score"],
        "scorable_max": scorable * CORRECT_POINTS,
        "counts": counts,
        "time_used_s": max(0, min(used, int(row["duration_s"]))),
        "topics": sorted(topics.values(), key=lambda x: x["code"]),
        "cohort": {
            "questions_with_stats": n_cohort,
            "your_pct_correct": round(100 * cohort_correct / n_cohort) if n_cohort else None,
            "cohort_pct_correct": round(sum(cohort_pct) / n_cohort) if n_cohort else None,
            "note": "pct_correct is the published share of students who answered each question correctly.",
        },
        "questions": questions,
    }


# ---------------------------------------------------------------- sources

def list_sources(conn: sqlite3.Connection) -> dict:
    exams = []
    for r in conn.execute(
            """SELECT e.id, e.label, e.exam_date, q.language, COUNT(*) AS questions,
                      SUM(q.parse_ok = 0) AS unparsed
               FROM exam e JOIN question q ON q.exam_id = e.id
               GROUP BY e.id, q.language ORDER BY e.exam_date DESC, q.language"""):
        agreed = conn.execute(
            """SELECT COUNT(*) FROM (SELECT a.question_no FROM official_answer a
                   JOIN question q ON q.exam_id = a.exam_id AND q.question_no = a.question_no AND q.language = ?
                   WHERE a.exam_id = ? GROUP BY a.question_no HAVING COUNT(DISTINCT a.option_no) = 1)""",
            (r["language"], r["id"])).fetchone()[0]
        exams.append({
            "source": f"exam:{r['id']}", "exam_id": int(r["id"]), "label": r["label"], "date": r["exam_date"],
            "language": r["language"], "questions": int(r["questions"]), "with_answer": int(agreed),
            "full_answer_key": int(agreed) == int(r["questions"]), "unparsed": int(r["unparsed"] or 0),
        })
    langs = conn.execute("SELECT language, COUNT(*) AS n FROM question GROUP BY language ORDER BY n DESC").fetchall()
    return {
        "exams": exams,
        "mixed": {"source": "mixed", "label": "Mixed exam (30 questions across past papers)",
                  "languages": [{"language": x["language"], "questions": int(x["n"])} for x in langs]},
    }
