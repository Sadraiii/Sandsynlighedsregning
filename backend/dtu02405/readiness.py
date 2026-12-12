"""Pre-exam readiness report: is everything the app needs present and working offline?

``run_readiness(settings)`` runs a list of checks and returns a JSON-friendly
report. Each check has ``status`` ok / warn / fail, a human message and a
``details`` dict. The overall status is fail if any check fails, else warn if any
warns, else ok.

Fast mode (the default, used at startup and by the header indicator) checks that
every original file exists in the store and is non-empty. Full mode also
re-hashes every original and compares it with the SHA-256 it was imported
under, runs ``PRAGMA quick_check`` and imports the math libraries.
"""
from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import logging
import os
import platform
import re
import shutil
import sqlite3
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__, offline
from .config import Settings
from .db import SCHEMA_VERSION, connect
from .ingest.extract import EMPTY_PAGE_CHARS
from .ingest.store import sha256_file

log = logging.getLogger("dtu02405.readiness")

OK, WARN, FAIL = "ok", "warn", "fail"
_RANK = {OK: 0, WARN: 1, FAIL: 2}
LIST_LIMIT = 50  # cap long lists in details so the report stays readable

DISK_FAIL_BYTES = 100 * 1024 * 1024
DISK_WARN_BYTES = 1024 * 1024 * 1024

MATH_MODULES = ("sympy", "scipy", "numpy")


def _check(cid: str, label: str, status: str, message: str, **details: Any) -> dict[str, Any]:
    return {"id": cid, "label": label, "status": status, "message": message, "details": details}


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


# --- individual checks ---------------------------------------------------------------------------

def check_offline_guard() -> dict[str, Any]:
    st = offline.status()
    blocked = st["blocked"]
    details = {"installed": st["installed"], "patched": st["patched"], "env": st["env"],
               "blocked_attempts": blocked["count"], "recent_blocked": blocked["recent"]}
    if not st["installed"]:
        return _check("offline_guard", "Offline guard", FAIL,
                      "Offline guard is not active: the backend could reach the network.", **details)
    msg = "Offline guard active: only loopback connections are allowed."
    if blocked["count"]:
        msg += f" {_plural(blocked['count'], 'network attempt')} blocked."
    return _check("offline_guard", "Offline guard", OK, msg, **details)


def check_database(conn: sqlite3.Connection, settings: Settings, full: bool) -> dict[str, Any]:
    row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
    version = row[0] if row else None
    details: dict[str, Any] = {"path": str(settings.db_path), "schema_version": version,
                               "expected_schema_version": SCHEMA_VERSION,
                               "size_bytes": settings.db_path.stat().st_size if settings.db_path.exists() else 0}
    if full:
        result = [r[0] for r in conn.execute("PRAGMA quick_check").fetchall()]
        details["quick_check"] = result[:LIST_LIMIT]
        if result != ["ok"]:
            return _check("database", "Database", FAIL, "Database integrity check failed.", **details)
    if version != SCHEMA_VERSION:
        return _check("database", "Database", FAIL,
                      f"Schema version {version}, expected {SCHEMA_VERSION}.", **details)
    return _check("database", "Database", OK, f"Database opens, schema version {version}.", **details)


def _probe_term(conn: sqlite3.Connection, sql: str) -> str | None:
    """A word taken from an indexed row, used to prove that MATCH finds something."""
    row = conn.execute(sql).fetchone()
    if not row or not row[0]:
        return None
    from .textnorm import for_search

    words = re.findall(r"[^\W\d_]{3,}", for_search(str(row[0])))
    return words[0] if words else None


