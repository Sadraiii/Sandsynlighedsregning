"""Retrieval metrics over the synthetic corpus, shared by tests and ``python -m tests.search_eval``."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable

from tests.fixtures.exam_corpus import EVAL_QUERIES

Ranker = Callable[[str], list[int]]  # query -> ranked question ids


def evaluate(ids: dict[str, int], ranker: Ranker, k: int = 5) -> dict[str, dict[str, float]]:
    by_id = {v: key for key, v in ids.items()}
    recall: dict[str, list[float]] = defaultdict(list)
    hit: dict[str, list[float]] = defaultdict(list)
    order: list[float] = []
    for case in EVAL_QUERIES:
        ranked = [by_id[i] for i in ranker(case["query"]) if i in by_id]
        top = set(ranked[:k])
        exp = set(case["expected_keys"])
        recall[case["kind"]].append(len(exp & top) / len(exp))
        hit[case["kind"]].append(1.0 if exp & top else 0.0)
        if case["kind"] == "decoy":
            pos = {key: i for i, key in enumerate(ranked)}
            best_exp = min((pos[x] for x in exp if x in pos), default=10**6)
            best_bad = min((pos[x] for x in case["not_expected_keys"] if x in pos), default=10**6)
            order.append(1.0 if best_exp < best_bad else 0.0)
    out = {kind: {"n": len(r), "recall": sum(r) / len(r), "hit": sum(hit[kind]) / len(hit[kind])}
           for kind, r in recall.items()}
    allr = [x for r in recall.values() for x in r]
    out["all"] = {"n": len(allr), "recall": sum(allr) / len(allr), "hit": 0.0}
    if order:
        out["decoy_order"] = {"n": len(order), "recall": sum(order) / len(order), "hit": 0.0}
    return out


def table(name: str, m: dict[str, dict[str, float]]) -> str:
    rows = [f"{name}:"] + [f"  {kind:<12} n={v['n']:<3} recall@5={v['recall']:.2f} hit@5={v['hit']:.2f}"
                           for kind, v in m.items()]
    return "\n".join(rows)


if __name__ == "__main__":
    import sys
    import tempfile
    from pathlib import Path

    from dtu02405.db import connect
    from dtu02405.search import vectors
    from dtu02405.search.embedding import load_embedder
    from dtu02405.search.fts import search_questions
    from dtu02405.search.hybrid import hybrid_search
    from tests.fixtures.exam_corpus import build_db

    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    with tempfile.TemporaryDirectory() as tmp:
        conn = connect(Path(tmp) / "eval.sqlite3")
        ids = build_db(conn)
        emb = load_embedder(data_dir)
        vectors.build_index(conn, emb)
        print(table("keyword only (Phase 1)", evaluate(
            ids, lambda q: [r["question_id"] for r in search_questions(conn, q, limit=50)])))
        print(table("keyword + math", evaluate(ids, lambda q: [r["question_id"] for r in hybrid_search(
            conn, q, None, 50, include_pages=False, group_languages=False)["questions"]])))
        print(table(f"hybrid ({emb.model_id})", evaluate(ids, lambda q: [r["question_id"] for r in hybrid_search(
            conn, q, emb, 50, include_pages=False, group_languages=False)["questions"]])))
