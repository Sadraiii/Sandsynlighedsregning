"""Import manager API: preview, background jobs, resolve, CSV report, summary."""
from __future__ import annotations

import csv
import io
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dtu02405.api import imports
from dtu02405.api.app import create_app
from dtu02405.config import Settings

from .conftest import EXAM_PAGES, write_pdf


@pytest.fixture()
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))


def wait_done(client: TestClient, job_id: str, timeout: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = client.get(f"/import/jobs/{job_id}").json()
        if job["state"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("import job did not finish")


def test_preview_expands_folders_classifies_and_does_not_import(client: TestClient, corpus: Path) -> None:
    r = client.post("/import/preview", json={"paths": [str(corpus)]})
    assert r.status_code == 200
    body = r.json()
    by_name = {f["filename"]: f for f in body["files"]}
    assert set(by_name) == {"eks17_12_20.pdf", "kort17_12_20.pdf", "losn16_12_04.pdf", "notes.xyz"}
    exam = by_name["eks17_12_20.pdf"]
    assert exam["supported"] and not exam["already_imported"]
    assert (exam["kind"], exam["language"], exam["exam_key"]) == ("exam", "da", "2020-12-17")
    assert exam["identifier"] == "Exam 17/12/2020" and exam["priority"] == 5 and exam["size"] > 0
    assert by_name["kort17_12_20.pdf"]["kind"] == "answer_key"
    assert not by_name["notes.xyz"]["supported"]
    assert body["totals"] == {"files": 4, "supported": 3, "unsupported": 1, "already_imported": 0, "new": 3,
                              "bytes": sum(f["size"] for f in body["files"])}
    assert client.get("/import/summary").json()["documents"] == 0  # nothing imported


def test_preview_detects_duplicates_by_content(client: TestClient, corpus: Path, tmp_path: Path) -> None:
    client.post("/import", json={"paths": [str(corpus / "eks17_12_20.pdf")]})
    copy = tmp_path / "renamed_copy.pdf"
    copy.write_bytes((corpus / "eks17_12_20.pdf").read_bytes())
    files = client.post("/import/preview", json={"paths": [str(copy), str(corpus / "kort17_12_20.pdf")]}).json()
    by_name = {f["filename"]: f for f in files["files"]}
    assert by_name["renamed_copy.pdf"]["already_imported"] and by_name["renamed_copy.pdf"]["document_id"]
    assert not by_name["kort17_12_20.pdf"]["already_imported"]
    assert by_name["renamed_copy.pdf"]["kind"] == "other"


def test_preview_rejects_missing_paths(client: TestClient, tmp_path: Path) -> None:
    assert client.post("/import/preview", json={"paths": [str(tmp_path / "nope")]}).status_code == 400
    assert client.post("/import/preview", json={"paths": []}).status_code == 400


def test_job_lifecycle_results_and_summary(client: TestClient, corpus: Path) -> None:
    r = client.post("/import/jobs", json={"paths": [str(corpus)]})
    assert r.status_code == 202
    start = r.json()
    assert start["state"] in ("running", "done") and start["total"] == 4
    job = wait_done(client, start["id"])
    assert job["state"] == "done" and job["done"] == 4 and job["current_file"] is None
    assert job["summary"] == {"imported": 3, "duplicates": 0, "unsupported": 1, "failed": 0,
                              "questions": 3, "answers": 3}
    by_name = {f["filename"]: f for f in job["files"]}
    assert by_name["notes.xyz"]["status"] == "unsupported"
    assert any("needs OCR" in i for i in by_name["losn16_12_04.pdf"]["issues"])
    assert by_name["eks17_12_20.pdf"]["path"].endswith("eks17_12_20.pdf")
    assert job["disagreements"] == []
    assert client.get("/import/jobs/latest").json()["id"] == start["id"]

    s = client.get("/import/summary").json()
    assert (s["documents"], s["questions"], s["answers"], s["needs_ocr"]) == (3, 3, 3, 1)
    assert s["open_issues"]["review"] >= 1 and s["last_job"] == job["summary"]

    # Re-running the same folder: everything is a duplicate.
    again = wait_done(client, client.post("/import/jobs", json={"paths": [str(corpus)]}).json()["id"])
    assert again["summary"]["duplicates"] == 3 and again["summary"]["imported"] == 0


def test_only_one_job_at_a_time(client: TestClient, corpus: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gate = threading.Event()
    real = imports.importer.import_file

    def slow(conn, settings, path, url=None):  # type: ignore[no-untyped-def]
        gate.wait(10)
        return real(conn, settings, path, url)

    monkeypatch.setattr(imports.importer, "import_file", slow)
    first = client.post("/import/jobs", json={"paths": [str(corpus)]}).json()
    running = client.get(f"/import/jobs/{first['id']}").json()
    assert running["state"] == "running" and running["done"] == 0
    assert running["current_file"] is not None
    busy = client.post("/import/jobs", json={"paths": [str(corpus)]})
    assert busy.status_code == 409
    gate.set()
    assert wait_done(client, first["id"])["state"] == "done"
    assert client.post("/import/jobs", json={"paths": [str(corpus)]}).status_code == 202


def test_unexpected_file_error_does_not_abort_batch(client: TestClient, corpus: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    real = imports.importer.import_file

    def flaky(conn, settings, path, url=None):  # type: ignore[no-untyped-def]
        if path.name == "kort17_12_20.pdf":
            raise RuntimeError("disk full")
        return real(conn, settings, path, url)

    monkeypatch.setattr(imports.importer, "import_file", flaky)
    job = wait_done(client, client.post("/import/jobs", json={"paths": [str(corpus)]}).json()["id"])
    assert job["state"] == "done" and job["done"] == 4
    failed = [f for f in job["files"] if f["status"] == "failed"]
    assert [f["filename"] for f in failed] == ["kort17_12_20.pdf"] and "disk full" in failed[0]["issues"][0]
    assert job["summary"]["failed"] == 1 and job["summary"]["imported"] == 2


def test_job_failure_is_reported(client: TestClient, corpus: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(conn):  # type: ignore[no-untyped-def]
        raise RuntimeError("database is locked")

    monkeypatch.setattr(imports.importer, "find_disagreements", boom)
    job = wait_done(client, client.post("/import/jobs", json={"paths": [str(corpus)]}).json()["id"])
    assert job["state"] == "failed" and "database is locked" in job["error"]
    assert job["summary"]["imported"] == 3
    assert client.get("/import/jobs/unknown").status_code == 404


def test_resolve_issue_and_csv_report(client: TestClient, corpus: Path, tmp_path: Path) -> None:
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "eks1_1_21.pdf").write_bytes(b"%PDF-1.4 not really a pdf")
    write_pdf(broken / "kort9_9_19.pdf", [["nothing useful here at all, just some words"]])
    client.post("/import", json={"paths": [str(corpus), str(broken)]})
    issues = client.get("/import/issues").json()
    assert {i["severity"] for i in issues} >= {"error", "review"}

    r = client.get("/import/report.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text.lstrip("﻿"))))
    assert len(rows) == len(issues)
    assert set(rows[0]) == {"filename", "severity", "message", "document_id", "created_at", "resolved"}
    assert rows[0]["severity"] == "error" and rows[0]["document_id"] == ""

    target = issues[0]["id"]
    assert client.post(f"/import/issues/{target}/resolve").json() == {"id": target, "resolved": True}
    assert target not in {i["id"] for i in client.get("/import/issues").json()}
    rows_after = list(csv.DictReader(io.StringIO(client.get("/import/report.csv").text.lstrip("﻿"))))
    assert len(rows_after) == len(issues) - 1
    all_rows = list(csv.DictReader(io.StringIO(
        client.get("/import/report.csv", params={"include_resolved": True}).text.lstrip("﻿"))))
    assert len(all_rows) == len(issues)
    assert client.post("/import/issues/999999/resolve").status_code == 404
    assert client.get("/import/summary").json()["failed"] == 0


def test_summary_counts_needs_ocr_and_exam_questions(client: TestClient, tmp_path: Path) -> None:
    src = tmp_path / "s"
    src.mkdir()
    write_pdf(src / "exam17_12_20.pdf", EXAM_PAGES)
    job = wait_done(client, client.post("/import/jobs", json={"paths": [str(src)]}).json()["id"])
    assert job["summary"]["questions"] == 3
    s = client.get("/import/summary").json()
    assert s["needs_ocr"] == 0 and s["questions"] == 3 and s["disagreements"] == []
