"""Weakness tracking: per-topic statistics, recommendations and most-missed questions.

Everything is computed on demand from the local `attempt` table (practice and
exam-simulator answers alike), the archive (`question` + topics from
`questions.topic_codes`), `flashcard`/`flashcard_review` and `exam_session`.

Counting rules
--------------
* correct / wrong: an agreed official answer exists and the student picked an
  option 1-5.
* ved ikke (dont_know): option 6 chosen on a question with an agreed answer.
* unscored: no agreed official answer (missing or disagreeing sources); such
  attempts are counted but ignored for accuracy and mastery.
* judged = correct + wrong + dont_know. accuracy = correct / judged.
  avg_points = points / judged (+5 / -1 / 0 per question).
* A question with several topics counts once toward each of its sections and
  once toward each of its chapters. Questions without topics go to the
  "unclassified" bucket.

Mastery estimate
----------------
Recency-weighted, Laplace-smoothed accuracy::

    w_i = 0.5 ** (i / HALF_LIFE)        i = 0 for the newest judged attempt
    v_i = 1 (correct), HINT_CREDIT (correct after using hints), 0 (wrong or ved ikke)
    mastery = (sum w_i v_i + PRIOR_MEAN * PRIOR_STRENGTH) / (sum w_i + PRIOR_STRENGTH)

With PRIOR_MEAN = 0.5 and PRIOR_STRENGTH = 2 this is Laplace's rule
(s + 1) / (n + 2) with recent answers counting more: an untouched topic sits
at 0.5, one lucky answer only moves it to 0.67, and an old bad streak fades
once recent answers are right. `confidence` = n_eff / (n_eff + PRIOR_STRENGTH).

Status: "not started" (no judged attempts); "solid" (mastery >= 0.75 and at
least 5 judged); "improving" (trend >= +15 points, or mastery >= 0.55);
otherwise "weak". trend = accuracy of the last 10 judged attempts minus the
accuracy of the earlier ones (None until there are earlier ones).
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import questions as qmod
from .scoring import CORRECT_POINTS, DONT_KNOW, EXAM_QUESTIONS, WRONG_POINTS

HALF_LIFE = 10.0
HINT_CREDIT = 0.75
PRIOR_MEAN = 0.5
PRIOR_STRENGTH = 2.0
RECENT_WINDOW = 10
SOLID_MASTERY = 0.75
SOLID_MIN_JUDGED = 5
IMPROVING_MASTERY = 0.55
IMPROVING_TREND = 0.15
EXAM_SIM_AFTER = 60          # judged practice answers since the last finished simulation
EXPECTED_SCORE_MIN_JUDGED = 15
UNCLASSIFIED = "unclassified"

STATUS_NOT_STARTED = "not started"
STATUS_WEAK = "weak"
STATUS_IMPROVING = "improving"
STATUS_SOLID = "solid"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def chapter_of(code: str) -> str:
    return code.split(".")[0]


def section_of(code: str) -> str | None:
    parts = code.split(".")
    return ".".join(parts[:2]) if len(parts) >= 2 else None


class TopicCache:
    """Topics per question, resolved once per call. Returns (sections, chapters)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self._cache: dict[int, tuple[list[str], list[str]]] = {}

    def of(self, question_id: int) -> tuple[list[str], list[str]]:
        hit = self._cache.get(question_id)
        if hit is None:
            codes = [t.code for t in qmod.topic_codes(self.conn, question_id)]
            sections = list(dict.fromkeys(s for s in (section_of(c) for c in codes) if s))
            chapters = list(dict.fromkeys(chapter_of(c) for c in codes))
            hit = (sections, chapters)
            self._cache[question_id] = hit
        return hit

    def names(self, question_id: int) -> list[str]:
        sections, chapters = self.of(question_id)
        return sections or chapters


