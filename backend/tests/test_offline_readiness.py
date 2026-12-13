"""Offline guard hardening, readiness report and their API/CLI."""
from __future__ import annotations

import os
import socket
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dtu02405 import offline
from dtu02405.api.app import create_app
from dtu02405.cli import main
from dtu02405.ingest import store
from dtu02405.ingest.importer import import_paths
from dtu02405.search import vectors
from dtu02405.search.embedding import HashingEmbedder
from dtu02405.readiness import render_markdown, run_readiness

REMOTE_IP = "93.184.216.34"


@pytest.fixture()
def guard():
    offline.reset_blocked_attempts()
    offline.install()
    try:
        yield
    finally:
        offline.uninstall()
        offline.reset_blocked_attempts()


@pytest.fixture()
def library(conn, settings, corpus: Path):
    import_paths(conn, settings, [corpus])
    # The CLI import also builds the search index; /self-check reports it as stale otherwise.
    vectors.build_index(conn, HashingEmbedder())
    return settings


def _status(report: dict, cid: str) -> str:
    return next(c["status"] for c in report["checks"] if c["id"] == cid)


def _check(report: dict, cid: str) -> dict:
    return next(c for c in report["checks"] if c["id"] == cid)


# --- offline guard -------------------------------------------------------------------------------

def test_guard_blocks_create_connection_and_dns(guard) -> None:
    with pytest.raises(offline.NetworkBlocked):
        socket.create_connection((REMOTE_IP, 80), timeout=1)
    with pytest.raises(offline.NetworkBlocked):
        socket.getaddrinfo("example.com", 443)
    with pytest.raises(offline.NetworkBlocked):
        socket.gethostbyname("example.com")
    s = socket.socket()
    with pytest.raises(offline.NetworkBlocked):
        s.connect_ex((REMOTE_IP, 80))
    s.close()
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    with pytest.raises(offline.NetworkBlocked):
        u.sendto(b"x", (REMOTE_IP, 53))
    u.close()
    blocked = offline.blocked_attempts()
    assert blocked["count"] == 5
    assert [r["kind"] for r in blocked["recent"]] == [
        "create_connection", "getaddrinfo", "gethostbyname", "connect_ex", "sendto"]
    assert REMOTE_IP in blocked["recent"][0]["target"]


def test_guard_allows_loopback(guard) -> None:
    assert socket.getaddrinfo("localhost", 80)
    assert socket.getaddrinfo("127.0.0.1", 80)
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    port = srv.getsockname()[1]
    c = socket.create_connection(("127.0.0.1", port), timeout=2)
    c.close()
    c2 = socket.socket()
    assert c2.connect_ex(("127.0.0.1", port)) == 0
    c2.close()
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    u.sendto(b"x", ("127.0.0.1", port))
    u.close()
    srv.close()
    assert offline.blocked_attempts()["count"] == 0


def test_guard_sets_env_and_uninstall_restores_everything(monkeypatch) -> None:
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.setenv("NO_PROXY", "intranet.local")
    originals = (socket.socket.connect, socket.socket.connect_ex, socket.socket.sendto,
                 socket.create_connection, socket.getaddrinfo, socket.gethostbyname)
    offline.install()
    offline.install()  # idempotent
    assert os.environ["HF_HUB_OFFLINE"] == "1" and os.environ["TRANSFORMERS_OFFLINE"] == "1"
    assert os.environ["NO_PROXY"].startswith("intranet.local,") and "127.0.0.1" in os.environ["NO_PROXY"]
    assert socket.getaddrinfo is not originals[4]
    offline.uninstall()
    assert (socket.socket.connect, socket.socket.connect_ex, socket.socket.sendto,
            socket.create_connection, socket.getaddrinfo, socket.gethostbyname) == originals
    assert "HF_HUB_OFFLINE" not in os.environ
    assert os.environ["NO_PROXY"] == "intranet.local"
    assert not offline.is_installed()


# --- readiness -----------------------------------------------------------------------------------

def test_readiness_on_imported_library(guard, library) -> None:
    report = run_readiness(library)
    assert report["generated_at"] and report["counts"]["question"] == 3
    for cid in ("offline_guard", "database", "full_text_index", "original_files", "exam_archive",
                "disk_space", "app_version"):
        assert _status(report, cid) == "ok", _check(report, cid)
    fts = _check(report, "full_text_index")["details"]
    assert fts["page_fts"]["rows"] == fts["page_fts"]["indexed"] == report["counts"]["page"]
    assert fts["question_fts"]["probe_hits"] == 1
    # The synthetic corpus contains a scanned file, so OCR is a warning, not a failure.
    ocr = _check(report, "ocr_pages")
    assert ocr["status"] == "warn" and ocr["details"]["files"][0]["filename"] == "losn16_12_04.pdf"
    assert ocr["details"]["pages"] == 3
    assert report["status"] in ("ok", "warn") and report["ok"]
    full = run_readiness(library, full=True)
    assert _status(full, "original_files") == "ok"
    assert _check(full, "database")["details"]["quick_check"] == ["ok"]
    md = render_markdown(full)
    assert md.startswith("# Pre-exam readiness report") and "| Original files | OK |" in md


