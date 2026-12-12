"""Local HTTP API used by the desktop UI. Binds to 127.0.0.1 only."""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import __version__, offline
from ..config import Settings
from ..db import connect
from ..ingest import store
from ..ingest.importer import import_paths
from ..readiness import log_startup_readiness
from .imports import make_imports_router
from ..search.fts import Filters, official_answers, query_terms, search_pages, search_questions
from .readiness import make_readiness_router

# Origins of the Tauri webview (Windows/macOS/Linux) and the Vite dev server.
ALLOWED_ORIGINS = [
    "tauri://localhost",
    "http://tauri.localhost",
    "https://tauri.localhost",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


class ImportRequest(BaseModel):
    paths: list[str]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.load()
    connect(settings.db_path).close()  # create/migrate once at startup

    app = FastAPI(title="DTU 02405 study app", version=__version__)
    app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_methods=["*"], allow_headers=["*"])
    app.include_router(make_readiness_router(settings))
    app.state.startup_readiness = log_startup_readiness(settings)  # fast check, logs a warning summary
    app.include_router(make_imports_router(settings))

    def db() -> Iterator[sqlite3.Connection]:
        conn = connect(settings.db_path)
        try:
            yield conn
        finally:
            conn.close()

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/self-check")
    def self_check(conn: sqlite3.Connection = Depends(db)) -> dict:
        docs = conn.execute("SELECT id, sha256 FROM source_document").fetchall()
        missing = [d["id"] for d in docs if store.find(settings.store_dir, d["sha256"]) is None]
        fts_ok = True
        try:
            conn.execute("SELECT rowid FROM page_fts WHERE page_fts MATCH 'sandsynlighed' LIMIT 1").fetchall()
        except sqlite3.Error:
            fts_ok = False
        counts = {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("source_document", "page", "exam", "question", "official_answer", "topic")
        }
        open_issues = conn.execute("SELECT COUNT(*) FROM import_issue WHERE resolved = 0").fetchone()[0]
        checks = {
            "offline_guard": offline.is_installed(),
            "database": True,
            "full_text_index": fts_ok,
            "original_files_present": not missing,
        }
        return {"ok": all(checks.values()), "checks": checks, "counts": counts,
                "missing_files": missing, "open_issues": open_issues, "data_dir": str(settings.data_dir),
                "network_attempts_blocked": offline.blocked_attempts()["count"]}

    @app.get("/documents")
    def documents(kind: str | None = None, conn: sqlite3.Connection = Depends(db)) -> list[dict]:
        sql = """SELECT id, original_filename, category, kind, language, academic_year, exam_date, identifier,
                        pitman_ref, week, source_priority, is_official, page_count, text_status, imported_at
                 FROM source_document WHERE superseded_by IS NULL"""
        args: tuple = ()
        if kind:
            sql += " AND kind = ?"
            args = (kind,)
        sql += " ORDER BY source_priority, kind, exam_date DESC, original_filename"
        return [dict(r) for r in conn.execute(sql, args)]

    def _doc(conn: sqlite3.Connection, doc_id: int) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM source_document WHERE id = ?", (doc_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "document not found")
        return row

    @app.get("/documents/{doc_id}")
    def document(doc_id: int, conn: sqlite3.Connection = Depends(db)) -> dict:
        return dict(_doc(conn, doc_id))

    @app.get("/documents/{doc_id}/pages/{page_no}")
    def page(doc_id: int, page_no: int, conn: sqlite3.Connection = Depends(db)) -> dict:
        d = _doc(conn, doc_id)
        row = conn.execute(
            "SELECT page_no, text, text_method, char_count FROM page WHERE document_id = ? AND page_no = ?",
            (doc_id, page_no),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "page not found")
        return {**dict(row), "document_id": doc_id, "filename": d["original_filename"],
                "page_count": d["page_count"]}

    @app.get("/documents/{doc_id}/file")
    def original_file(doc_id: int, conn: sqlite3.Connection = Depends(db)) -> FileResponse:
        d = _doc(conn, doc_id)
        path = store.find(settings.store_dir, d["sha256"])
        if path is None:
            raise HTTPException(410, "original file missing from the local store")
        media = "application/pdf" if path.suffix == ".pdf" else None
        return FileResponse(path, media_type=media, filename=d["original_filename"],
                            content_disposition_type="inline")

    @app.get("/search")
    def search(
        q: str = Query(min_length=1, max_length=5000),
        kinds: list[str] = Query(default=[]),
        language: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
        limit: int = Query(default=10, ge=1, le=50),
        conn: sqlite3.Connection = Depends(db),
    ) -> dict:
        f = Filters(kinds=kinds, language=language, year_from=year_from, year_to=year_to)
        questions = search_questions(conn, q, limit, f) if not kinds or "exam" in kinds else []
        return {"terms": query_terms(q), "questions": questions, "pages": search_pages(conn, q, limit * 2, f)}

    @app.get("/exams")
    def exams(conn: sqlite3.Connection = Depends(db)) -> list[dict]:
        rows = conn.execute(
            """SELECT e.id, e.exam_date, e.label, e.sitting,
                      (SELECT COUNT(DISTINCT question_no) FROM question q WHERE q.exam_id = e.id) AS questions,
                      (SELECT COUNT(DISTINCT question_no) FROM official_answer a WHERE a.exam_id = e.id) AS answered,
                      (SELECT GROUP_CONCAT(DISTINCT language) FROM question q WHERE q.exam_id = e.id) AS languages
               FROM exam e ORDER BY e.exam_date DESC"""
        )
        return [dict(r) for r in rows]

    @app.get("/exams/{exam_id}/questions")
    def exam_questions(exam_id: int, language: str | None = None,
                       conn: sqlite3.Connection = Depends(db)) -> list[dict]:
        sql = "SELECT id, question_no, problem_no, language, stem_text, page_start, parse_ok FROM question WHERE exam_id = ?"
        args: list = [exam_id]
        if language:
            sql += " AND language = ?"
            args.append(language)
        return [dict(r) for r in conn.execute(sql + " ORDER BY language, question_no", args)]

    @app.get("/questions/{question_id}")
    def question(question_id: int, conn: sqlite3.Connection = Depends(db)) -> dict:
        q = conn.execute(
            """SELECT q.*, e.label AS exam_label, e.exam_date, d.original_filename
               FROM question q JOIN exam e ON e.id = q.exam_id JOIN source_document d ON d.id = q.document_id
               WHERE q.id = ?""",
            (question_id,),
        ).fetchone()
        if q is None:
            raise HTTPException(404, "question not found")
        options = [dict(r) for r in conn.execute(
            "SELECT option_no, text FROM answer_option WHERE question_id = ? ORDER BY option_no", (question_id,))]
        answers = official_answers(conn, q["exam_id"], q["question_no"])
        # The official worked solution page(s) for this question, shown verbatim with citation.
        solution_pages = []
        for a in answers:
            if a["provenance"] != "official_exam_solution":
                continue
            c = a["citation"]
            for page_no in (c["page"], c["page"] + 1):
                row = conn.execute("SELECT text FROM page WHERE document_id = ? AND page_no = ?",
                                   (c["document_id"], page_no)).fetchone()
                if row:
                    solution_pages.append({"document_id": c["document_id"], "filename": c["filename"],
                                           "page": page_no, "text": row["text"]})
        return {
            "id": q["id"], "exam": {"id": q["exam_id"], "label": q["exam_label"], "date": q["exam_date"]},
            "question_no": q["question_no"], "problem_no": q["problem_no"], "language": q["language"],
            "problem_text": q["problem_text"], "stem_text": q["stem_text"], "options": options,
            "parse_ok": bool(q["parse_ok"]),
            "citation": {"document_id": q["document_id"], "filename": q["original_filename"],
                         "page": q["page_start"], "page_end": q["page_end"]},
            "official_answers": answers, "solution_pages": solution_pages,
        }

    @app.post("/import")
    def run_import(req: ImportRequest, conn: sqlite3.Connection = Depends(db)) -> dict:
        paths = [Path(p) for p in req.paths]
        for p in paths:
            if not p.exists():
                raise HTTPException(400, f"path does not exist: {p}")
        report = import_paths(conn, settings, paths)
        return {
            "imported": report.count("imported"), "duplicates": report.count("duplicate"),
            "unsupported": report.count("unsupported"), "failed": report.count("failed"),
            "questions": sum(f.questions for f in report.files), "answers": sum(f.answers for f in report.files),
            "files": [vars(f) for f in report.files if f.status != "duplicate"],
            "disagreements": report.disagreements,
        }

    @app.get("/import/issues")
    def import_issues(conn: sqlite3.Connection = Depends(db)) -> list[dict]:
        return [dict(r) for r in conn.execute(
            """SELECT id, document_id, filename, severity, message, created_at FROM import_issue
               WHERE resolved = 0 ORDER BY CASE severity WHEN 'error' THEN 0 WHEN 'review' THEN 1 ELSE 2 END,
               filename""")]

    @app.get("/topics")
    def topics(conn: sqlite3.Connection = Depends(db)) -> list[dict]:
        return [dict(r) for r in conn.execute("SELECT id, parent_id, level, code, name_en, name_da FROM topic ORDER BY id")]

    return app
