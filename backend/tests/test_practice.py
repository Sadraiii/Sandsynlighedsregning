import random

import pytest
from fastapi.testclient import TestClient

from dtu02405.api.app import create_app
from dtu02405.learning.attempts import record_attempt
from dtu02405.learning.hints import build_hints
from dtu02405.learning.practice import list_practice_questions, next_question
from dtu02405.learning.questions import load_question
from dtu02405.learning.topic_guess import guess_topics, rank, score_text


def qid(conn, exam_index: int, n: int) -> int:
    return conn.execute(
        "SELECT q.id FROM question q JOIN exam e ON e.id = q.exam_id ORDER BY e.exam_date, q.question_no "
        "LIMIT 1 OFFSET ?", (exam_index * 30 + n - 1,)).fetchone()[0]


@pytest.fixture()
def client(settings, learning_conn):
    return TestClient(create_app(settings))


def test_guess_topics_danish_and_english() -> None:
    codes = lambda t: [c for c, _ in rank(score_text(t))]  # noqa: E731
    assert codes("Ventetiden er eksponentialfordelt med rate 2.")[0] == "4.2"
    assert codes("The waiting time is exponential with rate 2.")[0] == "4.2"
    assert codes("Antallet af defekte er binomialfordelt.")[0] == "2.1"
    assert codes("Antal kunder er Poissonfordelt med middelværdi 3.")[0] == "3.5"
    assert codes("Benyt Bayes formel til at finde sandsynligheden.")[0] == "1.5"
    assert codes("Find kovariansen mellem X og Y.")[0] == "6.4"
    assert codes("Brug normalapproksimation til binomialfordelingen.")[0] == "2.2"
    assert rank(score_text("ingenting her")) == []


def test_guess_topics_from_db(learning_conn) -> None:
    topics = guess_topics(learning_conn, qid(learning_conn, 0, 1))  # exponential stem
    assert topics[0].code == "4.2" and topics[0].method == "guess"
    assert 0 < (topics[0].confidence or 0) <= 0.8 and 1 <= len(topics) <= 3


def test_list_filters(learning_conn) -> None:
    all_q = list_practice_questions(learning_conn, limit=100)
    assert all_q["total"] == 60
    hard = list_practice_questions(learning_conn, difficulty="hard", limit=100)
    assert hard["total"] == 20 and all(i["difficulty"] == "hard" for i in hard["items"])
    ch4 = list_practice_questions(learning_conn, chapter="4", limit=100)
    assert ch4["total"] > 0 and all(any(t["code"].startswith("4") for t in i["topics"]) for i in ch4["items"])
    sec = list_practice_questions(learning_conn, section="4.2", limit=100)
    assert sec["total"] == 20
    exam_id = learning_conn.execute("SELECT id FROM exam ORDER BY exam_date LIMIT 1").fetchone()[0]
    assert list_practice_questions(learning_conn, exam_id=exam_id)["total"] == 30
    learning_conn.execute("UPDATE question SET parse_ok = 0 WHERE id = ?", (qid(learning_conn, 0, 1),))
    assert list_practice_questions(learning_conn)["total"] == 59
    assert list_practice_questions(learning_conn, include_unparsed=True)["total"] == 60


def test_attempt_filters_and_next_prefers_wrong_or_unseen(learning_conn) -> None:
    first, second = qid(learning_conn, 0, 1), qid(learning_conn, 0, 2)
    record_attempt(learning_conn, question_id=first, mode="practice", chosen_option=2, correct_option=1)
    record_attempt(learning_conn, question_id=second, mode="practice", chosen_option=2, correct_option=2)
    wrong = list_practice_questions(learning_conn, only_wrong=True)
    assert [i["id"] for i in wrong["items"]] == [first] and wrong["items"][0]["last_result"] == "wrong"
    assert list_practice_questions(learning_conn, only_unanswered=True)["total"] == 58
    # Every question except `second` (seen and correct) is preferred.
    exam_id = learning_conn.execute("SELECT exam_id FROM question WHERE id = ?", (first,)).fetchone()[0]
    for seed in range(20):
        q, total = next_question(learning_conn, exam_id=exam_id, rng=random.Random(seed))
        assert q is not None and q.id != second and total == 30
    q, _ = next_question(learning_conn, only_wrong=True, exclude=[first])
    assert q is not None and q.id == first  # only match, so exclude is ignored


def test_hints_levels_and_official_solution(learning_conn) -> None:
    q = load_question(learning_conn, qid(learning_conn, 0, 1))
    hints = build_hints(learning_conn, q)
    assert [h["level"] for h in hints][:2] == [1, 2] and max(h["level"] for h in hints) == 2
    assert "4.2" in hints[0]["text"] and all(h["generated"] for h in hints)
    # Question 30 of exam 0 has an official worked solution; give its page text.
    last = load_question(learning_conn, qid(learning_conn, 0, 30))
    doc = last.official_answers[-1]["citation"]["document_id"]
    learning_conn.execute("INSERT INTO page(document_id, page_no, text, text_method, char_count) "
                          "VALUES (?, 1, 'Spørgsmål 30: Answer 1 is correct because ...', 'pymupdf', 40)", (doc,))
    official = [h for h in build_hints(learning_conn, last) if h["level"] == 3]
    assert len(official) == 1 and official[0]["generated"] is False
    assert official[0]["citation"]["page"] == 1 and "Answer 1" in official[0]["text"]


def test_api_flow(client, learning_conn) -> None:
    r = client.get("/practice/questions", params={"topic": "4.2", "difficulty": "medium"})
    assert r.status_code == 200 and r.json()["total"] > 0
    assert client.get("/practice/questions", params={"difficulty": "nope"}).status_code == 422
    nxt = client.get("/practice/next", params={"topic": "4"}).json()
    q = nxt["question"]
    assert q is not None and "correct_option" not in q and "official_answers" not in q and q["pct_correct"] is None
    h1 = client.get(f"/practice/questions/{q['id']}/hints", params={"level": 1}).json()
    assert [h["level"] for h in h1["hints"]] == [1]
    h2 = client.get(f"/practice/questions/{q['id']}/hints", params={"level": 2}).json()
    assert {h["level"] for h in h2["hints"]} == {1, 2}
    ans = client.post("/practice/answer", json={"question_id": q["id"], "chosen_option": 6, "hints_used": 2,
                                                 "time_ms": 1234}).json()
    assert ans["status"] == "dont_know" and ans["attempt"]["score"] == 0 and ans["attempt"]["hints_used"] == 2
    assert ans["question"]["correct_option"] is not None and ans["hints"]
    listed = client.get("/practice/questions", params={"only_unanswered": False, "limit": 100}).json()
    assert next(i for i in listed["items"] if i["id"] == q["id"])["attempts"] == 1
    # Correct and wrong scoring.
    one = qid(learning_conn, 1, 1)
    assert client.post("/practice/answer", json={"question_id": one, "chosen_option": 1}).json()["attempt"]["score"] == 5
    w = client.post("/practice/answer", json={"question_id": one, "chosen_option": 3}).json()
    assert w["status"] == "wrong" and w["attempt"]["score"] == -1
    # No agreed answer: unscored.
    u = client.post("/practice/answer", json={"question_id": qid(learning_conn, 0, 30), "chosen_option": 1}).json()
    assert u["status"] == "unscored" and u["attempt"]["score"] == 0 and "Unscored" in u["note"]
    assert client.post("/practice/answer", json={"question_id": one, "chosen_option": 7}).status_code == 422
    assert client.get("/practice/questions/999999/hints").status_code == 404
