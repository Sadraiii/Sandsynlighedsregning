from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from dtu02405.api.app import create_app
from dtu02405.db import connect
from dtu02405.learning import questions as qmod
from dtu02405.learning import stats
from dtu02405.learning.attempts import record_attempt
from tests.conftest import seed_learning_rows

TOPIC_BY_MOD = {0: "2.1", 1: "4.2", 2: "5.3"}


def classify(conn) -> None:
    """Deterministic topics: question n gets TOPIC_BY_MOD[n % 3]."""
    ids = {r["code"]: r["id"] for r in conn.execute("SELECT id, code FROM topic")}
    with conn:
        for q in conn.execute("SELECT id, question_no FROM question").fetchall():
            conn.execute(
                "INSERT INTO classification(target_type, target_id, topic_id, method) VALUES ('question',?,?,'manual')",
                (q["id"], ids[TOPIC_BY_MOD[q["question_no"] % 3]]))


def qids(conn, exam_index: int = 0) -> dict[int, int]:
    exam_id = conn.execute("SELECT id FROM exam ORDER BY id LIMIT 1 OFFSET ?", (exam_index,)).fetchone()[0]
    return {r["question_no"]: r["id"] for r in conn.execute(
        "SELECT id, question_no FROM question WHERE exam_id = ?", (exam_id,))}


def correct_for(n: int) -> int:
    return ((n - 1) % 5) + 1


def answer(conn, qid: int, n: int, right: bool, ts: str, hints: int = 0, dont_know: bool = False) -> None:
    c = correct_for(n)
    chosen = 6 if dont_know else (c if right else (c % 5) + 1)
    record_attempt(conn, question_id=qid, mode="practice", chosen_option=chosen, correct_option=c,
                   hints_used=hints, answered_at=ts)


def ts(i: int) -> str:
    return f"2026-11-{1 + i // 24:02d}T{i % 24:02d}:00:00+00:00"


def by_code(conn) -> dict[str, dict]:
    p = stats.compute(conn)
    return {t["code"]: t for t in p.topics()}


def test_empty_database_is_not_started(learning_conn) -> None:
    classify(learning_conn)
    s = stats.summary(learning_conn)
    assert s["has_activity"] is False and s["totals"]["accuracy"] is None and s["expected_exam_score"] is None
    t = by_code(learning_conn)
    assert t["4.2"]["status"] == "not started" and t["4.2"]["mastery"] == 0.5
    assert t["4.2"]["archive_questions"] == 20 and t["4.2"]["exams_with_topic"] == 2
    assert t["4"]["exam_frequency"] == 1.0 and t["1"]["archive_questions"] == 0
    recs = stats.recommend(learning_conn)
    assert recs and all(r["action"] == "practice" for r in recs)
    assert {r["topic_code"] for r in recs} == {"2.1", "4.2", "5.3"}  # only topics present in the archive
    assert recs[0]["reason"].startswith("Not practised yet; appears in 2 of 2 exams.")
    assert stats.missed(learning_conn) == []


