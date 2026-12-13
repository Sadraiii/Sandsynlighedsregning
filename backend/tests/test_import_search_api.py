import socket
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dtu02405 import offline
from dtu02405.api.app import create_app
from dtu02405.ingest.importer import import_paths
from dtu02405.search.fts import fts_query, search_pages, search_questions

PASTED = ("En pendler har observeret, at for de morgentog, der kommer til tiden, er der en "
          "sandsynlighed p˚a 1 5 for at finde en siddeplads")


def test_import_links_questions_answers_and_flags_scans(conn, settings, corpus: Path) -> None:
    report = import_paths(conn, settings, [corpus])
    by_name = {f.filename: f for f in report.files}
    assert by_name["eks17_12_20.pdf"].questions == 3
    assert by_name["kort17_12_20.pdf"].answers == 3
    assert by_name["notes.xyz"].status == "unsupported"
    assert any("needs OCR" in i for i in by_name["losn16_12_04.pdf"].issues)
    assert report.disagreements == []
    # Re-import is idempotent.
    again = import_paths(conn, settings, [corpus])
    assert again.count("imported") == 0 and again.count("duplicate") == 3


def test_pasted_question_finds_exam_question_with_official_answer(conn, settings, corpus: Path) -> None:
    import_paths(conn, settings, [corpus])
    hits = search_questions(conn, PASTED)
    top = hits[0]
    assert (top["exam"]["date"], top["question_no"]) == ("2020-12-17", 1)
    assert top["citation"] == {"document_id": top["citation"]["document_id"], "filename": "eks17_12_20.pdf",
                               "page": 2}
    assert [a["option"] for a in top["official_answers"]] == [5]
    assert search_pages(conn, "eksponentialfordelt")[0]["page"] == 3


def test_short_queries_use_and_long_queries_use_or() -> None:
    assert fts_query("eksponential rate") == '"eksponential" AND "rate"'
    assert " OR " in (fts_query(PASTED) or "")
    assert fts_query("1 2 og") is None


def test_api_search_question_and_file(settings, corpus: Path) -> None:
    client = TestClient(create_app(settings))
    r = client.post("/import", json={"paths": [str(corpus)]})
    assert r.status_code == 200 and r.json()["questions"] == 3
    res = client.get("/search", params={"q": PASTED}).json()
    qid = res["questions"][0]["question_id"]
    q = client.get(f"/questions/{qid}").json()
    assert q["options"][4] == {"option_no": 5, "text": "1/15"}
    assert q["official_answers"][0]["provenance"] == "official_answer_key"
    doc_id = q["citation"]["document_id"]
    f = client.get(f"/documents/{doc_id}/file")
    assert f.status_code == 200 and f.content.startswith(b"%PDF")
    assert client.get(f"/documents/{doc_id}/pages/2").json()["text"].startswith("Opgave 1")
    exams = client.get("/exams").json()
    assert exams[0]["questions"] == 3 and exams[0]["answered"] == 3
    issues = client.get("/import/issues").json()
    assert any(i["filename"] == "losn16_12_04.pdf" for i in issues)
    check = client.get("/self-check").json()
    assert check["checks"]["original_files_present"] and check["counts"]["topic"] > 30


def test_offline_guard_blocks_outbound_but_allows_loopback() -> None:
    offline.install()
    try:
        s = socket.socket()
        with pytest.raises(offline.NetworkBlocked):
            s.connect(("93.184.215.14", 80))
        s.close()
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen()
        c = socket.socket()
        c.connect(srv.getsockname())
        c.close()
        srv.close()
    finally:
        offline.uninstall()
