"""Classification storage, exam statistics, review queue, CLI and API, on a tiny inline library."""
from __future__ import annotations

import csv
import json

import pytest
from fastapi.testclient import TestClient

from dtu02405 import cli
from dtu02405.api.app import create_app
from dtu02405.classify import engine, store
from dtu02405.classify.stats import review_queue, topic_frequency

RULES = engine.parse_rules({
    "version": "test-1",
    "topics": {
        "4.2": [{"re": r"eksponential\w*|exponential\w*", "w": 3}],
        "4.2.memoryless": [{"re": r"hukommelsesl\w*|memoryless", "w": 2}],
        "3.5": [{"re": r"poisson\w*", "w": 3}],
        "4.1": [{"re": r"tæthed\w*|density", "w": 0.5}],
    },
    "tags": {"distribution:exponential": [{"re": r"eksponential\w*|exponential\w*", "w": 2}]},
})

# (exam_date, label, sitting, {language: [stem per question_no 1..n]})
EXAMS = [
    ("2020-12-17", "17 Dec 2020", "december", {
        "da": ["Ventetiden er eksponentialfordelt. Find middelværdien.", "Antallet er poissonfordelt.",
               "Hvad er svaret?"],
        "en": ["The waiting time is exponentially distributed. Find the mean.", "The count is Poisson.",
               "What is the answer?"],
    }),
    ("2021-05-20", "20 May 2021", "may", {
        "da": ["Ventetiden er eksponentialfordelt og hukommelsesløs.", "Find tætheden.",
               "Poissonprocessen har eksponentialfordelte ventetider."],
    }),
    ("practice-1", "Practice exam 1", "practice", {"da": ["Antallet er poissonfordelt."]}),
]