def check_fts(conn: sqlite3.Connection) -> dict[str, Any]:
    specs = [
        ("page_fts", "page", "SELECT text FROM page WHERE char_count >= 3 ORDER BY id LIMIT 1"),
        ("question_fts", "question", "SELECT stem_text FROM question WHERE stem_text <> '' ORDER BY id LIMIT 1"),
    ]
    details: dict[str, Any] = {}
    problems: list[str] = []
    for fts, table, probe_sql in specs:
        info: dict[str, Any] = {}
        try:
            rows = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            indexed = conn.execute(f"SELECT COUNT(*) FROM {fts}").fetchone()[0]
            term = _probe_term(conn, probe_sql)
            info.update(rows=rows, indexed=indexed, probe=term)
            conn.execute(f"SELECT rowid FROM {fts} WHERE {fts} MATCH ? LIMIT 1", ('"sandsynlighed"',)).fetchall()
            if term:
                hits = conn.execute(f"SELECT COUNT(*) FROM (SELECT rowid FROM {fts} WHERE {fts} MATCH ? LIMIT 1)",
                                    (f'"{term}"',)).fetchone()[0]
                info["probe_hits"] = hits
                if not hits:
                    problems.append(f"{fts} finds nothing for '{term}', a word from an indexed {table}")
            if rows != indexed:
                problems.append(f"{fts} has {indexed} rows but {table} has {rows}")
        except sqlite3.Error as e:
            info["error"] = str(e)
            problems.append(f"{fts} query failed: {e}")
        details[fts] = info
    if problems:
        return _check("full_text_index", "Full-text search", FAIL,
                      "Search index is broken: " + "; ".join(problems) + ". Re-import to rebuild it.",
                      problems=problems, **details)
    p, q = details["page_fts"], details["question_fts"]
    return _check("full_text_index", "Full-text search", OK,
                  f"Search index answers queries: {p['indexed']} pages, {q['indexed']} questions indexed.",
                  **details)


def _store_index(store_dir: Path) -> dict[str, os.DirEntry[str]]:
    """Map sha256 -> directory entry for every finished file in the store (one directory scan)."""
    out: dict[str, os.DirEntry[str]] = {}
    if not store_dir.is_dir():
        return out
    with os.scandir(store_dir) as it:
        for entry in it:
            if entry.is_file() and not entry.name.endswith(".part"):
                out.setdefault(entry.name.split(".", 1)[0], entry)
    return out


def check_originals(conn: sqlite3.Connection, settings: Settings, full: bool) -> dict[str, Any]:
    docs = conn.execute("SELECT id, sha256, original_filename FROM source_document ORDER BY id").fetchall()
    index = _store_index(settings.store_dir)
    missing: list[dict[str, Any]] = []
    empty: list[dict[str, Any]] = []
    mismatched: list[dict[str, Any]] = []
    total_bytes = 0
    for d in docs:
        ref = {"document_id": d["id"], "filename": d["original_filename"]}
        entry = index.get(d["sha256"])
        if entry is None:
            missing.append(ref)
            continue
        size = entry.stat().st_size
        total_bytes += size
        if size == 0:
            empty.append(ref)
            continue
        if full:
            try:
                actual = sha256_file(Path(entry.path))
            except OSError as e:
                mismatched.append({**ref, "error": str(e)})
                continue
            if actual != d["sha256"]:
                mismatched.append({**ref, "expected": d["sha256"], "actual": actual})
    details = {"documents": len(docs), "store_dir": str(settings.store_dir), "total_bytes": total_bytes,
               "mode": "sha256" if full else "existence+size", "missing": missing[:LIST_LIMIT],
               "empty": empty[:LIST_LIMIT], "hash_mismatch": mismatched[:LIST_LIMIT]}
    bad = len(missing) + len(empty) + len(mismatched)
    if bad:
        parts = []
        if missing:
            parts.append(f"{_plural(len(missing), 'original file')} missing")
        if empty:
            parts.append(f"{len(empty)} empty")
        if mismatched:
            parts.append(f"{len(mismatched)} changed since import (hash mismatch)")
        return _check("original_files", "Original files", FAIL,
                      ", ".join(parts) + ". Citations to these files cannot open; re-import them.", **details)
    if not docs:
        return _check("original_files", "Original files", FAIL,
                      "No documents imported. Import the course folder before the exam.", **details)
    how = "verified by SHA-256" if full else "present (run the full check to verify hashes)"
    return _check("original_files", "Original files", OK, f"All {len(docs)} original files {how}.", **details)


