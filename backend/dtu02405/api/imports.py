"""Import manager API: preview, background import jobs, indexing report.

The original ``POST /import`` and ``GET /import/issues`` in ``app.py`` stay as
they are; this router adds the endpoints the drag-and-drop import page uses.
A job runs in a daemon thread with its own SQLite connection and imports one
file at a time with ``importer.import_file``, so progress can be polled.
Only one job runs at a time.
"""
from __future__ import annotations

import csv
import io
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from ..config import Settings
from ..db import connect
from ..ingest import importer, store
from ..ingest.extract import is_supported
from ..ingest.metadata import classify


class PathsRequest(BaseModel):
    paths: list[str]


def expand_paths(paths: list[Path]) -> list[Path]:
    """Files to import, folders expanded recursively, in the same order as ``import_paths``."""
    files: list[Path] = []
    for p in paths:
        files.extend(sorted(f for f in p.rglob("*") if f.is_file()) if p.is_dir() else [p])
    return files


def _check_paths(raw: list[str]) -> list[Path]:
    if not raw:
        raise HTTPException(400, "no paths given")
    paths = [Path(p) for p in raw]
    for p in paths:
        if not p.exists():
            raise HTTPException(400, f"path does not exist: {p}")
    return paths


def preview_file(conn: sqlite3.Connection, path: Path) -> dict[str, Any]:
    meta = classify(path.name)
    supported = is_supported(path)
    already: int | None = None
    if supported:
        row = conn.execute("SELECT id FROM source_document WHERE sha256 = ?",
                           (store.sha256_file(path),)).fetchone()
        already = int(row[0]) if row else None
    return {
        "path": str(path), "filename": path.name, "size": path.stat().st_size,
        "supported": supported, "already_imported": already is not None, "document_id": already,
        "kind": meta.kind, "category": meta.category, "language": meta.language,
        "exam_key": meta.exam_key, "identifier": meta.identifier, "pitman_ref": meta.pitman_ref,
        "priority": meta.source_priority,
    }


@dataclass
class Job:
    id: str
    paths: list[str]
    state: str = "running"          # running / done / failed
    total: int = 0
    done: int = 0
    current_file: str | None = None
    files: list[dict[str, Any]] = field(default_factory=list)
    summary: dict[str, int] | None = None
    disagreements: list[str] = field(default_factory=list)
    error: str | None = None

    def snapshot(self) -> dict[str, Any]:
        return {"id": self.id, "state": self.state, "total": self.total, "done": self.done,
                "current_file": self.current_file, "files": list(self.files), "summary": self.summary,
                "disagreements": list(self.disagreements), "error": self.error}


def summarize(files: list[dict[str, Any]]) -> dict[str, int]:
    def n(status: str) -> int:
        return sum(1 for f in files if f["status"] == status)
    return {"imported": n("imported"), "duplicates": n("duplicate"), "unsupported": n("unsupported"),
            "failed": n("failed"), "questions": sum(f["questions"] for f in files),
            "answers": sum(f["answers"] for f in files)}


