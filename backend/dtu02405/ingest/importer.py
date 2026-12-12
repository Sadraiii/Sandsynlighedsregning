"""Import files into the library: store, extract, index, split exams, link answers.

Every derived row (page, question, official answer) points back to the source
document and page. Anything the importer could not do with confidence becomes
an ``import_issue`` row for the indexing report instead of being guessed.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from ..config import Settings
from ..textnorm import fix_pdf_artifacts, for_search
from . import store
from .answers import extract_answers
from .exams import split_exam, validate
from .extract import Extracted, extract, is_empty, is_supported
from .ocr import LOW_CONFIDENCE
from .metadata import DocMeta, classify, exam_label


@dataclass
class FileResult:
    filename: str
    status: str                 # imported / duplicate / unsupported / failed
    document_id: int | None = None
    questions: int = 0
    answers: int = 0
    issues: list[str] = field(default_factory=list)


@dataclass
class ImportReport:
    files: list[FileResult] = field(default_factory=list)
    disagreements: list[str] = field(default_factory=list)

    def count(self, status: str) -> int:
        return sum(1 for f in self.files if f.status == status)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _issue(conn: sqlite3.Connection, doc_id: int | None, filename: str, severity: str, message: str) -> None:
    conn.execute(
        "INSERT INTO import_issue(document_id, filename, severity, message, created_at) VALUES (?,?,?,?,?)",
        (doc_id, filename, severity, message, _now()),
    )


def ensure_exam(conn: sqlite3.Connection, key: str) -> int:
    row = conn.execute("SELECT id FROM exam WHERE exam_date = ?", (key,)).fetchone()
    if row:
        return int(row[0])
    label, sitting = exam_label(key)
    cur = conn.execute("INSERT INTO exam(exam_date, label, sitting) VALUES (?,?,?)", (key, label, sitting))
    return int(cur.lastrowid)


def _insert_document(conn: sqlite3.Connection, sha: str, meta: DocMeta, url: str | None,
                     page_count: int, status: str) -> int:
    cur = conn.execute(
        """INSERT INTO source_document(sha256, original_filename, url, category, kind, language,
               academic_year, exam_date, identifier, pitman_ref, week, source_priority, is_official,
               page_count, text_status, imported_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (sha, meta.name, url, meta.category, meta.kind, meta.language, meta.academic_year,
         meta.exam_key, meta.identifier, meta.pitman_ref, meta.week, meta.source_priority,
         int(meta.is_official), page_count, status, _now()),
    )
    return int(cur.lastrowid)


NEEDS_OCR_MARK = "needs OCR to be searchable"
LOW_CONF_MARK = "OCR'd with low confidence"


def needs_ocr_message(pages: list[str]) -> str:
    empty = sum(1 for p in pages if is_empty(p))
    return f"no text layer on {empty} of {len(pages)} pages; {NEEDS_OCR_MARK}"


def low_confidence_message(conf: dict[int, float | None]) -> str | None:
    """Info issue text for OCR'd pages whose mean word confidence is low, else None."""
    low = sorted(no for no, c in conf.items() if c is not None and c < LOW_CONFIDENCE)
    if not low:
        return None
    detail = ", ".join(f"{no} ({conf[no]:.0f}%)" for no in low)
    return (f"page(s) {detail} were {LOW_CONF_MARK}; "
            "check the text against the original before relying on it")


def _ocr_issues(conn: sqlite3.Connection, res: FileResult, doc_id: int, name: str, ex: Extracted) -> None:
    if ex.status != "full":
        res.issues.append(needs_ocr_message(ex.pages))
        _issue(conn, doc_id, name, "review", res.issues[-1])
    if msg := low_confidence_message(ex.ocr_confidence):
        res.issues.append(msg)
        _issue(conn, doc_id, name, "info", msg)
    for err in ex.ocr_errors:
        if not err.startswith("OCR unavailable"):  # unavailability is covered by "needs OCR"
            res.issues.append(err)
            _issue(conn, doc_id, name, "info", err)


def _index_pages(conn: sqlite3.Connection, doc_id: int, pages: list[str], methods: list[str]) -> None:
    for no, (raw, method) in enumerate(zip(pages, methods), start=1):
        text = fix_pdf_artifacts(raw)
        cur = conn.execute(
            "INSERT INTO page(document_id, page_no, text, text_method, char_count) VALUES (?,?,?,?,?)",
            (doc_id, no, text, method, len(text.strip())),
        )
        conn.execute("INSERT INTO page_fts(rowid, text) VALUES (?,?)", (cur.lastrowid, for_search(text)))


