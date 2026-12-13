from dtu02405.db import SCHEMA_VERSION
from dtu02405.learning.attempts import record_attempt
from dtu02405.learning.questions import load_question
from dtu02405.learning.scoring import score


def test_scoring_rules() -> None:
    assert score(3, 3) == 5
    assert score(2, 3) == -1
    assert score(6, 3) == 0
    assert score(None, 3) == 0
    assert score(2, None) == 0


def test_schema_v2_and_question_loader(learning_conn) -> None:
    assert learning_conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == SCHEMA_VERSION >= 2
    qid = learning_conn.execute("SELECT id FROM question WHERE question_no = 1 LIMIT 1").fetchone()[0]
    q = load_question(learning_conn, qid)
    assert q is not None and q.correct_option == 1 and q.difficulty == "medium" and len(q.options) == 6
    last = learning_conn.execute("SELECT id FROM question WHERE question_no = 30 ORDER BY id LIMIT 1").fetchone()[0]
    assert load_question(learning_conn, last).correct_option is None  # disagreeing sources
    a = record_attempt(learning_conn, question_id=qid, mode="practice", chosen_option=2, correct_option=1)
    assert a["score"] == -1 and a["is_correct"] is False