def test_readiness_fails_without_guard(library) -> None:
    assert not offline.is_installed()
    report = run_readiness(library)
    assert _status(report, "offline_guard") == "fail" and report["status"] == "fail"


def test_readiness_reports_unanswered_questions(guard, conn, settings, tmp_path: Path) -> None:
    from tests.conftest import EXAM_PAGES, write_pdf

    src = tmp_path / "only_exam"
    src.mkdir()
    write_pdf(src / "eks17_12_20.pdf", EXAM_PAGES)
    import_paths(conn, settings, [src])
    ex = _check(run_readiness(settings), "exam_archive")
    assert ex["status"] == "warn"
    assert ex["details"]["unanswered_by_exam"] == {"17 Dec 2020": [1, 2, 3]}


def _stored(settings, conn, filename: str) -> Path:
    sha = conn.execute("SELECT sha256 FROM source_document WHERE original_filename = ?", (filename,)).fetchone()[0]
    path = store.find(settings.store_dir, sha)
    assert path is not None
    return path


def test_readiness_fails_when_original_deleted(guard, library, conn) -> None:
    path = _stored(library, conn, "kort17_12_20.pdf")
    path.chmod(0o644)
    path.unlink()
    report = run_readiness(library)
    orig = _check(report, "original_files")
    assert orig["status"] == "fail" and report["status"] == "fail"
    assert [m["filename"] for m in orig["details"]["missing"]] == ["kort17_12_20.pdf"]


def test_full_mode_catches_hash_mismatch(guard, library, conn) -> None:
    path = _stored(library, conn, "eks17_12_20.pdf")
    path.chmod(0o644)
    data = bytearray(path.read_bytes())
    data[-10] ^= 0xFF  # same size, different bytes
    path.write_bytes(bytes(data))
    assert _status(run_readiness(library), "original_files") == "ok"  # fast mode: size only
    orig = _check(run_readiness(library, full=True), "original_files")
    assert orig["status"] == "fail"
    assert orig["details"]["hash_mismatch"][0]["filename"] == "eks17_12_20.pdf"


def test_fts_count_mismatch_fails(guard, library, conn) -> None:
    rowid = conn.execute("SELECT id FROM page ORDER BY id LIMIT 1").fetchone()[0]
    with conn:
        conn.execute("DELETE FROM page_fts WHERE rowid = ?", (rowid,))
    assert _status(run_readiness(library), "full_text_index") == "fail"


def test_ocr_engine_check_is_guarded(guard, library, monkeypatch) -> None:
    import sys
    import types

    fake = types.ModuleType("dtu02405.ingest.ocr")
    fake.ocr_available = lambda: False  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "dtu02405.ingest.ocr", fake)
    assert _status(run_readiness(library), "ocr_engine") == "warn"
    fake.ocr_available = lambda: True  # type: ignore[attr-defined]
    assert _status(run_readiness(library), "ocr_engine") == "ok"


# --- API and CLI ---------------------------------------------------------------------------------

def test_api_readiness_offline_and_markdown(guard, library) -> None:
    client = TestClient(create_app(library))
    with pytest.raises(offline.NetworkBlocked):
        socket.getaddrinfo("example.com", 80)
    r = client.get("/readiness").json()
    assert r["full"] is False and r["network"]["count"] == 1
    assert {c["id"] for c in r["checks"]} >= {"offline_guard", "original_files", "math_engine", "ocr_engine"}
    assert client.get("/readiness", params={"full": "true"}).json()["full"] is True
    md = client.get("/readiness/report.md")
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    assert "attachment" in md.headers["content-disposition"]
    assert md.text.startswith("# Pre-exam readiness report")
    off = client.get("/offline").json()
    assert off["installed"] is True and off["blocked"]["count"] == 1
    assert off["blocked"]["recent"][0]["kind"] == "getaddrinfo"
    check = client.get("/self-check").json()  # old shape still served, with the new field
    assert check["ok"] and check["network_attempts_blocked"] == 1


def test_cli_readiness_exit_codes(library, tmp_path: Path, capsys) -> None:
    out = tmp_path / "report.md"
    try:
        assert main(["--data-dir", str(library.data_dir), "readiness", "--full", "--markdown", str(out)]) == 0
    finally:
        offline.uninstall()
    assert "Pre-exam readiness" in capsys.readouterr().out
    assert out.read_text(encoding="utf-8").startswith("# Pre-exam readiness report")
    empty = tmp_path / "empty"
    try:
        assert main(["--data-dir", str(empty), "readiness"]) == 1  # nothing imported
    finally:
        offline.uninstall()