def _import_exam(conn: sqlite3.Connection, res: FileResult, meta: DocMeta, doc_id: int, pages: list[str]) -> None:
    assert meta.exam_key and meta.language
    exam_id = ensure_exam(conn, meta.exam_key)
    exists = conn.execute(
        "SELECT 1 FROM question WHERE exam_id=? AND language=? LIMIT 1", (exam_id, meta.language)
    ).fetchone()
    if exists:
        res.issues.append(f"questions for {meta.identifier} ({meta.language}) already imported from another file")
        _issue(conn, doc_id, meta.name, "info", res.issues[-1])
        return
    questions = split_exam(pages)
    problems = validate(questions)
    bad = {int(m.group(1)) for p in problems if (m := re.match(r"question (\d+):", p))}
    for p in problems:
        _issue(conn, doc_id, meta.name, "review", p)
    res.issues.extend(problems)
    for q in questions:
        cur = conn.execute(
            """INSERT OR IGNORE INTO question(exam_id, document_id, language, question_no, problem_no,
                   problem_text, stem_text, page_start, page_end, parse_ok)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (exam_id, doc_id, meta.language, q.question_no, q.problem_no, q.problem_text, q.stem_text,
             q.page_start, q.page_end, 0 if q.question_no in bad else 1),
        )
        if not cur.rowcount:
            continue
        qid = cur.lastrowid
        conn.executemany(
            "INSERT OR IGNORE INTO answer_option(question_id, option_no, text) VALUES (?,?,?)",
            [(qid, o.number, o.text) for o in q.options],
        )
        conn.execute(
            "INSERT INTO question_fts(rowid, problem_text, stem_text, options_text) VALUES (?,?,?,?)",
            (qid, for_search(q.problem_text), for_search(q.stem_text),
             for_search(" ".join(o.text for o in q.options))),
        )
        res.questions += 1


def _import_answers(conn: sqlite3.Connection, res: FileResult, meta: DocMeta, doc_id: int, pages: list[str]) -> None:
    assert meta.exam_key
    exam_id = ensure_exam(conn, meta.exam_key)
    answers = extract_answers(pages)
    provenance = "official_answer_key" if meta.kind == "answer_key" else "official_exam_solution"
    for a in answers:
        conn.execute(
            """INSERT OR IGNORE INTO official_answer(exam_id, question_no, option_no, pct_correct,
                   document_id, page_no, excerpt, provenance) VALUES (?,?,?,?,?,?,?,?)""",
            (exam_id, a.label_no, a.option, a.pct_correct, doc_id, a.page, a.excerpt[:300], provenance),
        )
    res.answers = len(answers)
    if not answers:
        msg = "no answers recognised (scanned file or unknown format); needs manual entry"
        res.issues.append(msg)
        _issue(conn, doc_id, meta.name, "review", msg)
    elif len(answers) < 30 and not meta.exam_key.startswith("practice"):
        missing = sorted(set(range(1, 31)) - {a.label_no for a in answers})
        msg = f"answers found for {len(answers)}/30 questions; missing {missing}"
        res.issues.append(msg)
        _issue(conn, doc_id, meta.name, "review", msg)


def import_file(conn: sqlite3.Connection, settings: Settings, path: Path, url: str | None = None) -> FileResult:
    path = Path(path)
    res = FileResult(filename=path.name, status="imported")
    if not is_supported(path):
        res.status = "unsupported"
        return res
    sha = store.sha256_file(path)
    row = conn.execute("SELECT id FROM source_document WHERE sha256 = ?", (sha,)).fetchone()
    if row:
        res.status, res.document_id = "duplicate", int(row[0])
        return res
    meta = classify(path.name)
    try:
        extracted = extract(path)
    except Exception as exc:  # corrupt or encrypted file: report, do not abort the batch
        res.status = "failed"
        res.issues.append(f"could not read file: {exc}")
        with conn:
            _issue(conn, None, meta.name, "error", res.issues[-1])
        return res
    store.put(settings.store_dir, path, sha)
    with conn:
        doc_id = _insert_document(conn, sha, meta, url, len(extracted.pages), extracted.status)
        res.document_id = doc_id
        _index_pages(conn, doc_id, extracted.pages, extracted.page_methods)
        _ocr_issues(conn, res, doc_id, meta.name, extracted)
        if meta.kind == "exam" and extracted.status != "none":
            _import_exam(conn, res, meta, doc_id, extracted.pages)
        elif meta.kind in ("exam_solution", "answer_key") and meta.exam_key:
            _import_answers(conn, res, meta, doc_id, extracted.pages)
    return res


def find_disagreements(conn: sqlite3.Connection) -> list[str]:
    """Questions where two official sources give different answers."""
    rows = conn.execute(
        """SELECT e.label, a.question_no, GROUP_CONCAT(a.option_no || ' (' || d.original_filename || ')', ', ')
           FROM official_answer a JOIN exam e ON e.id = a.exam_id JOIN source_document d ON d.id = a.document_id
           GROUP BY a.exam_id, a.question_no HAVING COUNT(DISTINCT a.option_no) > 1
           ORDER BY e.exam_date, a.question_no"""
    ).fetchall()
    return [f"{r[0]} question {r[1]}: sources disagree: {r[2]}" for r in rows]


def import_paths(conn: sqlite3.Connection, settings: Settings, paths: list[Path]) -> ImportReport:
    """Import files and folders (recursively). Safe to re-run: identical bytes are skipped."""
    report = ImportReport()
    files: list[Path] = []
    for p in map(Path, paths):
        files.extend(sorted(f for f in p.rglob("*") if f.is_file()) if p.is_dir() else [p])
    for f in files:
        report.files.append(import_file(conn, settings, f))
    report.disagreements = find_disagreements(conn)
    return report
