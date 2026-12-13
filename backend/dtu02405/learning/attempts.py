"""Record answered questions. Practice mode and the exam simulator both write here;
weakness tracking reads from here."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from .scoring import is_correct, score


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_attempt(conn: sqlite3.Connection, *, question_id: int, mode: str, chosen_option: int,
                   correct_option: int | None, hints_used: int = 0, time_ms: int | None = None,
                   exam_session_id: int | None = None, answered_at: str | None = None) -> dict:
    """Insert one attempt and return it with its score. Caller commits (or uses `with conn`)."""
    if mode not in ("practice", "exam"):
        raise ValueError(f"unknown mode {mode!r}")
    if not 1 <= chosen_option <= 6:
        raise ValueError("chosen_option must be 1..6")
    ok = is_correct(chosen_option, correct_option)
    pts = score(chosen_option, correct_option)
    ts = answered_at or now_iso()
    cur = conn.execute(
        """INSERT INTO attempt(question_id, mode, exam_session_id, chosen_option, correct_option, is_correct,
                               score, hints_used, time_ms, answered_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (question_id, mode, exam_session_id, chosen_option, correct_option,
         None if ok is None else int(ok), pts, hints_used, time_ms, ts),
    )
    return {"id": int(cur.lastrowid), "question_id": question_id, "mode": mode, "chosen_option": chosen_option,
            "correct_option": correct_option, "is_correct": ok, "score": pts, "hints_used": hints_used,
            "time_ms": time_ms, "answered_at": ts}
