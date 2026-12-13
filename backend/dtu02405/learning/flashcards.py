"""Flashcards with SM-2 style spaced repetition, stored in the local SQLite database.

Seed cards come from `seed/flashcards.json` (source = 'seed'); the user can add
their own (source = 'user'). Review state lives in `flashcard_review`, one row per
card that has been reviewed at least once; a card without a row is "new".

Grades: 0 = again, 1 = hard, 2 = good, 3 = easy.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from importlib import resources
from typing import Any

DECKS = ("definition", "formula", "distribution", "recognition")
GRADES = {0: "again", 1: "hard", 2: "good", 3: "easy"}

MIN_EASE = 1.3
DEFAULT_EASE = 2.5
MAX_INTERVAL_DAYS = 365.0
AGAIN_DELAY = timedelta(minutes=10)
LEARNED_MIN_REPS = 1  # a card counts as learned once its last grade was not "again"

_seeded_paths: set[str] = set()


# ---------------------------------------------------------------------------
# Time helpers (UTC ISO 8601, seconds precision, "+00:00" suffix).
# ---------------------------------------------------------------------------

def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


# ---------------------------------------------------------------------------
# Seeding
# ---------------------------------------------------------------------------

def load_seed() -> list[dict[str, str]]:
    data = json.loads(resources.files("dtu02405.seed").joinpath("flashcards.json").read_text(encoding="utf-8"))
    return list(data["cards"])


def _db_path(conn: sqlite3.Connection) -> str:
    row = conn.execute("PRAGMA database_list").fetchone()
    return str(row[2]) if row and row[2] else ""


def ensure_seeded(conn: sqlite3.Connection, force: bool = False) -> int:
    """Upsert the seed cards by slug. Keeps review state, refreshes the text of
    existing seed cards and removes seed cards no longer in the seed file.
    Returns the number of cards inserted. Cheap to call repeatedly."""
    path = _db_path(conn)
    cards = load_seed()
    if not force and path and path in _seeded_paths:
        n = conn.execute("SELECT COUNT(*) FROM flashcard WHERE source = 'seed'").fetchone()[0]
        if n == len(cards):
            return 0
    existing = {r[0] for r in conn.execute("SELECT slug FROM flashcard")}
    inserted = 0
    with conn:
        for c in cards:
            if c["slug"] not in existing:
                inserted += 1
            conn.execute(
                """INSERT INTO flashcard(slug, deck, topic_code, front, back, reference, source)
                   VALUES (?,?,?,?,?,?,'seed')
                   ON CONFLICT(slug) DO UPDATE SET deck = excluded.deck, topic_code = excluded.topic_code,
                       front = excluded.front, back = excluded.back, reference = excluded.reference
                   WHERE flashcard.source = 'seed' AND (flashcard.deck IS NOT excluded.deck
                       OR flashcard.topic_code IS NOT excluded.topic_code OR flashcard.front IS NOT excluded.front
                       OR flashcard.back IS NOT excluded.back OR flashcard.reference IS NOT excluded.reference)""",
                (c["slug"], c["deck"], c["topic_code"], c["front"], c["back"], c.get("reference")),
            )
        slugs = [c["slug"] for c in cards]
        placeholders = ",".join("?" * len(slugs))
        conn.execute(f"DELETE FROM flashcard WHERE source = 'seed' AND slug NOT IN ({placeholders})", slugs)
    if path:
        _seeded_paths.add(path)
    return inserted


# ---------------------------------------------------------------------------
# Scheduling (pure)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ReviewState:
    ease: float = DEFAULT_EASE
    interval_days: float = 0.0
    reps: int = 0
    lapses: int = 0


@dataclass(frozen=True)
class ScheduleResult:
    state: ReviewState
    due_at: datetime


def schedule(state: ReviewState | None, grade: int, now: datetime) -> ScheduleResult:
    """SM-2 variant with four buttons. `reps` counts consecutive successful reviews.

    - again: reps reset, ease −0.20, due again in 10 minutes (a lapse if the card had been learned)
    - hard:  ease −0.15, interval 1 day for a fresh card, else interval × 1.2
    - good:  1 day, then 3 days, then interval × ease
    - easy:  ease +0.15, 4 days for a fresh card, else interval × ease × 1.3
    Intervals never shrink for a successful grade except "hard", and are capped at a year.
    """
    if grade not in GRADES:
        raise ValueError(f"grade must be 0..3, got {grade}")
    s = state or ReviewState()
    ease, interval, reps, lapses = s.ease, s.interval_days, s.reps, s.lapses
    if grade == 0:
        if reps > 0:
            lapses += 1
        ease = max(MIN_EASE, ease - 0.20)
        new = ReviewState(ease=round(ease, 3), interval_days=0.0, reps=0, lapses=lapses)
        return ScheduleResult(new, now + AGAIN_DELAY)
    if grade == 1:
        ease = max(MIN_EASE, ease - 0.15)
        interval = 1.0 if reps == 0 else max(1.0, interval * 1.2)
    elif grade == 2:
        if reps == 0:
            interval = 1.0
        elif reps == 1:
            interval = max(3.0, interval + 1.0)
        else:
            interval = max(interval + 1.0, interval * ease)
    else:
        ease = ease + 0.15
        interval = 4.0 if reps == 0 else max(interval + 2.0, interval * ease * 1.3)
    interval = round(min(MAX_INTERVAL_DAYS, interval), 2)
    new = ReviewState(ease=round(ease, 3), interval_days=interval, reps=reps + 1, lapses=lapses)
    return ScheduleResult(new, now + timedelta(days=interval))


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------

_CARD_SQL = """SELECT f.id, f.slug, f.deck, f.topic_code, f.front, f.back, f.reference, f.source,
                      r.ease, r.interval_days, r.reps, r.lapses, r.due_at, r.last_reviewed_at, r.last_grade
               FROM flashcard f LEFT JOIN flashcard_review r ON r.card_id = f.id"""


def _row_to_card(row: sqlite3.Row, now: datetime) -> dict[str, Any]:
    review = None
    is_due = False
    if row["due_at"] is not None:
        review = {k: row[k] for k in ("ease", "interval_days", "reps", "lapses", "due_at",
                                      "last_reviewed_at", "last_grade")}
        is_due = row["due_at"] <= iso(now)
    return {
        "id": row["id"], "slug": row["slug"], "deck": row["deck"], "topic_code": row["topic_code"],
        "front": row["front"], "back": row["back"], "reference": row["reference"], "source": row["source"],
        "review": review, "is_new": review is None, "is_due": is_due,
    }


def _filters(deck: str | None, topic: str | None) -> tuple[list[str], list[Any]]:
    where: list[str] = []
    args: list[Any] = []
    if deck:
        where.append("f.deck = ?")
        args.append(deck)
    if topic:
        # "4" matches chapter 4 and all its sections; "4.2" matches 4.2 (and any sub-codes).
        where.append("(f.topic_code = ? OR f.topic_code LIKE ?)")
        args += [topic, topic + ".%"]
    return where, args


def get_card(conn: sqlite3.Connection, card_id: int, now: datetime | None = None) -> dict[str, Any] | None:
    row = conn.execute(_CARD_SQL + " WHERE f.id = ?", (card_id,)).fetchone()
    return _row_to_card(row, now or utcnow()) if row else None


def list_cards(conn: sqlite3.Connection, deck: str | None = None, topic: str | None = None,
               q: str | None = None, limit: int = 2000, now: datetime | None = None) -> list[dict[str, Any]]:
    where, args = _filters(deck, topic)
    for word in (q or "").split():
        like = f"%{word}%"
        where.append("(f.front LIKE ? OR f.back LIKE ? OR f.reference LIKE ? OR f.topic_code LIKE ?)")
        args += [like, like, like, like]
    sql = _CARD_SQL + (" WHERE " + " AND ".join(where) if where else "")
    sql += " ORDER BY f.deck, f.topic_code, f.id LIMIT ?"
    now = now or utcnow()
    return [_row_to_card(r, now) for r in conn.execute(sql, [*args, limit])]


def due_cards(conn: sqlite3.Connection, deck: str | None = None, topic: str | None = None,
              limit: int = 20, now: datetime | None = None, include_new: bool = True) -> list[dict[str, Any]]:
    """Cards to study now: reviewed cards that are due (most overdue first), then new
    cards in seed order, at most `limit` in total."""
    now = now or utcnow()
    where, args = _filters(deck, topic)
    base = " AND ".join(where) if where else "1"
    due_rows = conn.execute(
        _CARD_SQL + f" WHERE {base} AND r.due_at IS NOT NULL AND r.due_at <= ? ORDER BY r.due_at, f.id LIMIT ?",
        [*args, iso(now), limit],
    ).fetchall()
    rows = list(due_rows)
    if include_new and len(rows) < limit:
        rows += conn.execute(
            _CARD_SQL + f" WHERE {base} AND r.card_id IS NULL ORDER BY f.id LIMIT ?",
            [*args, limit - len(rows)],
        ).fetchall()
    return [_row_to_card(r, now) for r in rows]


def count_due(conn: sqlite3.Connection, deck: str | None = None, topic: str | None = None,
              now: datetime | None = None) -> dict[str, int]:
    now = now or utcnow()
    where, args = _filters(deck, topic)
    base = " AND ".join(where) if where else "1"
    row = conn.execute(
        f"""SELECT SUM(CASE WHEN r.due_at IS NOT NULL AND r.due_at <= ? THEN 1 ELSE 0 END),
                   SUM(CASE WHEN r.card_id IS NULL THEN 1 ELSE 0 END)
            FROM flashcard f LEFT JOIN flashcard_review r ON r.card_id = f.id WHERE {base}""",
        [iso(now), *args],
    ).fetchone()
    return {"due": int(row[0] or 0), "new": int(row[1] or 0)}


def review(conn: sqlite3.Connection, card_id: int, grade: int, now: datetime | None = None) -> dict[str, Any]:
    """Record a review and schedule the next one. Returns the updated card."""
    now = now or utcnow()
    if conn.execute("SELECT 1 FROM flashcard WHERE id = ?", (card_id,)).fetchone() is None:
        raise KeyError(card_id)
    row = conn.execute("SELECT ease, interval_days, reps, lapses FROM flashcard_review WHERE card_id = ?",
                       (card_id,)).fetchone()
    state = ReviewState(row["ease"], row["interval_days"], row["reps"], row["lapses"]) if row else None
    res = schedule(state, grade, now)
    with conn:
        conn.execute(
            """INSERT INTO flashcard_review(card_id, ease, interval_days, reps, lapses, due_at, last_reviewed_at,
                   last_grade) VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT(card_id) DO UPDATE SET ease = excluded.ease, interval_days = excluded.interval_days,
                   reps = excluded.reps, lapses = excluded.lapses, due_at = excluded.due_at,
                   last_reviewed_at = excluded.last_reviewed_at, last_grade = excluded.last_grade""",
            (card_id, res.state.ease, res.state.interval_days, res.state.reps, res.state.lapses,
             iso(res.due_at), iso(now), grade),
        )
    card = get_card(conn, card_id, now)
    assert card is not None
    return card


def deck_stats(conn: sqlite3.Connection, now: datetime | None = None) -> list[dict[str, Any]]:
    """Per deck: total cards, due (reviewed and due now), new (never reviewed),
    learned (last review was not "again")."""
    now = now or utcnow()
    rows = conn.execute(
        """SELECT f.deck, COUNT(*) AS total,
                  SUM(CASE WHEN r.due_at IS NOT NULL AND r.due_at <= ? THEN 1 ELSE 0 END) AS due,
                  SUM(CASE WHEN r.card_id IS NULL THEN 1 ELSE 0 END) AS new,
                  SUM(CASE WHEN r.reps >= ? THEN 1 ELSE 0 END) AS learned
           FROM flashcard f LEFT JOIN flashcard_review r ON r.card_id = f.id GROUP BY f.deck""",
        (iso(now), LEARNED_MIN_REPS),
    ).fetchall()
    by_deck = {r["deck"]: r for r in rows}
    out = []
    for deck in [*DECKS, *sorted(set(by_deck) - set(DECKS))]:
        r = by_deck.get(deck)
        out.append({"deck": deck, "total": int(r["total"]) if r else 0, "due": int(r["due"] or 0) if r else 0,
                    "new": int(r["new"] or 0) if r else 0, "learned": int(r["learned"] or 0) if r else 0})
    return out


# ---------------------------------------------------------------------------
# User cards
# ---------------------------------------------------------------------------

def add_card(conn: sqlite3.Connection, deck: str, front: str, back: str, topic_code: str | None = None,
             reference: str | None = None) -> dict[str, Any]:
    if deck not in DECKS:
        raise ValueError(f"deck must be one of {', '.join(DECKS)}")
    front, back = front.strip(), back.strip()
    if not front or not back:
        raise ValueError("front and back must not be empty")
    topic_code = (topic_code or "").strip() or None
    if topic_code and conn.execute("SELECT 1 FROM topic WHERE code = ?", (topic_code,)).fetchone() is None:
        raise ValueError(f"unknown topic code {topic_code}")
    with conn:
        cur = conn.execute(
            "INSERT INTO flashcard(slug, deck, topic_code, front, back, reference, source) VALUES (?,?,?,?,?,?,'user')",
            (f"user-{uuid.uuid4().hex[:12]}", deck, topic_code, front, back, (reference or "").strip() or None),
        )
    card = get_card(conn, int(cur.lastrowid))
    assert card is not None
    return card


def delete_card(conn: sqlite3.Connection, card_id: int) -> bool:
    """Delete a user card. Raises KeyError if missing, PermissionError for seed cards."""
    row = conn.execute("SELECT source FROM flashcard WHERE id = ?", (card_id,)).fetchone()
    if row is None:
        raise KeyError(card_id)
    if row["source"] != "user":
        raise PermissionError("seed cards cannot be deleted")
    with conn:
        conn.execute("DELETE FROM flashcard_review WHERE card_id = ?", (card_id,))
        conn.execute("DELETE FROM flashcard WHERE id = ?", (card_id,))
    return True
