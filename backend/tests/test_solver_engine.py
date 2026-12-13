"""Solver engine and API on a synthetic archive (fixture text written for the tests, not DTU material)."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dtu02405.api.app import create_app
from dtu02405.ingest.importer import import_paths
from dtu02405.solver import classify, engine

from .conftest import write_pdf

OPTS = ["1 2", "8/15", "2 2", "1/3", "3 2", "1/4", "4 2", "2/15", "5 2", "1/15", "6 2", "Ved ikke"]

EXAM = [
    ["Skriftlig prøve, 9. december 2021", "Kursus 02405 Sandsynlighedsregning", "Fortsæt på side 2"],
    ["Opgave 1",
     "En studerende tager toget til campus hver morgen.",
     "Toget er til tiden med sandsynlighed 1/3.",
     "For de tog, der er til tiden, får hun en siddeplads med sandsynlighed 1/5.",
     "Spørgsmål 1",
     "Hvad er sandsynligheden for, at toget er til tiden og hun får en siddeplads?",
     *OPTS,
     "Fortsæt på side 3"],
    ["Opgave 2",
     "Antallet af kunder i en butik er poissonfordelt med middelværdi 2.",
     "Spørgsmål 2",
     "Find variansen af antallet af kunder.",
     "1 2", "2", "2 2", "1/2", "3 2", "1/4", "4 2", "4", "5 2", "1", "6 2", "Ved ikke",
     "Slut på opgavesættet."],
]

# English twin of the same exam (same exam, same question numbers).
EXAM_EN = [
    ["Written examination, 9 December 2021", "Course 02405 Probability", "Continue on page 2"],
    ["Problem 1",
     "A student takes the train to campus every morning.",
     "The train is on time with probability 1/3.",
     "Of those trains that are on time, she gets a seat with probability 1/5.",
     "Question 1",
     "What is the probability that the train is on time and she gets a seat?",
     "1 2", "8/15", "2 2", "1/3", "3 2", "1/4", "4 2", "2/15", "5 2", "1/15", "6 2", "Do not know",
     "End of exam."],
]

# An older exam with a question of the same type, plus its worked solution.
OLD_EXAM = [
    ["Skriftlig prøve, 15. maj 2019", "Kursus 02405 Sandsynlighedsregning", "Fortsæt på side 2"],
    ["Opgave 1",
     "En maskine starter korrekt med sandsynlighed 0,9.",
     "Blandt de starter, der er korrekte, kører maskinen hele dagen med sandsynlighed 0,5.",
     "Spørgsmål 1",
     "Hvad er sandsynligheden for, at maskinen både starter korrekt og kører hele dagen?",
     "1 2", "0,45", "2 2", "0,5", "3 2", "0,9", "4 2", "0,1", "5 2", "0,4", "6 2", "Ved ikke",
     "Slut på opgavesættet."],
]

SOLUTION = [
    ["Opgave 1",
     "Lad T være at toget er til tiden og S at hun får en siddeplads.",
     "P(T og S) = P(S|T)P(T) = 1/5 * 1/3 = 1/15, så svarmulighed 5 er korrekt.",
     "Opgave 2",
     "For en poissonfordeling er variansen lig middelværdien, så svarmulighed 1 er korrekt."],
]
OLD_SOLUTION = [["Opgave 1", "0,9 * 0,5 = 0,45, så svarmulighed 1 er korrekt."]]

PASTED = ("Opgave 1 En studerende tager toget til campus hver morgen. Toget er til tiden med sandsynlighed 1/3. "
          "For de tog, der er til tiden, får hun en siddeplads med sandsynlighed 1/5. Spørgsmål 1 Hvad er "
          "sandsynligheden for, at toget er til tiden og hun får en siddeplads? "
          "1 2 8/15 2 2 1/3 3 2 1/4 4 2 2/15 5 2 1/15 6 2 Ved ikke")
PARAPHRASE = ("Bussen kommer til tiden med sandsynlighed 1/4. For de busser, der kommer til tiden, "
              "er chaufføren glad med sandsynlighed 2/7. Find sandsynligheden for begge dele.")


def _corpus(tmp_path: Path, key_answers: list[str], solution: bool = True) -> Path:
    src = tmp_path / "src"
    src.mkdir()
    write_pdf(src / "eks9_12_21.pdf", EXAM)
    write_pdf(src / "exam9_12_21.pdf", EXAM_EN)
    write_pdf(src / "kort9_12_21.pdf", [["Eksamen 9. december 2021", "Spørgsmål", "1", "2", "3", "Svar", *key_answers, "2"]])
    if solution:
        write_pdf(src / "losn9_12_21.pdf", SOLUTION)
    write_pdf(src / "eks15_5_19.pdf", OLD_EXAM)
    write_pdf(src / "losn15_5_19.pdf", OLD_SOLUTION)
    return src


@pytest.fixture()
def archive(conn, settings, tmp_path: Path):
    import_paths(conn, settings, [_corpus(tmp_path, ["5", "1"])])
    return conn


def _qid(conn, date: str, no: int, lang: str = "da") -> int:
    return conn.execute(
        "SELECT q.id FROM question q JOIN exam e ON e.id = q.exam_id "
        "WHERE e.exam_date = ? AND q.question_no = ? AND q.language = ?", (date, no, lang)).fetchone()[0]


def test_pasted_exam_question_is_matched_solved_and_checked(archive) -> None:
    out = engine.solve(archive, PASTED)
    qid = _qid(archive, "2021-12-09", 1)
    m = out["match"]
    assert m and m["question_id"] == qid and m["confidence"] in ("exact", "likely")
    assert out["source_page"]["filename"] == "eks9_12_21.pdf" and out["source_page"]["page"] == 2
    assert out["template"]["id"] == "conditional.multiplication_rule"
    assert out["candidates"][0]["cues"]
    s = out["sections"]
    assert s["B"]["complete"] and {g["symbol"] for g in s["B"]["givens"]} == {"P(A)", "P(B|A)"}
    assert all(g["quote"] in PASTED for g in s["B"]["givens"])
    assert s["C"]["items"] and s["D"]["formulas"][0]["origin"] == "course_source"
    assert any(p["filename"] == "losn9_12_21.pdf" and "1/15" in p["text"] and p["origin"] == "official_solution"
               for p in s["E"]["official"])
    assert s["E"]["steps"][-1]["value"]["text"] == "1/15"
    f = s["F"]
    assert f["result"]["value"]["text"] == "1/15" and f["result"]["matched_option"] == 5
    assert f["official_answer"]["option"] == 5 and f["agreement"] == "agrees"
    assert f["traps"] and all(t["origin"] == "method_template" for t in f["traps"])
    similar = s["G"]["similar"]
    en_twin = _qid(archive, "2021-12-09", 1, "en")
    assert qid not in {x["question_id"] for x in similar} and en_twin not in {x["question_id"] for x in similar}
    old = next(x for x in similar if x["question_id"] == _qid(archive, "2019-05-15", 1))
    assert old["same_type"] and old["official_answer"] == 1 and old["solution"]["filename"] == "losn15_5_19.pdf"
    assert similar[0]["same_type"]
    assert not any("does not match the official answer" in w for w in out["warnings"])


def test_question_id_and_template_override(archive) -> None:
    qid = _qid(archive, "2021-12-09", 1)
    out = engine.solve(archive, "toget", question_id=qid)
    assert out["match"]["question_id"] == qid and out["match"]["options"][4]["text"] == "1/15"
    assert out["sections"]["F"]["official_answer"]["option"] == 5
    forced = engine.solve(archive, PARAPHRASE, template_id="conditional.multiplication_rule")
    assert forced["template"]["id"] == "conditional.multiplication_rule"
    assert "chosen manually" in forced["sections"]["A"]["items"][0]["text"]
    with pytest.raises(engine.NotFound):
        engine.solve(archive, PASTED, template_id="no.such.template")
    with pytest.raises(engine.NotFound):
        engine.solve(archive, PASTED, question_id=999_999)


def test_unmatched_paraphrase_still_gets_method_and_result(archive) -> None:
    out = engine.solve(archive, PARAPHRASE)
    assert out["match"] is None and out["source_page"] is None
    assert out["template"]["id"] == "conditional.multiplication_rule"
    f = out["sections"]["F"]
    assert f["result"]["value"]["text"] == "1/14" and f["result"]["matched_option"] is None
    assert f["agreement"] == "no_official" and f["official_answer"] is None
    assert out["sections"]["E"]["official"] == []


def test_gibberish_has_no_template_and_no_error(archive) -> None:
    out = engine.solve(archive, "qwzx plorb 77 vrrk")
    assert out["template"] is None and out["candidates"] == []
    assert out["sections"]["E"]["steps"] == [] and out["sections"]["C"]["items"] == []
    assert out["sections"]["F"]["agreement"] == "not_computed"
    assert "not recognised" in out["sections"]["A"]["items"][0]["text"] and out["warnings"]


def test_wrong_official_answer_is_reported_as_disagreement(conn, settings, tmp_path: Path) -> None:
    import_paths(conn, settings, [_corpus(tmp_path, ["3", "1"], solution=False)])
    out = engine.solve(conn, PASTED)
    f = out["sections"]["F"]
    assert f["official_answer"]["option"] == 3 and f["result"]["matched_option"] == 5
    assert f["agreement"] == "disagrees"
    assert "official answer stands" in out["warnings"][0]


def test_template_exception_becomes_warning(archive, monkeypatch) -> None:
    from dataclasses import replace

    from dtu02405.solver.templates import ALL

    def boom(_):
        raise ValueError("bug")
    broken = replace(ALL[0], solve=boom)
    monkeypatch.setattr(classify, "all_templates", lambda: (broken,))
    out = engine.solve(archive, PARAPHRASE)
    assert out["sections"]["E"]["steps"] == [] and out["sections"]["F"]["agreement"] == "not_computed"
    assert any("failed while computing" in w for w in out["warnings"])


def test_rank_uses_archive_classification(archive) -> None:
    qid = _qid(archive, "2021-12-09", 1)
    plain = classify.rank("toget", qid, archive)
    topic = archive.execute("SELECT id FROM topic WHERE code = '1.4'").fetchone()
    if topic is None:
        pytest.skip("taxonomy has no 1.4 topic")
    archive.execute("INSERT INTO classification(target_type, target_id, topic_id, method) VALUES ('question', ?, ?, 'manual')",
                    (qid, topic[0]))
    boosted = classify.rank("toget", qid, archive)
    top = boosted[0]
    assert top.id == "conditional.multiplication_rule" and "archive classification: 1.4" in top.cues
    assert (plain[0].score if plain else 0) < top.score


def test_api_solve_and_templates(settings, tmp_path: Path) -> None:
    client = TestClient(create_app(settings))
    assert client.post("/import", json={"paths": [str(_corpus(tmp_path, ["5", "1"]))]}).status_code == 200
    r = client.post("/solve", json={"text": PASTED})
    assert r.status_code == 200
    body = r.json()
    assert body["sections"]["F"]["agreement"] == "agrees" and body["sections"]["F"]["result"]["matched_option"] == 5
    assert set(body) == {"input", "match", "source_page", "candidates", "template", "sections", "warnings"}
    templates = client.get("/solver/templates").json()
    assert any(t["id"] == "conditional.multiplication_rule" for t in templates)
    assert set(templates[0]) == {"id", "name_en", "name_da", "topic_code"}
    assert client.post("/solve", json={"text": PASTED, "question_id": 999999}).status_code == 404
    assert client.post("/solve", json={"text": PASTED, "template_id": "nope"}).status_code == 404
    assert client.post("/solve", json={"text": ""}).status_code == 422
    assert client.post("/solve", json={"text": "x" * 20001}).status_code == 422
    qid = body["match"]["question_id"]
    detail = client.get(f"/questions/{qid}").json()
    assert detail["solution_pages"] and detail["solution_pages"][0]["filename"] == "losn9_12_21.pdf"
    assert client.get("/questions/999999").status_code == 404


def test_problem_type_classification_reaches_the_solver(archive) -> None:
    """A taxonomy problem-type row (as the Phase 2 classifier writes them) boosts and is shown in A."""
    conn = archive
    qid = _qid(conn, "2021-12-09", 1)
    topic = conn.execute("SELECT id FROM topic WHERE code = '1.4.tree_diagram'").fetchone()
    assert topic is not None
    conn.execute("INSERT INTO classification (target_type, target_id, topic_id, role, method, confidence) "
                 "VALUES ('question', ?, ?, 'primary', 'manual', 1.0)", (qid, topic["id"]))
    r = engine.solve(conn, "x", question_id=qid)
    assert any("1.4.tree_diagram" in i["text"] and i["origin"] == "course_source"
               for i in r["sections"]["A"]["items"])
    assert r["template"]["id"] == "conditional.multiplication_rule"
    assert "archive classification: 1.4.tree_diagram" in r["candidates"][0]["cues"]