def test_counts_accuracy_points_and_status(learning_conn) -> None:
    classify(learning_conn)
    q = qids(learning_conn)
    i = 0
    # 4.2 (n % 3 == 1): 2 right, 6 wrong, 1 ved ikke -> weak
    for k, n in enumerate([1, 4, 7, 10, 13, 16, 19, 22, 25]):
        answer(learning_conn, q[n], n, right=k < 2, dont_know=k == 8, ts=ts(i)); i += 1
    # 2.1 (n % 3 == 0): 8 right, one with a hint -> solid
    for k, n in enumerate([3, 6, 9, 12, 15, 18, 21, 24]):
        answer(learning_conn, q[n], n, right=True, hints=1 if k == 0 else 0, ts=ts(i)); i += 1
    # Unscored: question 30 has disagreeing sources (topic 2.1)
    record_attempt(learning_conn, question_id=q[30], mode="practice", chosen_option=2, correct_option=None,
                   answered_at=ts(i))
    learning_conn.commit()

    t = by_code(learning_conn)
    weak = t["4.2"]
    assert (weak["correct"], weak["wrong"], weak["dont_know"], weak["judged"]) == (2, 6, 1, 9)
    assert weak["points"] == 2 * 5 - 6 and weak["accuracy"] == round(2 / 9, 4)
    assert weak["avg_points"] == round(4 / 9, 4)
    assert weak["status"] == "weak" and weak["mastery"] < 0.4
    solid = t["2.1"]
    assert solid["unscored"] == 1 and solid["attempts"] == 9 and solid["hints_used"] == 1
    assert solid["status"] == "solid" and solid["accuracy"] == 1.0
    assert solid["last_practised"] == ts(i)
    assert t["2"]["judged"] == 8 and t["4"]["judged"] == 9
    assert weak["coverage"] == round(9 / 20, 4)

    s = stats.summary(learning_conn)
    assert s["totals"]["attempts"] == 18 and s["totals"]["correct"] == 10 and s["totals"]["practice_attempts"] == 18
    assert s["status_counts"]["solid"] == 1 and s["status_counts"]["weak"] == 1
    exp = s["expected_exam_score"]
    assert exp is not None and 0 <= exp["score"] <= exp["max_score"] == 150

    recs = stats.recommend(learning_conn)
    assert recs[0]["topic_code"] == "4.2"
    assert recs[0]["link"] == "/practice?topic=4.2&difficulty=easy"
    assert recs[0]["reason"].startswith("Accuracy 22% over 9 questions; appears in 2 of 2 exams.")
    assert "2.1" not in {r["topic_code"] for r in recs}  # solid topics are not recommended


def test_mastery_handles_small_samples_and_recency() -> None:
    assert stats.mastery([]) == (0.5, 0.0)
    one_right, _ = stats.mastery([1.0])
    assert round(one_right, 3) == round(2 / 3, 3)
    old_bad_new_good, _ = stats.mastery([0.0] * 10 + [1.0] * 10)
    old_good_new_bad, _ = stats.mastery([1.0] * 10 + [0.0] * 10)
    assert old_bad_new_good > 0.5 > old_good_new_bad


def test_trend_and_improving(learning_conn) -> None:
    classify(learning_conn)
    q = qids(learning_conn)
    q2 = qids(learning_conn, 1)
    ns = [1, 4, 7, 10, 13, 16, 19, 22, 25, 28]
    i = 0
    for n in ns:  # 10 wrong first
        answer(learning_conn, q[n], n, right=False, ts=ts(i)); i += 1
    for n in ns:  # then 10 right, on the other exam
        answer(learning_conn, q2[n], n, right=True, ts=ts(i)); i += 1
    learning_conn.commit()
    t = by_code(learning_conn)["4.2"]
    assert t["recent_accuracy"] == 1.0 and t["earlier_accuracy"] == 0.0 and t["trend"] == 1.0
    assert t["status"] in ("improving", "solid")
    # Question 1 of exam 0 was wrong and never answered right again -> missed
    missed = stats.missed(learning_conn)
    assert {m["question_id"] for m in missed} == {q[n] for n in ns}
    assert missed[0]["link"].startswith("/question/") and missed[0]["topics"] == ["4.2"]


def test_missed_clears_after_correct_answer(learning_conn) -> None:
    classify(learning_conn)
    q = qids(learning_conn)
    answer(learning_conn, q[1], 1, right=False, ts=ts(0))
    answer(learning_conn, q[1], 1, right=False, ts=ts(1))
    answer(learning_conn, q[2], 2, right=False, ts=ts(2))
    answer(learning_conn, q[2], 2, right=True, ts=ts(3))
    answer(learning_conn, q[3], 3, right=False, ts=ts(4))
    answer(learning_conn, q[3], 3, right=False, dont_know=True, ts=ts(5))  # ved ikke does not clear it
    learning_conn.commit()
    m = stats.missed(learning_conn)
    assert [x["question_id"] for x in m] == [q[1], q[3]]
    assert m[0]["times_wrong"] == 2


