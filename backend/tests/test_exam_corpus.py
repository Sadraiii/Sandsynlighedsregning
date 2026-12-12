"""Sanity checks for the synthetic exam corpus and a printed BM25 baseline."""
from __future__ import annotations

import json
from collections import defaultdict
from importlib import resources

import pytest

from dtu02405.db import connect
from dtu02405.search.fts import search_questions
from tests.fixtures.exam_corpus import EVAL_QUERIES, PAGES, QUESTION_BY_KEY, QUESTIONS, build_db, page_ids

TOPIC_CODES = {t["code"] for t in json.loads(
    resources.files("dtu02405.seed").joinpath("taxonomy.json").read_text(encoding="utf-8"))["topics"]}


@pytest.fixture()
def corpus(tmp_path):
    conn = connect(tmp_path / "corpus.sqlite3")
    ids = build_db(conn)
    yield conn, ids
    conn.close()


def _top_keys(conn, ids, query: str, k: int = 5) -> list[str]:
    by_id = {v: key for key, v in ids.items()}
    return [by_id[r["question_id"]] for r in search_questions(conn, query, limit=k)]


def test_corpus_definitions_are_consistent():
    keys = [q["key"] for q in QUESTIONS]
    assert len(keys) == len(set(keys))
    assert len({(q["exam_date"], q["language"], q["question_no"]) for q in QUESTIONS}) == len(QUESTIONS)
    for q in QUESTIONS:
        assert q["topic"] in TOPIC_CODES, q["key"]
        assert len(q["options"]) == 6 and q["options"][5] in ("Ved ikke", "Do not know")
        assert 1 <= q["answer"] <= 5
    for p in PAGES:
        assert p["topic"] in TOPIC_CODES, p["key"]
    for case in EVAL_QUERIES:
        assert case["expected_keys"], case["query"][:40]
        for key in case["expected_keys"] + case.get("not_expected_keys", []):
            assert key in QUESTION_BY_KEY, key
    # answers per question number must agree across languages of the same sitting
    seen: dict[tuple[str, int], int] = {}
    for q in QUESTIONS:
        assert seen.setdefault((q["exam_date"], q["question_no"]), q["answer"]) == q["answer"], q["key"]


def test_build_db_counts(corpus):
    conn, ids = corpus
    n = len(QUESTIONS)
    assert len(ids) == n and len(ids.pages) == len(PAGES)
    assert page_ids(conn) == ids.pages
    one = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
    assert one("SELECT COUNT(*) FROM question") == n
    assert one("SELECT COUNT(*) FROM answer_option") == 6 * n
    assert one("SELECT COUNT(*) FROM classification WHERE target_type='question' AND reviewed=1") == n
    assert one("SELECT COUNT(DISTINCT exam_date) FROM exam") == len({q["exam_date"] for q in QUESTIONS})
    assert one("SELECT COUNT(*) FROM official_answer") == len({(q["exam_date"], q["question_no"]) for q in QUESTIONS})
    assert one("SELECT COUNT(*) FROM question_fts") == n
    assert one("SELECT COUNT(*) FROM page_fts") == one("SELECT COUNT(*) FROM page")
    row = conn.execute(
        """SELECT t.code FROM classification c JOIN topic t ON t.id = c.topic_id
           WHERE c.target_type='question' AND c.target_id=?""", (ids["2008_q02_da"],)).fetchone()
    assert row[0] == "4.2"


@pytest.mark.parametrize("case", [c for c in EVAL_QUERIES if c["kind"] in ("short", "pasted")],
                         ids=lambda c: c["kind"] + ":" + c["expected_keys"][0])
def test_existing_fts_finds_short_and_pasted(corpus, case):
    conn, ids = corpus
    top = _top_keys(conn, ids, case["query"])
    assert set(case["expected_keys"]) & set(top), (case["query"][:80], top)


def test_print_bm25_baseline(corpus):
    """Not an assertion: the recall@5 a new search has to beat. Run with -s to see it."""
    conn, ids = corpus
    recall: dict[str, list[float]] = defaultdict(list)
    hit: dict[str, list[float]] = defaultdict(list)
    order: list[float] = []
    for case in EVAL_QUERIES:
        ranked = _top_keys(conn, ids, case["query"], k=50)
        top5 = set(ranked[:5])
        exp = set(case["expected_keys"])
        recall[case["kind"]].append(len(exp & top5) / len(exp))
        hit[case["kind"]].append(1.0 if exp & top5 else 0.0)
        if case["kind"] == "decoy":
            pos = {k: i for i, k in enumerate(ranked)}
            best_exp = min((pos[k] for k in exp if k in pos), default=10**6)
            best_bad = min((pos[k] for k in case["not_expected_keys"] if k in pos), default=10**6)
            order.append(1.0 if best_exp < best_bad else 0.0)
    print("\nBM25 baseline (search_questions):")
    for kind in recall:
        r, h = recall[kind], hit[kind]
        print(f"  {kind:<11} n={len(r):<3} recall@5={sum(r)/len(r):.2f} hit@5={sum(h)/len(h):.2f}")
    if order:
        print(f"  decoy expected-above-decoy rate={sum(order)/len(order):.2f}")