def build(conn) -> dict[tuple[str, str, int], int]:
    ids: dict[tuple[str, str, int], int] = {}
    with conn:
        for n, (date, label, sitting, langs) in enumerate(EXAMS):
            exam_id = conn.execute("INSERT INTO exam(exam_date, label, sitting) VALUES (?,?,?)",
                                   (date, label, sitting)).lastrowid
            for lang, stems in langs.items():
                doc_id = conn.execute(
                    """INSERT INTO source_document(sha256, original_filename, category, kind, language, exam_date,
                       source_priority, text_status, imported_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                    (f"{n}{lang}".ljust(64, "0"), f"eks_{date}_{lang}.pdf", "exam", "exam", lang, date, 1, "full",
                     "2026-01-01T00:00:00")).lastrowid
                for qno, stem in enumerate(stems, start=1):
                    qid = conn.execute(
                        """INSERT INTO question(exam_id, document_id, language, question_no, problem_no,
                           problem_text, stem_text, page_start, page_end) VALUES (?,?,?,?,?,?,?,?,?)""",
                        (exam_id, doc_id, lang, qno, qno, "", stem, 2, 2)).lastrowid
                    for opt in range(1, 7):
                        conn.execute("INSERT INTO answer_option(question_id, option_no, text) VALUES (?,?,?)",
                                     (qid, opt, "Ved ikke" if opt == 6 else str(opt)))
                    ids[(date, lang, qno)] = qid
    return ids


def by_code(data: dict) -> dict[str, dict]:
    return {t["code"]: t for t in data["topics"]}


def test_classify_all_writes_rule_rows(conn) -> None:
    ids = build(conn)
    report = store.classify_all(conn, RULES)
    assert report.classified == 10 and report.unmatched == 2 and report.version == "test-1"
    rows = conn.execute("SELECT DISTINCT method FROM classification").fetchall()
    assert [r[0] for r in rows] == ["rule"]
    q = ids[("2021-05-20", "da", 1)]
    roles = dict(conn.execute("""SELECT c.role, t.code FROM classification c JOIN topic t ON t.id = c.topic_id
                                 WHERE c.target_id = ?""", (q,)).fetchall())
    assert roles == {"primary": "4.2", "problem_type": "4.2.memoryless"}
    tag = conn.execute("""SELECT g.code FROM question_tag qt JOIN tag g ON g.id = qt.tag_id
                          WHERE qt.question_id = ?""", (q,)).fetchone()
    assert tag[0] == "exponential"


def test_stats_count_each_exam_question_once_and_exclude_practice(conn) -> None:
    build(conn)
    store.classify_all(conn, RULES)
    data = topic_frequency(conn)
    assert data["years"] == ["2020", "2021"]
    assert [e["exam_date"] for e in data["exams"]] == ["2020-12-17", "2021-05-20"]
    assert data["totals"] == {"2020": 3, "2021": 3}  # DA + EN of the same question count once
    assert data["unclassified"] == {"2020": 1, "2021": 0}
    assert data["needs_review"] == {"2020": 0, "2021": 2}
    assert [t["code"] for t in data["topics"]] == ["3.5", "4.2", "4.1"]
    t = by_code(data)
    assert t["4.2"]["counts"] == {"2020": 1, "2021": 1} and t["4.2"]["exams_with_topic"] == 2
    assert t["4.2"]["exam_count"] == 2 and t["4.2"]["share"] == 0.4
    assert "not evidence of a trend" in data["note"]

    strict = by_code(topic_frequency(conn, include_review=False))
    assert "4.1" not in strict and strict["3.5"]["total"] == 1

    practice = topic_frequency(conn, include_practice=True)
    assert practice["years"] == ["2020", "2021", "practice"]
    assert by_code(practice)["3.5"]["counts"]["practice"] == 1


def test_chapter_level_aggregates_sections(conn) -> None:
    build(conn)
    store.classify_all(conn, RULES)
    data = topic_frequency(conn, level="chapter")
    assert [(t["code"], t["total"]) for t in data["topics"]] == [("4", 3), ("3", 2)]
    assert by_code(data)["4"]["counts"] == {"2020": 1, "2021": 2}
    with pytest.raises(ValueError):
        topic_frequency(conn, level="problem_type")


def test_manual_classification_survives_rerun_and_wins_over_other_language(conn) -> None:
    ids = build(conn)
    store.classify_all(conn, RULES)
    queue = review_queue(conn)
    assert [(r["exam_date"], r["question_no"], r["language"]) for r in queue] == [
        ("2020-12-17", 3, "da"), ("2020-12-17", 3, "en"), ("2021-05-20", 2, "da"), ("2021-05-20", 3, "da")]
    assert queue[0]["primary"] is None and queue[0]["review_reason"] == "no rule matched"
    assert queue[2]["confidence"] < queue[3]["confidence"]
    assert queue[3]["primary"] == "3.5" and "close call" in queue[3]["review_reason"]
    assert queue[3]["stem_preview"].startswith("Poissonprocessen")

    store.set_manual(conn, ids[("2021-05-20", "da", 3)], "4.2", "4.2.memoryless")
    store.set_manual(conn, ids[("2020-12-17", "en", 2)], "4.1")  # the DA version keeps its rule label 3.5
    report = store.classify_all(conn, RULES)
    assert report.skipped_manual == 2
    methods = conn.execute("SELECT method, reviewed FROM classification WHERE target_id = ? AND role = 'primary'",
                           (ids[("2021-05-20", "da", 3)],)).fetchall()
    assert [tuple(m) for m in methods] == [("manual", 1)]
    assert [r["question_no"] for r in review_queue(conn)] == [3, 3, 2]

    t = by_code(topic_frequency(conn))
    assert t["4.2"]["counts"] == {"2020": 1, "2021": 2}
    assert t["4.1"]["counts"] == {"2020": 1, "2021": 1}
    assert "3.5" not in t
    assert topic_frequency(conn)["needs_review"] == {"2020": 0, "2021": 1}


@pytest.fixture()
def client(settings, conn, monkeypatch):
    monkeypatch.setattr(engine, "default_rules", lambda: RULES)
    ids = build(conn)
    return TestClient(create_app(settings)), ids


def test_api_endpoints(client) -> None:
    c, ids = client
    run = c.post("/classify/run").json()
    assert run["classified"] == 10 and run["classifier_version"] == "test-1"

    stats = c.get("/classify/stats", params={"level": "chapter"}).json()
    assert stats["level"] == "chapter" and stats["totals"] == {"2020": 3, "2021": 3}
    assert c.get("/classify/stats", params={"level": "week"}).status_code == 422
    assert len(c.get("/classify/review-queue").json()) == 4

    q = ids[("2021-05-20", "da", 1)]
    cl = c.get(f"/questions/{q}/classification").json()
    assert cl["primary"]["code"] == "4.2" and cl["problem_type"]["code"] == "4.2.memoryless"
    assert cl["tags"][0]["kind"] == "distribution" and cl["tags"][0]["code"] == "exponential"
    assert cl["needs_review"] is False and cl["evidence"]

    q2 = ids[("2021-05-20", "da", 2)]
    assert c.get(f"/questions/{q2}/classification").json()["needs_review"] is True
    r = c.post(f"/questions/{q2}/classification", json={"section": "4.1", "problem_type": None})
    assert r.status_code == 200 and r.json()["primary"]["method"] == "manual" and r.json()["needs_review"] is False
    assert c.post(f"/questions/{q2}/classification", json={"section": "9.9"}).status_code == 422
    assert c.post("/questions/99999/classification", json={"section": "4.1"}).status_code == 404
    assert c.get("/questions/99999/classification").status_code == 404

    tags = c.get("/classify/tags").json()
    assert {"kind": "distribution", "code": "exponential"}.items() <= next(
        t for t in tags if t["code"] == "exponential").items()


def test_cli_classify_and_stats(settings, conn, monkeypatch, capsys, tmp_path) -> None:
    monkeypatch.setattr(cli.offline, "install", lambda: None)
    monkeypatch.setattr(engine, "default_rules", lambda: RULES)
    build(conn)
    assert cli.main(["--data-dir", str(settings.data_dir), "classify"]) == 0
    assert json.loads(capsys.readouterr().out)["classified"] == 10
    out_csv = tmp_path / "stats.csv"
    assert cli.main(["--data-dir", str(settings.data_dir), "stats", "--level", "chapter", "--csv", str(out_csv)]) == 0
    printed = capsys.readouterr().out
    assert "2020" in printed and "not evidence of a trend" in printed
    rows = list(csv.reader(out_csv.open(encoding="utf-8")))
    assert rows[0] == ["code", "name", "2020", "2021", "total"]
    assert rows[1][0] == "4" and rows[1][2:] == ["1", "2", "3"]
    assert rows[-1][1:] == ["questions", "3", "3", "6"]