def check_exams(conn: sqlite3.Connection) -> dict[str, Any]:
    exams = conn.execute("SELECT COUNT(*) FROM exam").fetchone()[0]
    questions = conn.execute("SELECT COUNT(*) FROM question").fetchone()[0]
    distinct = conn.execute("SELECT COUNT(*) FROM (SELECT DISTINCT exam_id, question_no FROM question)").fetchone()[0]
    answers = conn.execute("SELECT COUNT(*) FROM official_answer").fetchone()[0]
    unanswered_rows = conn.execute(
        """SELECT e.label, e.exam_date, q.question_no FROM question q JOIN exam e ON e.id = q.exam_id
           WHERE NOT EXISTS (SELECT 1 FROM official_answer a WHERE a.exam_id = q.exam_id
                             AND a.question_no = q.question_no)
           GROUP BY q.exam_id, q.question_no ORDER BY e.exam_date DESC, q.question_no"""
    ).fetchall()
    by_exam: dict[str, list[int]] = {}
    for r in unanswered_rows:
        by_exam.setdefault(r["label"], []).append(r["question_no"])
    answered = distinct - len(unanswered_rows)
    details = {"exams": exams, "questions": questions, "distinct_questions": distinct,
               "official_answers": answers, "answered_questions": answered,
               "unanswered_questions": len(unanswered_rows), "unanswered_by_exam": by_exam}
    if not exams or not questions:
        return _check("exam_archive", "Exam archive", WARN,
                      "No exam questions imported: pasted questions cannot be matched to past exams.", **details)
    coverage = f"{answered}/{distinct} questions have an official answer"
    if unanswered_rows:
        return _check("exam_archive", "Exam archive", WARN,
                      f"{_plural(exams, 'exam')}, {coverage}; {len(by_exam)} exams have unanswered questions.",
                      **details)
    return _check("exam_archive", "Exam archive", OK, f"{_plural(exams, 'exam')}, {coverage}.", **details)


