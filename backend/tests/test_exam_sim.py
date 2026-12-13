from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from dtu02405.api.app import create_app
from dtu02405.learning import exam_sim as sim
from tests.conftest import seed_learning_rows

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


def _first_exam(conn) -> int:
    return conn.execute("SELECT id FROM exam ORDER BY exam_date LIMIT 1").fetchone()[0]


def _start(conn, **kw):
    return sim.start_session(conn, f"exam:{_first_exam(conn)}", "da", now=T0, **kw)


def test_real_exam_session_hides_answers_while_running(learning_conn) -> None:
    s = _start(learning_conn)
    assert s["status"] == "running" and s["question_count"] == 30 and s["remaining_s"] == 4 * 3600
    assert [q["question"]["question_no"] for q in s["questions"]] == list(range(1, 31))
    q = s["questions"][0]["question"]
    assert "correct_option" not in q and "official_answers" not in q and q["pct_correct"] is None
    with pytest.raises(sim.SessionRunning):
        sim.results(learning_conn, s["id"], now=T0)


def test_scoring_and_unscored_disagreeing_question(learning_conn) -> None:
    s = _start(learning_conn)
    sid = s["id"]
    # Question n has correct ((n - 1) % 5) + 1. Q1 correct, Q2 wrong, Q3 ved ikke, Q4 unanswered,
    # Q30 (disagreeing sources) answered.
    sim.answer(learning_conn, sid, 1, 1, False, now=T0)
    sim.answer(learning_conn, sid, 2, 5, True, now=T0)
    sim.answer(learning_conn, sid, 3, 6, False, now=T0)
    sim.answer(learning_conn, sid, 30, 1, False, now=T0)
    r = sim.finish(learning_conn, sid, now=T0 + timedelta(minutes=10))
    assert r["score"] == 4 and r["max_score"] == 150 and r["scorable_max"] == 145
    assert r["counts"] == {"correct": 1, "wrong": 1, "ved_ikke": 27, "unscored": 1}
    by_pos = {q["position"]: q for q in r["questions"]}
    assert by_pos[2]["points"] == -1 and by_pos[2]["flagged"] is True
    assert by_pos[4]["chosen_option"] is None and by_pos[4]["effective_option"] == 6 and by_pos[4]["points"] == 0
    assert by_pos[30]["outcome"] == "unscored" and by_pos[30]["points"] == 0
    assert all(a["official"] for a in by_pos[1]["official_answers"])
    assert r["time_used_s"] == 600 and r["cohort"]["questions_with_stats"] == 29
    attempts = learning_conn.execute(
        "SELECT chosen_option, score FROM attempt WHERE exam_session_id = ? AND mode = 'exam'", (sid,)).fetchall()
    assert len(attempts) == 30 and sum(a["score"] for a in attempts) == 4
    assert sum(1 for a in attempts if a["chosen_option"] == 6) == 27


def test_finish_is_idempotent_and_blocks_answers(learning_conn) -> None:
    sid = _start(learning_conn)["id"]
    sim.answer(learning_conn, sid, 1, 1, False, now=T0)
    a = sim.finish(learning_conn, sid, now=T0)
    b = sim.finish(learning_conn, sid, now=T0 + timedelta(hours=1))
    assert a["score"] == b["score"] == 5
    n = learning_conn.execute("SELECT COUNT(*) FROM attempt WHERE exam_session_id = ?", (sid,)).fetchone()[0]
    assert n == 30
    with pytest.raises(sim.SessionClosed):
        sim.answer(learning_conn, sid, 2, 1, False, now=T0)


def test_deadline_auto_finishes(learning_conn) -> None:
    sid = _start(learning_conn, duration_s=3600)["id"]
    sim.answer(learning_conn, sid, 1, 1, False, now=T0 + timedelta(minutes=59))
    # Within the grace period answers are still accepted.
    sim.answer(learning_conn, sid, 2, 2, False, now=T0 + timedelta(seconds=3600 + sim.GRACE_S - 1))
    late = T0 + timedelta(seconds=3600 + sim.GRACE_S + 1)
    with pytest.raises(sim.SessionClosed):
        sim.answer(learning_conn, sid, 3, 3, False, now=late)
    s = sim.get_session(learning_conn, sid, now=late)
    assert s["status"] == "finished" and s["remaining_s"] == 0 and s["score"] == 10
    assert "correct_option" in s["questions"][0]["question"]  # revealed once finished
    assert sim.results(learning_conn, sid, now=late)["time_used_s"] == 3600


def test_mixed_session_keeps_problems_together(learning_conn) -> None:
    s = sim.start_session(learning_conn, "mixed", "da", seed=7, now=T0)
    qs = [q["question"] for q in s["questions"]]
    assert len(qs) == 30
    keys = [(q["exam"]["date"], q["question_no"]) for q in qs]
    assert keys == sorted(keys) and len(set(keys)) == 30
    problems: dict = {}
    for q in qs:
        problems.setdefault((q["exam"]["id"], q["problem_no"]), []).append(q["question_no"])
    # Every problem in the fixture has two questions; both must be included, consecutively.
    assert all(len(v) == 2 and v[1] == v[0] + 1 for v in problems.values())
    # The problem containing the disagreeing question is avoided while enough others exist.
    assert all(q["has_answer"] for q in qs)
    assert sim.start_session(learning_conn, "mixed", "da", seed=7, now=T0)["questions"][0]["question_id"] == \
        s["questions"][0]["question_id"]


def test_bad_sources(learning_conn) -> None:
    with pytest.raises(ValueError):
        sim.start_session(learning_conn, "nope", "da")
    with pytest.raises(ValueError):
        sim.start_session(learning_conn, "exam:9999", "da")


def test_api_round_trip(settings) -> None:
    client = TestClient(create_app(settings))
    from dtu02405.db import connect
    c = connect(settings.db_path)
    exam_id = seed_learning_rows(c)[0]
    c.close()
    src = client.get("/exam-sim/sources").json()
    assert src["mixed"]["source"] == "mixed"
    first = next(e for e in src["exams"] if e["exam_id"] == exam_id)
    assert first["questions"] == 30 and first["with_answer"] == 29 and first["full_answer_key"] is False
    assert client.post("/exam-sim/sessions", json={"source": "bogus"}).status_code == 400
    s = client.post("/exam-sim/sessions", json={"source": f"exam:{exam_id}", "language": "da",
                                                "duration_minutes": 240}).json()
    sid = s["id"]
    assert "correct_option" not in s["questions"][0]["question"]
    r = client.put(f"/exam-sim/sessions/{sid}/answers/1", json={"chosen_option": 1, "flagged": True})
    assert r.status_code == 200 and r.json()["answered_count"] == 1 and r.json()["flagged_count"] == 1
    assert client.put(f"/exam-sim/sessions/{sid}/answers/99", json={"chosen_option": 1}).status_code == 404
    assert client.put(f"/exam-sim/sessions/{sid}/answers/2", json={"chosen_option": 7}).status_code == 422
    assert client.get(f"/exam-sim/sessions/{sid}/results").status_code == 409
    fin = client.post(f"/exam-sim/sessions/{sid}/finish").json()
    assert fin["score"] == 5 and fin["status"] == "finished"
    assert client.get(f"/exam-sim/sessions/{sid}/results").json()["score"] == 5
    assert client.put(f"/exam-sim/sessions/{sid}/answers/2", json={"chosen_option": 1}).status_code == 409
    assert client.get("/exam-sim/sessions").json()[0]["id"] == sid
    assert client.get("/exam-sim/sessions/12345").status_code == 404
