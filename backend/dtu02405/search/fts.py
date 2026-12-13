"""Keyword search over exam questions and document pages (SQLite FTS5, BM25).

Queries go through the same normalisation as indexed text, so a question pasted
straight from an exam PDF (with "p˚a", split fractions and hyphenation) matches.
Long pasted queries are turned into an OR of their distinctive words and ranked
by BM25; short queries require every word (AND), which is what people expect
when they type two or three terms.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field

from ..textnorm import for_search

_WORD = re.compile(r"\w+", re.UNICODE)
# Very common Danish/English words carry no signal in a pasted question.
_STOP = {
    "og", "i", "at", "er", "en", "et", "der", "for", "på", "til", "af", "med", "som", "den", "det", "de",
    "har", "kan", "være", "eller", "om", "fra", "ved", "man", "sig", "hvor", "hvis", "så", "skal",
    "the", "a", "an", "of", "and", "or", "to", "in", "is", "be", "that", "for", "on", "with", "as", "by",
    "it", "are", "this", "at", "which", "from", "if", "let", "we",
}
AND_MAX_TERMS = 4


@dataclass
class Filters:
    kinds: list[str] = field(default_factory=list)
    language: str | None = None
    year_from: int | None = None
    year_to: int | None = None


def query_terms(text: str) -> list[str]:
    seen: list[str] = []
    for w in _WORD.findall(for_search(text).lower()):
        if w in _STOP or (len(w) < 2 and not w.isalpha()) or (w.isdigit() and len(w) < 2):
            continue
        if w not in seen:
            seen.append(w)
    return seen[:64]


def fts_query(text: str) -> str | None:
    terms = query_terms(text)
    if not terms:
        return None
    quoted = ['"' + t.replace('"', '""') + '"' for t in terms]
    joiner = " AND " if len(terms) <= AND_MAX_TERMS else " OR "
    return joiner.join(quoted)


def snippet(text: str, terms: list[str], width: int = 220) -> str:
    flat = for_search(text)
    low = flat.lower()
    positions = [low.find(t) for t in terms if low.find(t) >= 0]
    start = max(0, min(positions) - 60) if positions else 0
    out = flat[start : start + width]
    return ("…" if start else "") + out + ("…" if start + width < len(flat) else "")


def search_questions(conn: sqlite3.Connection, text: str, limit: int = 10,
                     filters: Filters | None = None) -> list[dict]:
    q = fts_query(text)
    if q is None:
        return []
    f = filters or Filters()
    where, args = ["question_fts MATCH ?"], [q]
    if f.language:
        where.append("qu.language = ?")
        args.append(f.language)
    if f.year_from:
        where.append("CAST(substr(e.exam_date,1,4) AS INTEGER) >= ?")
        args.append(f.year_from)
    if f.year_to:
        where.append("CAST(substr(e.exam_date,1,4) AS INTEGER) <= ?")
        args.append(f.year_to)
    rows = conn.execute(
        f"""SELECT qu.id, qu.question_no, qu.problem_no, qu.language, qu.problem_text, qu.stem_text,
                   qu.page_start, qu.page_end, qu.parse_ok, e.id AS exam_id, e.exam_date, e.label,
                   d.id AS document_id, d.original_filename, bm25(question_fts, 1.0, 1.5, 0.5) AS score
            FROM question_fts JOIN question qu ON qu.id = question_fts.rowid
            JOIN exam e ON e.id = qu.exam_id JOIN source_document d ON d.id = qu.document_id
            WHERE {' AND '.join(where)} ORDER BY score LIMIT ?""",
        (*args, limit),
    ).fetchall()
    terms = query_terms(text)
    return [
        {
            "type": "question",
            "question_id": r["id"],
            "exam": {"id": r["exam_id"], "date": r["exam_date"], "label": r["label"]},
            "question_no": r["question_no"],
            "problem_no": r["problem_no"],
            "language": r["language"],
            "snippet": snippet(r["problem_text"] + " " + r["stem_text"], terms),
            "citation": {"document_id": r["document_id"], "filename": r["original_filename"],
                         "page": r["page_start"]},
            "parse_ok": bool(r["parse_ok"]),
            "official_answers": official_answers(conn, r["exam_id"], r["question_no"]),
            "score": round(-r["score"], 3),
        }
        for r in rows
    ]


def official_answers(conn: sqlite3.Connection, exam_id: int, question_no: int) -> list[dict]:
    rows = conn.execute(
        """SELECT a.option_no, a.pct_correct, a.page_no, a.excerpt, a.provenance,
                  d.id AS document_id, d.original_filename
           FROM official_answer a JOIN source_document d ON d.id = a.document_id
           WHERE a.exam_id = ? AND a.question_no = ? ORDER BY a.provenance""",
        (exam_id, question_no),
    ).fetchall()
    return [
        {"option": r["option_no"], "pct_correct": r["pct_correct"], "provenance": r["provenance"],
         "excerpt": r["excerpt"],
         "citation": {"document_id": r["document_id"], "filename": r["original_filename"], "page": r["page_no"]}}
        for r in rows
    ]


def search_pages(conn: sqlite3.Connection, text: str, limit: int = 20,
                 filters: Filters | None = None) -> list[dict]:
    q = fts_query(text)
    if q is None:
        return []
    f = filters or Filters()
    where, args = ["page_fts MATCH ?"], [q]
    if f.kinds:
        where.append(f"d.kind IN ({','.join('?' * len(f.kinds))})")
        args.extend(f.kinds)
    if f.language:
        where.append("(d.language = ? OR d.language IS NULL)")
        args.append(f.language)
    if f.year_from:
        where.append("d.academic_year >= ?")
        args.append(f.year_from)
    if f.year_to:
        where.append("d.academic_year <= ?")
        args.append(f.year_to)
    rows = conn.execute(
        f"""SELECT p.document_id, p.page_no, p.text, d.original_filename, d.identifier, d.kind,
                   d.category, d.source_priority, bm25(page_fts) AS score
            FROM page_fts JOIN page p ON p.id = page_fts.rowid JOIN source_document d ON d.id = p.document_id
            WHERE {' AND '.join(where)} AND d.superseded_by IS NULL
            ORDER BY score LIMIT ?""",
        (*args, limit),
    ).fetchall()
    terms = query_terms(text)
    return [
        {
            "type": "page",
            "document_id": r["document_id"],
            "filename": r["original_filename"],
            "identifier": r["identifier"],
            "kind": r["kind"],
            "category": r["category"],
            "source_priority": r["source_priority"],
            "page": r["page_no"],
            "snippet": snippet(r["text"], terms),
            "score": round(-r["score"], 3),
        }
        for r in rows
    ]