@dataclass
class _Acc:
    """Accumulator for one topic bucket."""
    attempts: int = 0
    correct: int = 0
    wrong: int = 0
    dont_know: int = 0
    unscored: int = 0
    points: int = 0
    hints_used: int = 0
    last: str | None = None
    judged_seq: list[float] = field(default_factory=list)   # values in answer order (oldest first)
    attempted: set[tuple[int, int]] = field(default_factory=set)

    def add(self, a: sqlite3.Row, key: tuple[int, int]) -> None:
        self.attempts += 1
        self.hints_used += a["hints_used"] or 0
        self.points += a["score"]
        self.attempted.add(key)
        if self.last is None or a["answered_at"] > self.last:
            self.last = a["answered_at"]
        if a["correct_option"] is None:
            self.unscored += 1
            return
        if a["chosen_option"] == DONT_KNOW:
            self.dont_know += 1
            self.judged_seq.append(0.0)
        elif a["is_correct"]:
            self.correct += 1
            self.judged_seq.append(HINT_CREDIT if (a["hints_used"] or 0) > 0 else 1.0)
        else:
            self.wrong += 1
            self.judged_seq.append(0.0)

    @property
    def judged(self) -> int:
        return self.correct + self.wrong + self.dont_know


def mastery(seq: list[float]) -> tuple[float, float]:
    """(mastery, confidence) from judged values, oldest first. See module docstring."""
    s = n = 0.0
    for i, v in enumerate(reversed(seq)):
        w = 0.5 ** (i / HALF_LIFE)
        s += w * v
        n += w
    return (s + PRIOR_MEAN * PRIOR_STRENGTH) / (n + PRIOR_STRENGTH), n / (n + PRIOR_STRENGTH)


def _ratio(num: float, den: float) -> float | None:
    return round(num / den, 4) if den else None


def _status(judged: int, m: float, trend: float | None) -> str:
    if judged == 0:
        return STATUS_NOT_STARTED
    if m >= SOLID_MASTERY and judged >= SOLID_MIN_JUDGED:
        return STATUS_SOLID
    if (trend is not None and trend >= IMPROVING_TREND) or m >= IMPROVING_MASTERY:
        return STATUS_IMPROVING
    return STATUS_WEAK


def _finish(acc: _Acc) -> dict:
    seq = acc.judged_seq
    recent, earlier = seq[-RECENT_WINDOW:], seq[:-RECENT_WINDOW]
    # trend uses plain correctness (hint credit counts as correct)
    rec_acc = _ratio(sum(1 for v in recent if v > 0), len(recent))
    ear_acc = _ratio(sum(1 for v in earlier if v > 0), len(earlier))
    trend = round(rec_acc - ear_acc, 4) if rec_acc is not None and ear_acc is not None else None
    m, conf = mastery(seq)
    return {
        "attempts": acc.attempts, "judged": acc.judged, "correct": acc.correct, "wrong": acc.wrong,
        "dont_know": acc.dont_know, "unscored": acc.unscored, "points": acc.points,
        "accuracy": _ratio(acc.correct, acc.judged), "avg_points": _ratio(acc.points, acc.judged),
        "hints_used": acc.hints_used, "recent_accuracy": rec_acc, "earlier_accuracy": ear_acc,
        "trend": trend, "last_practised": acc.last, "mastery": round(m, 4), "confidence": round(conf, 4),
        "status": _status(acc.judged, m, trend), "attempted_questions": len(acc.attempted),
    }


def _flashcards_by_topic(conn: sqlite3.Connection) -> dict[str, dict]:
    """Per section and chapter code: cards, reviewed, due (incl. never reviewed), lapses."""
    out: dict[str, dict] = defaultdict(lambda: {"cards": 0, "reviewed": 0, "due": 0, "lapses": 0})
    now = _now()
    rows = conn.execute(
        """SELECT f.topic_code, r.card_id AS reviewed, r.due_at, r.lapses
           FROM flashcard f LEFT JOIN flashcard_review r ON r.card_id = f.id
           WHERE f.topic_code IS NOT NULL AND f.topic_code != ''""").fetchall()
    for r in rows:
        code = r["topic_code"]
        keys = {chapter_of(code)}
        sec = section_of(code)
        if sec:
            keys.add(sec)
        for k in keys:
            d = out[k]
            d["cards"] += 1
            if r["reviewed"] is not None:
                d["reviewed"] += 1
                d["lapses"] += r["lapses"] or 0
                if r["due_at"] and r["due_at"] <= now:
                    d["due"] += 1
            else:
                d["due"] += 1
    return dict(out)


def _empty_flash() -> dict:
    return {"cards": 0, "reviewed": 0, "due": 0, "lapses": 0}


@dataclass
class Progress:
    chapters: list[dict]               # each with "sections"
    unclassified: dict
    overall: dict
    total_exams: int
    exam_sessions: list[dict]
    practice_judged_since_exam: int
    expected_exam_score: dict | None
    flashcards: dict

    def topics(self) -> list[dict]:
        """Sections plus chapters, flat."""
        flat: list[dict] = []
        for ch in self.chapters:
            flat.append(ch)
            flat.extend(ch["sections"])
        return flat