def test_unclassified_bucket(learning_conn, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(qmod, "topic_codes", lambda conn, qid: [])
    q = qids(learning_conn)
    answer(learning_conn, q[1], 1, right=True, ts=ts(0))
    learning_conn.commit()
    p = stats.compute(learning_conn)
    assert p.unclassified["judged"] == 1 and p.unclassified["archive_questions"] == 60
    assert all(ch["judged"] == 0 for ch in p.chapters)
    assert stats.recommend(learning_conn) == []


def test_flashcards_and_exam_sim_recommendations(learning_conn) -> None:
    classify(learning_conn)
    with learning_conn:
        learning_conn.execute("INSERT INTO flashcard(slug, deck, topic_code, front, back) VALUES "
                              "('exp-mean','formula','4.2','E[T]?','1/lambda'),"
                              "('exp-var','formula','4.2','Var[T]?','1/lambda^2')")
        card = learning_conn.execute("SELECT id FROM flashcard WHERE slug='exp-mean'").fetchone()[0]
        learning_conn.execute("INSERT INTO flashcard_review(card_id, due_at, lapses, reps) VALUES (?, ?, 2, 3)",
                              (card, "2999-01-01T00:00:00+00:00"))
    q, q2 = qids(learning_conn), qids(learning_conn, 1)
    i = 0
    # 4.2 mostly wrong -> flashcards (one card never reviewed counts as due)
    for qs in (q, q2):
        for n in [1, 4, 7, 10, 13, 16, 19, 22, 25, 28]:
            answer(learning_conn, qs[n], n, right=n == 1, ts=ts(i)); i += 1
    # plenty of right answers elsewhere -> enough practice for an exam simulation
    for _ in range(3):
        for qs in (q, q2):
            for n in [2, 5, 8, 11, 14, 17, 20, 23, 26, 29, 3, 6, 9, 12, 15, 18, 21, 24, 27]:
                answer(learning_conn, qs[n], n, right=True, ts=ts(i)); i += 1
    learning_conn.commit()
    t = by_code(learning_conn)["4.2"]
    assert t["flashcards"] == {"cards": 2, "reviewed": 1, "due": 1, "lapses": 2}
    recs = stats.recommend(learning_conn, limit=5)
    assert recs[0]["action"] == "flashcards" and recs[0]["link"] == "/flashcards?topic=4.2"
    assert recs[1]["action"] == "exam_sim" and recs[1]["link"] == "/exam-sim"
    # After a finished simulation the exam-sim suggestion goes away and history shows up.
    with learning_conn:
        learning_conn.execute(
            """INSERT INTO exam_session(source, duration_s, started_at, finished_at, score, max_score)
               VALUES ('mixed', 14400, '2026-12-01T09:00:00+00:00', '2026-12-01T12:00:00+00:00', 87, 150)""")
    assert all(r["action"] != "exam_sim" for r in stats.recommend(learning_conn))
    hist = stats.summary(learning_conn)["exam_sessions"]
    assert hist[0]["score"] == 87 and hist[0]["pct"] == 0.58


def test_api_endpoints_and_reset(settings) -> None:
    conn = connect(settings.db_path)
    seed_learning_rows(conn)
    classify(conn)
    q = qids(conn)
    answer(conn, q[1], 1, right=False, ts=ts(0))
    answer(conn, q[3], 3, right=True, ts=ts(1))
    with conn:
        conn.execute("INSERT INTO flashcard(slug, deck, topic_code, front, back) VALUES ('a','definition','1.1','f','b')")
        cid = conn.execute("SELECT id FROM flashcard").fetchone()[0]
        conn.execute("INSERT INTO flashcard_review(card_id, due_at) VALUES (?, '2026-01-01')", (cid,))
    conn.close()

    client = TestClient(create_app(settings))
    s = client.get("/progress/summary").json()
    assert s["has_activity"] and s["totals"]["attempts"] == 2
    topics = client.get("/progress/topics").json()
    ch4 = next(c for c in topics["chapters"] if c["code"] == "4")
    assert ch4["wrong"] == 1 and any(sec["code"] == "4.2" for sec in ch4["sections"])
    assert "unclassified" in topics
    recs = client.get("/progress/recommendations", params={"limit": 2}).json()
    assert len(recs) == 2 and recs[0]["topic_code"] == "4.2"
    missed = client.get("/progress/missed").json()
    assert [m["question_id"] for m in missed] == [q[1]]

    assert client.delete("/progress").status_code == 400
    r = client.delete("/progress", params={"confirm": "true"}).json()
    assert r == {"attempts_deleted": 2, "flashcard_reviews_deleted": 1, "exam_sessions_deleted": 0}
    assert client.get("/progress/summary").json()["has_activity"] is False
