"""Run the classifier over the question table and persist the results.

Manual or reviewed classifications are never overwritten: a question with any
manual or reviewed topic row keeps it, and only rows written by the rule
classifier (method = 'rule', reviewed = 0) are replaced on a re-run.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import engine
from .engine import Classification, Rules, classify_text

_LABEL = r"(?:spørgsmål|sporgsmal|question|opgave|problem)"


@dataclass
class RunReport:
    classified: int = 0
    skipped_manual: int = 0
    needs_review: int = 0
    unmatched: int = 0
    by_section: Counter = field(default_factory=Counter)
    confidence_bands: Counter = field(default_factory=Counter)
    version: str = ""

    def to_dict(self) -> dict:
        return {
            "classifier_version": self.version,
            "classified": self.classified,
            "skipped_manual": self.skipped_manual,
            "needs_review": self.needs_review,
            "unmatched": self.unmatched,
            "by_section": dict(sorted(self.by_section.items())),
            "confidence_bands": dict(sorted(self.confidence_bands.items())),
        }


def _band(c: float) -> str:
    return "high (>=0.75)" if c >= 0.75 else "medium (0.45-0.75)" if c >= 0.45 else "low (<0.45)"


def solution_segment(page_text: str, question_no: int) -> str:
    """The part of a worked-solution page that belongs to one question, or ''."""
    text = page_text or ""
    starts = [m for m in re.finditer(rf"{_LABEL}\s*(\d{{1,2}})\b", text, re.I)]
    for i, m in enumerate(starts):
        if int(m.group(1)) == question_no:
            end = next((n.start() for n in starts[i + 1:] if int(n.group(1)) != question_no), len(text))
            return text[m.start():end]
    return ""


def solution_text(conn: sqlite3.Connection, exam_id: int, question_no: int) -> str:
    """The official worked-solution text for one question ('' when there is none).

    The answer row points at the page where the question's solution starts; the
    solution may run onto the next page, so both are joined before cutting.
    """
    out = []
    for a in conn.execute(
            """SELECT document_id, page_no FROM official_answer
               WHERE exam_id = ? AND question_no = ? AND provenance = 'official_exam_solution'""",
            (exam_id, question_no)).fetchall():
        pages = conn.execute("SELECT text FROM page WHERE document_id = ? AND page_no IN (?, ?) ORDER BY page_no",
                             (a["document_id"], a["page_no"], a["page_no"] + 1)).fetchall()
        out.append(solution_segment("\n".join(r["text"] for r in pages), question_no))
    return " ".join(out)


def _topic_ids(conn: sqlite3.Connection) -> dict[str, int]:
    return {r["code"]: r["id"] for r in conn.execute("SELECT id, code FROM topic")}


def _tag_ids(conn: sqlite3.Connection) -> dict[str, int]:
    return {f"{r['kind']}:{r['code']}": r["id"] for r in conn.execute("SELECT id, kind, code FROM tag")}


def classify_question_row(conn: sqlite3.Connection, q: sqlite3.Row, rules: Rules | None = None) -> Classification:
    options = " ".join(r["text"] for r in conn.execute(
        "SELECT text FROM answer_option WHERE question_id = ? AND option_no < 6 ORDER BY option_no", (q["id"],)))
    problem = q["problem_text"]
    if not problem.strip():
        # Some English papers parse without the shared problem text; the Danish
        # version of the same question carries it, and the rules are bilingual.
        row = conn.execute("""SELECT problem_text FROM question WHERE exam_id = ? AND question_no = ? AND id != ?
                              AND TRIM(problem_text) != '' LIMIT 1""", (q["exam_id"], q["question_no"], q["id"])).fetchone()
        problem = row["problem_text"] if row else ""
    result = classify_text(problem, q["stem_text"], options,
                           solution_text(conn, q["exam_id"], q["question_no"]), rules or engine.default_rules())
    if not q["parse_ok"]:
        result.needs_review = True
        result.review_reason = "; ".join(filter(None, ["question text did not parse cleanly", result.review_reason]))
    return result


def _has_manual(conn: sqlite3.Connection, qid: int) -> bool:
    return conn.execute(
        """SELECT 1 FROM classification WHERE target_type = 'question' AND target_id = ?
           AND (method = 'manual' OR reviewed = 1) LIMIT 1""", (qid,)).fetchone() is not None


def save(conn: sqlite3.Connection, qid: int, result: Classification,
         topic_ids: dict[str, int], tag_ids: dict[str, int]) -> None:
    conn.execute("DELETE FROM classification WHERE target_type = 'question' AND target_id = ? "
                 "AND method = 'rule' AND reviewed = 0", (qid,))
    conn.execute("DELETE FROM question_tag WHERE question_id = ? AND method = 'rule' AND reviewed = 0", (qid,))
    if result.section and result.section not in topic_ids:
        # A rules file that names a section missing from the taxonomy: store nothing
        # rather than secondary rows without a primary.
        result.needs_review, result.review_reason = True, f"unknown section {result.section}"
        result.section, result.problem_type, result.secondary = None, None, []
    by_code = {s.code: s for s in result.sections}
    rows: list[tuple[str, str, float, list[str]]] = []
    if result.section:
        rows.append((result.section, "primary", result.confidence, by_code[result.section].evidence))
        for code in result.secondary:
            rows.append((code, "secondary", None, by_code[code].evidence))
    if result.problem_type:
        pt = next(p for p in result.problem_types if p.code == result.problem_type)
        rows.append((result.problem_type, "problem_type", result.confidence, pt.evidence))
    for code, role, conf, evidence in rows:
        if code not in topic_ids:
            continue
        conn.execute(
            """INSERT OR IGNORE INTO classification
               (target_type, target_id, topic_id, role, method, confidence, reviewed, evidence, needs_review)
               VALUES ('question', ?, ?, ?, 'rule', ?, 0, ?, ?)""",
            (qid, topic_ids[code], role, conf, json.dumps(evidence, ensure_ascii=False),
             int(result.needs_review) if role == "primary" else 0))
    for tag, conf, evidence in result.tags:
        if tag in tag_ids:
            conn.execute(
                """INSERT OR IGNORE INTO question_tag(question_id, tag_id, method, confidence, evidence)
                   VALUES (?, ?, 'rule', ?, ?)""", (qid, tag_ids[tag], conf, json.dumps(evidence, ensure_ascii=False)))
    conn.execute(
        """INSERT INTO classification_run(question_id, classifier_version, confidence, needs_review, review_reason,
                                          created_at) VALUES (?,?,?,?,?,?)
           ON CONFLICT(question_id) DO UPDATE SET classifier_version = excluded.classifier_version,
             confidence = excluded.confidence, needs_review = excluded.needs_review,
             review_reason = excluded.review_reason, created_at = excluded.created_at""",
        (qid, result.version, result.confidence, int(result.needs_review), result.review_reason,
         datetime.now(timezone.utc).isoformat(timespec="seconds")))


def classify_all(conn: sqlite3.Connection, rules: Rules | None = None) -> RunReport:
    rules = rules or engine.default_rules()
    report = RunReport(version=rules.version)
    topic_ids, tag_ids = _topic_ids(conn), _tag_ids(conn)
    questions = conn.execute("SELECT id, exam_id, question_no, problem_text, stem_text, parse_ok FROM question "
                             "ORDER BY id").fetchall()
    with conn:
        for q in questions:
            if _has_manual(conn, q["id"]):
                report.skipped_manual += 1
                continue
            result = classify_question_row(conn, q, rules)
            save(conn, q["id"], result, topic_ids, tag_ids)
            report.classified += 1
            report.needs_review += int(result.needs_review)
            report.unmatched += int(result.section is None)
            report.by_section[result.section or "none"] += 1
            report.confidence_bands[_band(result.confidence)] += 1
    return report


def set_manual(conn: sqlite3.Connection, question_id: int, section: str, problem_type: str | None = None) -> None:
    """Record a reviewed, manual classification that later rule runs will keep."""
    topic_ids = _topic_ids(conn)
    if not conn.execute("SELECT 1 FROM question WHERE id = ?", (question_id,)).fetchone():
        raise KeyError(f"question {question_id}")
    if section not in topic_ids or section.count(".") != 1:
        raise KeyError(section)
    if problem_type and (problem_type not in topic_ids or engine.section_of(problem_type) != section):
        raise KeyError(problem_type)
    with conn:
        conn.execute("DELETE FROM classification WHERE target_type = 'question' AND target_id = ? "
                     "AND role IN ('primary', 'problem_type')", (question_id,))
        conn.execute("DELETE FROM classification WHERE target_type = 'question' AND target_id = ? AND method = 'rule'",
                     (question_id,))
        conn.execute("""INSERT INTO classification(target_type, target_id, topic_id, role, method, confidence,
                        reviewed, needs_review) VALUES ('question', ?, ?, 'primary', 'manual', 1.0, 1, 0)""",
                     (question_id, topic_ids[section]))
        if problem_type:
            conn.execute("""INSERT INTO classification(target_type, target_id, topic_id, role, method, confidence,
                            reviewed, needs_review) VALUES ('question', ?, ?, 'problem_type', 'manual', 1.0, 1, 0)""",
                         (question_id, topic_ids[problem_type]))
        conn.execute("UPDATE classification_run SET needs_review = 0, review_reason = 'reviewed by hand' "
                     "WHERE question_id = ?", (question_id,))