def compute(conn: sqlite3.Connection) -> Progress:
    topics = TopicCache(conn)
    topic_rows = conn.execute("SELECT code, level, name_en, name_da FROM topic ORDER BY id").fetchall()
    names = {r["code"]: r["name_en"] for r in topic_rows}

    # Archive coverage: distinct (exam, question_no) so Danish/English copies count once.
    archive_qs: dict[str, set[tuple[int, int]]] = defaultdict(set)
    archive_exams: dict[str, set[int]] = defaultdict(set)
    section_weight: dict[str, float] = defaultdict(float)
    seen_keys: set[tuple[int, int]] = set()
    all_exams: set[int] = set()
    for q in conn.execute("SELECT id, exam_id, question_no FROM question ORDER BY id"):
        key = (q["exam_id"], q["question_no"])
        all_exams.add(q["exam_id"])
        sections, chapters = topics.of(q["id"])
        buckets = sections + chapters if (sections or chapters) else [UNCLASSIFIED]
        for b in buckets:
            archive_qs[b].add(key)
            archive_exams[b].add(q["exam_id"])
        if key not in seen_keys:
            seen_keys.add(key)
            targets = sections or chapters or [UNCLASSIFIED]
            for t in targets:
                section_weight[t] += 1.0 / len(targets)
    total_exams = len(all_exams)
    total_archive = len(seen_keys)

    # Attempts, oldest first.
    accs: dict[str, _Acc] = defaultdict(_Acc)
    overall = _Acc()
    practice_attempts = exam_attempts = 0
    attempts = conn.execute(
        """SELECT a.*, q.exam_id, q.question_no FROM attempt a JOIN question q ON q.id = a.question_id
           ORDER BY a.answered_at, a.id""").fetchall()
    for a in attempts:
        key = (a["exam_id"], a["question_no"])
        overall.add(a, key)
        if a["mode"] == "exam":
            exam_attempts += 1
        else:
            practice_attempts += 1
        sections, chapters = topics.of(a["question_id"])
        for b in (sections + chapters) or [UNCLASSIFIED]:
            accs[b].add(a, key)

    flash = _flashcards_by_topic(conn)

    def bucket(code: str, level: str, parent: str | None) -> dict:
        d = _finish(accs.get(code) or _Acc())
        n_arch = len(archive_qs.get(code, ()))
        n_ex = len(archive_exams.get(code, ()))
        d.update({
            "code": code, "name": names.get(code, "Unclassified" if code == UNCLASSIFIED else code),
            "level": level, "parent": parent, "archive_questions": n_arch, "exams_with_topic": n_ex,
            "exam_frequency": _ratio(n_ex, total_exams) or 0.0,
            "coverage": _ratio(d["attempted_questions"], n_arch),
            "flashcards": flash.get(code, _empty_flash()),
        })
        return d

    chapters: list[dict] = []
    by_code: dict[str, dict] = {}
    for r in topic_rows:
        if r["level"] == "chapter":
            ch = bucket(r["code"], "chapter", None)
            ch["sections"] = []
            chapters.append(ch)
            by_code[r["code"]] = ch
    for r in topic_rows:
        if r["level"] == "section":
            parent = chapter_of(r["code"])
            sec = bucket(r["code"], "section", parent)
            if parent in by_code:
                by_code[parent]["sections"].append(sec)
    unclassified = bucket(UNCLASSIFIED, "unclassified", None)

    ov = _finish(overall)
    ov.update({"practice_attempts": practice_attempts, "exam_attempts": exam_attempts,
               "archive_questions": total_archive, "archive_exams": total_exams})

    # Exam simulator history.
    sessions = [dict(r) for r in conn.execute(
        """SELECT id, source, language, started_at, finished_at, score, max_score FROM exam_session
           WHERE finished_at IS NOT NULL ORDER BY finished_at DESC""")]
    for s in sessions:
        s["pct"] = _ratio(s["score"] or 0, s["max_score"]) if s["max_score"] else None
    last_finished = sessions[0]["finished_at"] if sessions else None
    since = sum(1 for a in attempts if a["mode"] == "practice" and a["correct_option"] is not None
                and (last_finished is None or a["answered_at"] > last_finished))

    # Expected exam score: archive-share-weighted expected points per question.
    expected: dict | None = None
    if overall.judged >= EXPECTED_SCORE_MIN_JUDGED and total_archive:
        overall_m, _ = mastery(overall.judged_seq)
        per_q = 0.0
        for code, w in section_weight.items():
            acc = accs.get(code)
            p = mastery(acc.judged_seq)[0] if acc and acc.judged else overall_m
            # Answer when it pays: expected points 5p - (1-p), or 0 by choosing "ved ikke".
            per_q += (w / total_archive) * max(CORRECT_POINTS * p + WRONG_POINTS * (1 - p), 0.0)
        expected = {
            "score": round(per_q * EXAM_QUESTIONS), "max_score": EXAM_QUESTIONS * CORRECT_POINTS,
            "basis": (f"Estimated from {overall.judged} answered questions, weighted by how often each "
                      "topic appears in the exam archive; untouched topics use your overall mastery."),
        }

    fl_total = {"cards": 0, "reviewed": 0, "due": 0, "lapses": 0}
    for r in conn.execute(
            """SELECT r.card_id AS reviewed, r.due_at, r.lapses FROM flashcard f
               LEFT JOIN flashcard_review r ON r.card_id = f.id"""):
        fl_total["cards"] += 1
        if r["reviewed"] is not None:
            fl_total["reviewed"] += 1
            fl_total["lapses"] += r["lapses"] or 0
            if r["due_at"] and r["due_at"] <= _now():
                fl_total["due"] += 1
        else:
            fl_total["due"] += 1

    return Progress(chapters=chapters, unclassified=unclassified, overall=ov, total_exams=total_exams,
                    exam_sessions=sessions, practice_judged_since_exam=since, expected_exam_score=expected,
                    flashcards=fl_total)