def check_import_issues(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT severity, COUNT(*) AS n FROM import_issue WHERE resolved = 0 GROUP BY severity").fetchall()
    by_sev = {r["severity"]: r["n"] for r in rows}
    errors = conn.execute(
        "SELECT filename, message FROM import_issue WHERE resolved = 0 AND severity = 'error' ORDER BY filename"
    ).fetchall()
    details = {"by_severity": by_sev, "open": sum(by_sev.values()),
               "errors": [dict(r) for r in errors[:LIST_LIMIT]]}
    if by_sev.get("error"):
        return _check("import_issues", "Import issues", WARN,
                      f"{_plural(by_sev['error'], 'file')} failed to import; see the indexing report.", **details)
    if by_sev:
        summary = ", ".join(f"{n} {sev}" for sev, n in sorted(by_sev.items()))
        return _check("import_issues", "Import issues", OK,
                      f"No import errors; open items: {summary} (see the indexing report).", **details)
    return _check("import_issues", "Import issues", OK, "No open import issues.", **details)


def check_ocr_pages(conn: sqlite3.Connection) -> dict[str, Any]:
    docs = conn.execute(
        """SELECT d.id, d.original_filename, d.text_status, d.page_count,
                  (SELECT COUNT(*) FROM page p WHERE p.document_id = d.id AND p.char_count < ?) AS empty_pages
           FROM source_document d WHERE d.text_status IN ('partial', 'none') AND d.superseded_by IS NULL
           ORDER BY d.original_filename""",
        (EMPTY_PAGE_CHARS,),
    ).fetchall()
    pages = sum(r["empty_pages"] for r in docs)
    details = {"documents": len(docs), "pages": pages,
               "files": [{"document_id": r["id"], "filename": r["original_filename"],
                          "text_status": r["text_status"], "pages_without_text": r["empty_pages"],
                          "page_count": r["page_count"]} for r in docs[:LIST_LIMIT]]}
    if docs:
        return _check("ocr_pages", "Pages needing OCR", WARN,
                      f"{_plural(pages, 'page')} in {_plural(len(docs), 'document')} have no text layer "
                      "and cannot be searched until OCR runs.", **details)
    return _check("ocr_pages", "Pages needing OCR", OK, "Every page has searchable text.", **details)


def _module_version(name: str, do_import: bool) -> str | None:
    """Installed version of ``name``, or None. Fast mode avoids importing heavy modules."""
    if do_import:
        try:
            mod = importlib.import_module(name)
        except Exception:  # noqa: BLE001 - a broken install counts as missing
            return None
        return str(getattr(mod, "__version__", "unknown"))
    if importlib.util.find_spec(name) is None:
        return None
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def check_math_engine(full: bool) -> dict[str, Any]:
    versions = {m: _module_version(m, full) for m in MATH_MODULES}
    missing = [m for m, v in versions.items() if v is None]
    details = {"versions": versions, "missing": missing, "imported": full}
    if missing:
        return _check("math_engine", "Math engine", WARN,
                      f"Not installed: {', '.join(missing)}. The problem solver needs them.", **details)
    found = ", ".join(f"{m} {v}" for m, v in versions.items())
    return _check("math_engine", "Math engine", OK, f"Available: {found}.", **details)


def check_ocr_engine() -> dict[str, Any]:
    try:
        ocr = importlib.import_module("dtu02405.ingest.ocr")
    except ImportError:
        return _check("ocr_engine", "OCR engine", WARN, "OCR support is not part of this build yet.",
                      module=False)
    fn = getattr(ocr, "ocr_available", None)
    if not callable(fn):
        return _check("ocr_engine", "OCR engine", WARN, "OCR module has no ocr_available() check.", module=True)
    try:
        result = fn()
    except Exception as e:  # noqa: BLE001 - report, do not crash the report
        return _check("ocr_engine", "OCR engine", WARN, f"OCR check raised an error: {e}", module=True)
    available = bool(result.get("available", False)) if isinstance(result, dict) else bool(result)
    info: Any = result if isinstance(result, (dict, list, str, int, float, bool)) else repr(result)
    if available:
        return _check("ocr_engine", "OCR engine", OK, "OCR engine available.", module=True, result=info)
    return _check("ocr_engine", "OCR engine", WARN,
                  "OCR engine not available: scanned pages cannot be made searchable.", module=True, result=info)


def check_disk(settings: Settings) -> dict[str, Any]:
    usage = shutil.disk_usage(settings.data_dir)
    details = {"data_dir": str(settings.data_dir), "free_bytes": usage.free, "total_bytes": usage.total}
    free_mb = usage.free / (1024 * 1024)
    if usage.free < DISK_FAIL_BYTES:
        return _check("disk_space", "Disk space", FAIL, f"Only {free_mb:.0f} MB free in the data folder.", **details)
    if usage.free < DISK_WARN_BYTES:
        return _check("disk_space", "Disk space", WARN, f"{free_mb:.0f} MB free in the data folder.", **details)
    return _check("disk_space", "Disk space", OK, f"{usage.free / 1024 ** 3:.1f} GB free in the data folder.",
                  **details)


def check_app_version() -> dict[str, Any]:
    return _check("app_version", "App version", OK, f"dtu02405 {__version__} on Python {platform.python_version()}.",
                  version=__version__, python=platform.python_version(), platform=platform.platform(),
                  executable=sys.executable)


# --- report --------------------------------------------------------------------------------------

def _safe(cid: str, label: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 - one broken check must not hide the others
        log.exception("readiness check %s crashed", cid)
        return _check(cid, label, FAIL, f"Check could not run: {e}", error=repr(e))


def run_readiness(settings: Settings, full: bool = False) -> dict[str, Any]:
    """Run every readiness check and return the report (see module docstring)."""
    checks: list[dict[str, Any]] = [check_offline_guard()]
    counts: dict[str, int] = {}
    conn: sqlite3.Connection | None = None
    try:
        conn = connect(settings.db_path)
    except Exception as e:  # noqa: BLE001
        checks.append(_check("database", "Database", FAIL, f"Database does not open: {e}",
                             path=str(settings.db_path), error=repr(e)))
    if conn is not None:
        try:
            db = conn
            checks.append(_safe("database", "Database", lambda: check_database(db, settings, full)))
            checks.append(_safe("full_text_index", "Full-text search", lambda: check_fts(db)))
            checks.append(_safe("original_files", "Original files", lambda: check_originals(db, settings, full)))
            checks.append(_safe("exam_archive", "Exam archive", lambda: check_exams(db)))
            checks.append(_safe("import_issues", "Import issues", lambda: check_import_issues(db)))
            checks.append(_safe("ocr_pages", "Pages needing OCR", lambda: check_ocr_pages(db)))
            for t in ("source_document", "page", "exam", "question", "official_answer", "topic"):
                counts[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        except sqlite3.Error as e:
            checks.append(_check("database", "Database", FAIL, f"Database query failed: {e}", error=repr(e)))
        finally:
            conn.close()
    checks.append(_safe("math_engine", "Math engine", lambda: check_math_engine(full)))
    checks.append(_safe("ocr_engine", "OCR engine", check_ocr_engine))
    checks.append(_safe("disk_space", "Disk space", lambda: check_disk(settings)))
    checks.append(check_app_version())

    summary = {s: sum(1 for c in checks if c["status"] == s) for s in (OK, WARN, FAIL)}
    status = max((c["status"] for c in checks), key=_RANK.__getitem__)
    return {
        "status": status,
        "ok": status != FAIL,
        "full": full,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "app_version": __version__,
        "data_dir": str(settings.data_dir),
        "summary": summary,
        "counts": counts,
        "network": offline.blocked_attempts(),
        "checks": checks,
    }


def summary_line(report: dict[str, Any]) -> str:
    s = report["summary"]
    bad = [f"{c['label']}: {c['message']}" for c in report["checks"] if c["status"] != OK]
    head = f"readiness {report['status'].upper()} ({s['ok']} ok, {s['warn']} warn, {s['fail']} fail)"
    return head + ("" if not bad else " | " + " | ".join(bad))


def log_startup_readiness(settings: Settings) -> dict[str, Any] | None:
    """Run the fast check once at startup and log problems. Never raises."""
    try:
        report = run_readiness(settings, full=False)
    except Exception:  # noqa: BLE001 - startup must not be blocked by the report
        log.exception("startup readiness check failed")
        return None
    level = logging.INFO if report["status"] == OK else logging.WARNING
    log.log(level, summary_line(report))
    return report


_ICON = {OK: "OK", WARN: "WARN", FAIL: "FAIL"}


def _md_details(details: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for key, value in details.items():
        if value in (None, [], {}, ""):
            continue
        if isinstance(value, list):
            lines.append(f"  - {key}:")
            for item in value[:LIST_LIMIT]:
                if isinstance(item, dict):
                    item = ", ".join(f"{k}={v}" for k, v in item.items())
                lines.append(f"    - {item}")
        elif isinstance(value, dict):
            inner = "; ".join(f"{k}: {v}" for k, v in value.items())
            lines.append(f"  - {key}: {inner}")
        else:
            lines.append(f"  - {key}: {value}")
    return lines


def render_markdown(report: dict[str, Any]) -> str:
    """Printable Markdown version of the report."""
    s = report["summary"]
    out = [
        "# Pre-exam readiness report",
        "",
        f"- Overall: **{report['status'].upper()}** ({s['ok']} ok, {s['warn']} warnings, {s['fail']} failures)",
        f"- Generated: {report['generated_at']}",
        f"- Mode: {'full (file hashes verified)' if report['full'] else 'fast (file existence and size)'}",
        f"- App version: {report['app_version']}",
        f"- Data folder: `{report['data_dir']}`",
        f"- Network attempts blocked: {report['network']['count']}",
        "",
        "| Check | Status | Result |",
        "| --- | --- | --- |",
    ]
    for c in report["checks"]:
        msg = str(c["message"]).replace("|", "\\|")
        out.append(f"| {c['label']} | {_ICON[c['status']]} | {msg} |")
    out += ["", "## Details", ""]
    for c in report["checks"]:
        out.append(f"### {c['label']} ({_ICON[c['status']]})")
        out.append("")
        out.append(c["message"])
        out.append("")
        detail_lines = _md_details(c["details"])
        if detail_lines:
            out += detail_lines
            out.append("")
    return "\n".join(out).rstrip() + "\n"


def render_text(report: dict[str, Any]) -> str:
    """Plain console version of the report."""
    s = report["summary"]
    lines = [f"Pre-exam readiness: {report['status'].upper()}  "
             f"({s['ok']} ok, {s['warn']} warn, {s['fail']} fail)  {report['generated_at']}"]
    for c in report["checks"]:
        lines.append(f"  [{_ICON[c['status']]:4}] {c['label']}: {c['message']}")
    return "\n".join(lines)