def make_imports_router(settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/import", tags=["import"])
    lock = threading.Lock()
    jobs: dict[str, Job] = {}
    latest: list[str] = []          # id of the most recent job (0 or 1 item)

    def db() -> Iterator[sqlite3.Connection]:
        conn = connect(settings.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def run(job: Job, files: list[Path]) -> None:
        conn = connect(settings.db_path)
        try:
            for f in files:
                with lock:
                    job.current_file = f.name
                try:
                    entry = {**vars(importer.import_file(conn, settings, f)), "path": str(f)}
                except Exception as exc:  # one bad file must not abort the batch
                    conn.rollback()
                    entry = {"filename": f.name, "status": "failed", "document_id": None, "questions": 0,
                             "answers": 0, "issues": [f"import failed: {type(exc).__name__}: {exc}"],
                             "path": str(f)}
                with lock:
                    job.files.append(entry)
                    job.done += 1
            disagreements = importer.find_disagreements(conn)
            with lock:
                job.disagreements = disagreements
                job.summary = summarize(job.files)
                job.current_file = None
                job.state = "done"
        except Exception as exc:  # e.g. database unavailable: report it instead of dying silently
            with lock:
                job.error = f"{type(exc).__name__}: {exc}"
                job.summary = summarize(job.files)
                job.state = "failed"
        finally:
            conn.close()

    @router.post("/preview")
    def preview(req: PathsRequest, conn: sqlite3.Connection = Depends(db)) -> dict:
        files = [preview_file(conn, f) for f in expand_paths(_check_paths(req.paths))]
        return {
            "files": files,
            "totals": {
                "files": len(files),
                "supported": sum(1 for f in files if f["supported"]),
                "unsupported": sum(1 for f in files if not f["supported"]),
                "already_imported": sum(1 for f in files if f["already_imported"]),
                "new": sum(1 for f in files if f["supported"] and not f["already_imported"]),
                "bytes": sum(f["size"] for f in files),
            },
        }

    @router.post("/jobs", status_code=202)
    def start_job(req: PathsRequest) -> dict:
        paths = _check_paths(req.paths)
        with lock:
            if any(j.state == "running" for j in jobs.values()):
                raise HTTPException(409, "an import is already running")
            files = expand_paths(paths)
            job = Job(id=uuid.uuid4().hex, paths=req.paths, total=len(files))
            # Show the first file straight away: the worker thread may not have started yet
            # when the UI (or a test) polls right after this returns.
            job.current_file = files[0].name if files else None
            jobs.clear()  # keep only the latest job in memory
            jobs[job.id] = job
            latest[:] = [job.id]
        threading.Thread(target=run, args=(job, files), daemon=True, name=f"import-{job.id[:8]}").start()
        with lock:
            return job.snapshot()

    @router.get("/jobs/latest")
    def latest_job() -> dict | None:
        with lock:
            job = jobs.get(latest[0]) if latest else None
            return job.snapshot() if job else None

    @router.get("/jobs/{job_id}")
    def get_job(job_id: str) -> dict:
        with lock:
            job = jobs.get(job_id)
            if job is None:
                raise HTTPException(404, "job not found")
            return job.snapshot()

    @router.post("/issues/{issue_id}/resolve")
    def resolve(issue_id: int, conn: sqlite3.Connection = Depends(db)) -> dict:
        with conn:
            cur = conn.execute("UPDATE import_issue SET resolved = 1 WHERE id = ?", (issue_id,))
        if not cur.rowcount:
            raise HTTPException(404, "issue not found")
        return {"id": issue_id, "resolved": True}

    @router.get("/report.csv")
    def report_csv(include_resolved: bool = False, conn: sqlite3.Connection = Depends(db)) -> Response:
        sql = "SELECT filename, severity, message, document_id, created_at, resolved FROM import_issue"
        if not include_resolved:
            sql += " WHERE resolved = 0"
        sql += " ORDER BY CASE severity WHEN 'error' THEN 0 WHEN 'review' THEN 1 ELSE 2 END, filename, id"
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["filename", "severity", "message", "document_id", "created_at", "resolved"])
        for r in conn.execute(sql):
            w.writerow([r["filename"], r["severity"], r["message"],
                        "" if r["document_id"] is None else r["document_id"], r["created_at"], r["resolved"]])
        # BOM so Excel on Windows opens UTF-8 (æøå) correctly.
        return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="import-report.csv"'})

    @router.get("/summary")
    def summary(conn: sqlite3.Connection = Depends(db)) -> dict:
        one = lambda sql: int(conn.execute(sql).fetchone()[0])  # noqa: E731
        by_sev = {r[0]: int(r[1]) for r in conn.execute(
            "SELECT severity, COUNT(*) FROM import_issue WHERE resolved = 0 GROUP BY severity")}
        with lock:
            job = jobs.get(latest[0]) if latest else None
            last = job.snapshot()["summary"] if job else None
        return {
            "documents": one("SELECT COUNT(*) FROM source_document"),
            "questions": one("SELECT COUNT(*) FROM question"),
            "answers": one("SELECT COUNT(*) FROM official_answer"),
            "needs_ocr": one("SELECT COUNT(*) FROM source_document WHERE text_status != 'full'"),
            "open_issues": {s: by_sev.get(s, 0) for s in ("error", "review", "info")},
            "failed": by_sev.get("error", 0),
            "disagreements": importer.find_disagreements(conn),
            "last_job": last,
        }

    return router