# ---------------------------------------------------------------------------
# API-shaped views
# ---------------------------------------------------------------------------

def summary(conn: sqlite3.Connection, progress: Progress | None = None) -> dict:
    p = progress or compute(conn)
    counts: dict[str, int] = defaultdict(int)
    for t in p.topics():
        if t["level"] == "section":
            counts[t["status"]] += 1
    return {
        "has_activity": p.overall["attempts"] > 0,
        "totals": p.overall,
        "status_counts": {s: counts.get(s, 0) for s in
                          (STATUS_NOT_STARTED, STATUS_WEAK, STATUS_IMPROVING, STATUS_SOLID)},
        "exam_sessions": p.exam_sessions,
        "expected_exam_score": p.expected_exam_score,
        "flashcards": p.flashcards,
        "practice_since_last_exam": p.practice_judged_since_exam,
    }


def topics_view(conn: sqlite3.Connection, progress: Progress | None = None) -> dict:
    p = progress or compute(conn)
    return {"total_exams": p.total_exams, "chapters": p.chapters, "unclassified": p.unclassified}


def _difficulty_for(t: dict) -> str:
    acc = t["accuracy"]
    if t["judged"] == 0 or acc is None or acc < 0.35:
        return "easy"
    if acc < 0.65:
        return "medium"
    return "hard"


def _pct(x: float | None) -> str:
    return f"{round((x or 0) * 100)}%"


def _reason(t: dict, total_exams: int) -> str:
    freq = (f"appears in {t['exams_with_topic']} of {total_exams} exams" if total_exams and t["exams_with_topic"]
            else "no archive questions tagged with it yet")
    if t["judged"] == 0:
        return f"Not practised yet; {freq}."
    n = t["judged"]
    s = f"Accuracy {_pct(t['accuracy'])} over {n} question{'s' if n != 1 else ''}"
    if t["trend"] is not None:
        if t["trend"] >= IMPROVING_TREND:
            s += f", up {round(t['trend'] * 100)} points recently"
        elif t["trend"] <= -IMPROVING_TREND:
            s += f", down {round(-t['trend'] * 100)} points recently"
    return f"{s}; {freq}."


def _priority(t: dict) -> float:
    """Weakness (1 - mastery) times exam frequency, with a floor so rare topics still rank."""
    return (1.0 - t["mastery"]) * (0.3 + t["exam_frequency"])


