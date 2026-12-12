"""Hybrid search, the vector/math index and similar-question search on the synthetic Danish corpus."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from dtu02405.api.app import create_app
from dtu02405.db import connect
from dtu02405.search import vectors
from dtu02405.search.embedding import HashingEmbedder
from dtu02405.search.fts import search_questions
from dtu02405.search.hybrid import (SearchFilters, concept_similarity, fuse, hybrid_search, method_verdict,
                                    similar_questions, similar_to_text)
from tests.fixtures.exam_corpus import METHODS, QUESTION_BY_KEY, build_db
from tests.search_eval import evaluate


@pytest.fixture(scope="module")
def indexed(tmp_path_factory):
    conn = connect(tmp_path_factory.mktemp("hybrid") / "lib.sqlite3")
    ids = build_db(conn)
    emb = HashingEmbedder()
    report = vectors.build_index(conn, emb)
    yield conn, ids, emb, report
    conn.close()


def _keys(ids, items):
    by_id = {v: k for k, v in ids.items()}
    return [by_id[i["question_id"]] for i in items]


def test_index_covers_questions_and_pages(indexed):
    conn, ids, emb, report = indexed
    assert report.embedded == report.chunks == report.added
    st = vectors.status(conn, emb.model_id)
    assert st["up_to_date"] and st["indexed_questions"] == len(ids)
    assert vectors.status(conn, "some-other-model")["up_to_date"] is False


def test_index_is_incremental(tmp_path):
    conn = connect(tmp_path / "x.sqlite3")
    ids = build_db(conn)
    emb = HashingEmbedder()
    vectors.build_index(conn, emb)
    again = vectors.build_index(conn, emb)
    assert (again.added, again.updated, again.removed, again.embedded) == (0, 0, 0, 0)
    conn.execute("UPDATE question SET stem_text = stem_text || ' Ny tekst.' WHERE id = ?", (ids["2008_q02_da"],))
    conn.execute("DELETE FROM answer_option WHERE question_id = ?", (ids["2010_q05_da"],))
    conn.execute("DELETE FROM question WHERE id = ?", (ids["2010_q05_da"],))
    conn.commit()
    r = vectors.build_index(conn, emb)
    assert (r.updated, r.removed, r.embedded) == (1, 1, 1)


def test_split_page_windows_overlap_and_cover_text():
    text = " ".join(f"ord{i}" for i in range(600))
    parts = vectors.split_page(text, size=500, overlap=100)
    assert len(parts) > 1 and all(len(t) <= 500 for _, t in parts)
    assert parts[0][1].startswith("ord0") and parts[-1][1].endswith("ord599")
    assert parts[1][0] < parts[0][0] + len(parts[0][1])  # windows overlap


def test_hybrid_beats_keyword_baseline_on_danish_eval(indexed):
    conn, ids, emb, _ = indexed
    base = evaluate(ids, lambda q: [r["question_id"] for r in search_questions(conn, q, limit=50)])
    hyb = evaluate(ids, lambda q: [r["question_id"] for r in hybrid_search(
        conn, q, emb, 50, include_pages=False, group_languages=False)["questions"]])
    assert hyb["all"]["recall"] >= base["all"]["recall"] + 0.05
    for kind in ("pasted", "short", "decoy", "paraphrase", "cross_lang"):
        assert hyb[kind]["recall"] >= base[kind]["recall"], kind
    assert hyb["pasted"]["recall"] == 1.0
    assert hyb["decoy_order"]["recall"] == 1.0  # the right method always outranks the look-alike


def test_keyword_and_math_only_without_embedder(indexed):
    conn, ids, _, _ = indexed
    res = hybrid_search(conn, "eksponentialfordelt hukommelsesløs", None, 5)
    assert res["engines"] == ["keyword", "math"]
    assert QUESTION_BY_KEY[_keys(ids, res["questions"])[0]]["method"] == "exp_memoryless"


def test_result_explains_match_and_groups_languages(indexed):
    conn, ids, emb, _ = indexed
    res = hybrid_search(conn, "Motor 1 har kørt i 4 år. Sandsynlighed for mindst 2 år mere? eksponentialfordelt",
                        emb, 5)
    top = res["questions"][0]
    assert "concept:memoryless" in res["concepts"]
    assert {"keyword", "semantic"} <= set(top["match"]["engines"])
    assert "concept:memoryless" in top["match"]["shared_concepts"]
    assert top["official_answers"] and top["citation"]["page"] >= 1
    assert top["topics"][0]["code"] == "4.2"
    # The English twin of a Danish question is folded into also_in, not listed twice.
    seen = {(q["exam"]["id"], q["question_no"]) for q in res["questions"]}
    assert len(seen) == len(res["questions"])
    assert any(a["language"] == "en" for q in res["questions"] for a in q["also_in"])


def test_filters_topic_year_language_and_concepts(indexed):
    conn, ids, emb, _ = indexed
    q = "sandsynlighed middelværdi fordeling"
    ch4 = hybrid_search(conn, q, emb, 20, SearchFilters(topics=["4"]))["questions"]
    assert ch4 and all(any(t["code"].startswith("4") for t in r["topics"]) for r in ch4)
    recent = hybrid_search(conn, q, emb, 20, SearchFilters(year_from=2019))["questions"]
    assert recent and all(int(r["exam"]["date"][:4]) >= 2019 for r in recent)
    en = hybrid_search(conn, "probability", emb, 20, SearchFilters(language="en"), group_languages=False)
    assert en["questions"] and all(r["language"] == "en" for r in en["questions"])
    poi = hybrid_search(conn, q, emb, 20, SearchFilters(concepts=["concept:poisson_process"]))["questions"]
    assert all("poisson" in QUESTION_BY_KEY[k]["method"] for k in _keys(ids, poi))
    pages = hybrid_search(conn, "Poisson process", emb, 5, SearchFilters(kinds=["slides"]))
    assert pages["questions"] == [] and pages["pages"] and all(p["kind"] == "slides" for p in pages["pages"])


def test_similar_questions_finds_same_method_in_other_years(indexed):
    conn, ids, emb, _ = indexed
    hits = total = 0
    for method, keys in METHODS.items():
        for key in keys:
            q = QUESTION_BY_KEY[key]
            others = [k for k in keys if QUESTION_BY_KEY[k]["exam_date"] != q["exam_date"]]
            if q["language"] != "da" or not others:
                continue
            res = similar_questions(conn, ids[key], emb, 5)["results"]
            assert all(r["exam"]["date"] != q["exam_date"] for r in res)  # never its own sitting
            total += 1
            hits += bool(res) and QUESTION_BY_KEY[_keys(ids, res[:1])[0]]["method"] == method
    assert hits / total >= 0.85, (hits, total)


def test_similar_flags_same_keywords_different_method(indexed):
    conn, ids, emb, _ = indexed
    res = similar_questions(conn, ids["2008_q02_da"], emb, 10)["results"]  # exponential, memoryless
    by_key = dict(zip(_keys(ids, res), res))
    same = [k for k, r in by_key.items() if r["method_check"]["verdict"] == "same_method"]
    assert same and all(QUESTION_BY_KEY[k]["method"] == "exp_memoryless" for k in same[:2])
    mean = [r for k, r in by_key.items() if QUESTION_BY_KEY[k]["method"] == "exp_mean"]
    assert mean and all(r["method_check"]["verdict"] != "same_method" for r in mean)


def test_similar_to_pasted_text(indexed):
    conn, ids, emb, _ = indexed
    res = similar_to_text(conn, "Kunder ankommer ifølge en Poisson-proces med intensitet 4 pr. time. "
                                "Hvad er sandsynligheden for præcis 3 kunder på en halv time?", emb, 3)
    assert QUESTION_BY_KEY[_keys(ids, res["results"][:1])[0]]["method"] == "poisson_process_count"
    assert res["results"][0]["method_check"]["verdict"] == "same_method"


def test_method_verdict_rules():
    assert method_verdict(["4.2"], ["5.4"], ["dist:exponential"], ["dist:exponential"])["verdict"] == "different_method"
    assert method_verdict([], [], ["dist:exponential", "concept:memoryless"],
                          ["dist:exponential", "concept:memoryless"])["verdict"] == "same_method"
    assert method_verdict([], [], ["dist:exponential", "concept:memoryless"],
                          ["dist:exponential"])["verdict"] != "same_method"
    assert concept_similarity([], ["dist:normal"]) == 0.0


def test_rrf_fusion_rewards_agreement():
    fused = fuse({"keyword": [(1, 5.0), (2, 4.0)], "semantic": [(2, 0.9), (3, 0.8)]})
    assert max(fused.values(), key=lambda f: f.score).target_id == 2
    assert fused[2].ranks == {"keyword": 2, "semantic": 1}


def test_api_hybrid_search_similar_status_and_self_check(settings, corpus):
    client = TestClient(create_app(settings))
    r = client.post("/import", json={"paths": [str(corpus)]}).json()
    assert r["search_index"]["chunks"] > 0
    res = client.get("/search", params={"q": "ventetiden eksponentialfordelt middelværdi"}).json()
    assert res["mode"] == "hybrid" and res["index"]["up_to_date"]
    top = res["questions"][0]
    assert top["question_no"] in (2, 3) and "dist:exponential" in res["concepts"]
    kw = client.get("/search", params={"q": "ventetiden", "mode": "keyword"}).json()
    assert kw["mode"] == "keyword" and kw["questions"]
    sim = client.get(f"/questions/{top['question_id']}/similar").json()
    assert sim["question_id"] == top["question_id"]
    assert client.get("/questions/999999/similar").status_code == 404
    st = client.post("/search/similar", json={"text": "Find variansen af en eksponentialfordelt ventetid"}).json()
    assert "op:variance" in st["concepts"]
    status = client.get("/search/status").json()
    assert status["model_id"] == "hashing-ngram-v1" and status["semantic_model"] is False
    check = client.get("/self-check").json()
    assert check["checks"]["search_index_current"] and check["search"]["index"]["chunks"] > 0