def recommend(conn: sqlite3.Connection, limit: int = 5, progress: Progress | None = None) -> list[dict]:
    p = progress or compute(conn)
    sections = [s for ch in p.chapters for s in ch["sections"]]
    pool = [s for s in sections if s["archive_questions"] or s["judged"]]
    if not pool:  # nothing classified at section level: fall back to chapters
        pool = [c for c in p.chapters if c["archive_questions"] or c["judged"]]
    pool = [t for t in pool if t["status"] != STATUS_SOLID]
    pool.sort(key=lambda t: (-_priority(t), -t["exam_frequency"], t["code"]))

    recs: list[dict] = []
    for t in pool:
        reason = _reason(t, p.total_exams)
        fc = t["flashcards"]
        base = {"topic_code": t["code"], "topic_name": t["name"], "status": t["status"],
                "priority": round(_priority(t), 4)}
        if (t["judged"] >= SOLID_MIN_JUDGED and (t["accuracy"] or 0) < 0.5 and fc["cards"] and fc["due"]):
            recs.append({**base, "action": "flashcards",
                         "reason": f"{reason} Review its {fc['due']} due flashcard{'s' if fc['due'] != 1 else ''} "
                                   "before practising again.",
                         "link": f"/flashcards?topic={t['code']}"})
        else:
            diff = _difficulty_for(t)
            hint = {"easy": " Start with easy questions.", "medium": " Try medium questions.",
                    "hard": " Push on with hard questions."}[diff]
            recs.append({**base, "action": "practice", "reason": reason + hint,
                         "link": f"/practice?topic={t['code']}&difficulty={diff}"})
        if len(recs) >= limit:
            break

    if p.practice_judged_since_exam >= EXAM_SIM_AFTER and limit > 0:
        n = p.practice_judged_since_exam
        last = "since your last exam simulation" if p.exam_sessions else "so far"
        rec = {"topic_code": None, "topic_name": "Full exam simulation", "status": None, "priority": None,
               "action": "exam_sim",
               "reason": f"You have answered {n} practice questions {last}; test yourself on a timed "
                         "30-question exam with +5/-1 scoring.",
               "link": "/exam-sim"}
        recs.insert(min(1, len(recs)), rec)
        recs = recs[:limit]
    return recs


def missed(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    """Questions answered wrong at least once and not answered right since the last wrong answer."""
    topics = TopicCache(conn)
    state: dict[int, dict] = {}
    for a in conn.execute(
            """SELECT question_id, is_correct, answered_at FROM attempt
               WHERE is_correct IS NOT NULL ORDER BY answered_at, id"""):
        s = state.setdefault(a["question_id"], {"wrong": 0, "tries": 0, "last_wrong_at": None, "open": False})
        s["tries"] += 1
        if a["is_correct"]:
            s["open"] = False
        else:
            s["wrong"] += 1
            s["open"] = True
            s["last_wrong_at"] = a["answered_at"]
    open_ids = [qid for qid, s in state.items() if s["open"]]
    open_ids.sort(key=lambda q: (-state[q]["wrong"], -_ts_key(state[q]["last_wrong_at"]), q))
    out: list[dict] = []
    for qid in open_ids[:limit]:
        q = conn.execute(
            """SELECT q.id, q.question_no, q.stem_text, e.label, e.exam_date FROM question q
               JOIN exam e ON e.id = q.exam_id WHERE q.id = ?""", (qid,)).fetchone()
        if q is None:
            continue
        stem = " ".join((q["stem_text"] or "").split())
        codes = topics.names(qid)
        out.append({
            "question_id": qid, "exam_label": q["label"], "exam_date": q["exam_date"],
            "question_no": q["question_no"], "stem": stem[:160] + ("…" if len(stem) > 160 else ""),
            "times_wrong": state[qid]["wrong"], "times_answered": state[qid]["tries"],
            "last_wrong_at": state[qid]["last_wrong_at"], "topics": codes, "link": f"/question/{qid}",
        })
    return out


def _ts_key(ts: str | None) -> float:
    if not ts:
        return 0.0
    try:
        return datetime.fromisoformat(ts).timestamp()
    except ValueError:
        return 0.0


def reset(conn: sqlite3.Connection, include_exam_sessions: bool = False) -> dict:
    """Delete all attempts and flashcard review state (and optionally exam sessions)."""
    with conn:
        a = conn.execute("DELETE FROM attempt").rowcount
        f = conn.execute("DELETE FROM flashcard_review").rowcount
        e = conn.execute("DELETE FROM exam_session").rowcount if include_exam_sessions else 0
    return {"attempts_deleted": a, "flashcard_reviews_deleted": f, "exam_sessions_deleted": e}
