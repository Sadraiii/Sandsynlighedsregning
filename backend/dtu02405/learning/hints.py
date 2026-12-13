"""Progressive hints for one exam question.

Level 1: which Pitman topic/section this is (generated).
Level 2: method / recognition pattern - recognition flashcards for the topic, or a
         built-in method sentence per chapter (generated).
Level 3: the official worked solution, verbatim with citation (not generated).
         Only present when an official worked solution was imported. It usually
         reveals the answer.

Each hint: {"level", "kind", "title", "text", "reference", "generated", "citation"}.
`citation` is a {document_id, filename, page} dict for official text, else None.
"""
from __future__ import annotations

import sqlite3

from .questions import LoadedQuestion

MAX_LEVEL = 3

CHAPTER_METHOD: dict[str, str] = {
    "1": "Write down the sample space and the event explicitly. Look for a complement (P(at least one) = "
         "1 - P(none)), inclusion-exclusion for unions, the multiplication rule P(AB) = P(A)P(B|A), and Bayes' "
         "rule when the question reverses a conditional (asks P(cause | observation)).",
    "2": "Identify n independent trials with success probability p: the count is binomial(n, p). For large n use "
         "the normal approximation (mean np, SD sqrt(np(1-p)), continuity correction); for large n and small p use "
         "Poisson(np). Sampling without replacement from a finite population is hypergeometric.",
    "3": "Name the distribution of the random variable first. Use linearity of expectation (indicators for counts), "
         "Var(X) = E(X^2) - E(X)^2, Var of a sum of independent variables is the sum of variances; "
         "for sums of many i.i.d. terms use the CLT.",
    "4": "Write down the density or CDF. P(a < X < b) = F(b) - F(a); standardise normals with Z = (X - mu)/sigma; "
         "the exponential is memoryless with P(T > t) = e^(-lambda t); for a function Y = g(X) go through the CDF "
         "of Y and differentiate; for max/min use P(max <= x) = F(x)^n and P(min > x) = (1 - F(x))^n.",
    "5": "Write down the joint density and the region of the event, then integrate over that region (draw it). "
         "Independent variables have a product density. For sums use convolution; for uniform points in a region "
         "probability = area ratio.",
    "6": "Condition on the variable you know and use the rule of average conditional probabilities / "
         "expectations: E(X) = E(E(X|Y)). Cov(X, Y) = E(XY) - E(X)E(Y), Var(X + Y) = Var X + Var Y + 2 Cov(X, Y), "
         "Corr = Cov / (SD_X SD_Y).",
}


def _topic_names(conn: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {r["code"]: r for r in conn.execute("SELECT code, name_en, name_da, pitman_pages FROM topic")}


def _level1(conn: sqlite3.Connection, q: LoadedQuestion) -> list[dict]:
    if not q.topics:
        return [{"level": 1, "kind": "topic", "title": "Topic not classified yet",
                 "text": "No topic is recorded for this question. Read the stem: which random variable is "
                         "asked about, and which distribution does the setup describe?",
                 "reference": None, "generated": True, "citation": None}]
    topics = _topic_names(conn)
    parts = []
    refs = []
    for t in q.topics:
        chapter = topics.get(t.code.split(".")[0])
        row = topics.get(t.code)
        pages = f", pp. {row['pitman_pages']}" if row is not None and row["pitman_pages"] else ""
        chap = f" (chapter {chapter['code']}: {chapter['name_en']})" if chapter is not None and chapter["code"] != t.code else ""
        parts.append(f"Pitman {t.code} {t.name_en}{chap}{pages}")
        refs.append(f"Pitman {t.code}{pages}")
    guessed = any(t.method == "guess" for t in q.topics)
    note = " (guessed from keywords in the question text; not reviewed)" if guessed else ""
    return [{"level": 1, "kind": "topic", "title": "Which topic is this?",
             "text": "This question is about " + "; ".join(parts) + note + ".",
             "reference": "; ".join(refs), "generated": True, "citation": None}]


def _ensure_flashcards(conn: sqlite3.Connection) -> None:
    try:
        from .flashcards import ensure_seeded  # type: ignore[attr-defined]
    except ImportError:
        return
    try:
        ensure_seeded(conn)
    except Exception:  # noqa: BLE001 - hints must not fail because the deck could not be seeded
        return


def _level2(conn: sqlite3.Connection, q: LoadedQuestion) -> list[dict]:
    _ensure_flashcards(conn)
    codes = [t.code for t in q.topics]
    hints: list[dict] = []
    if codes:
        marks = ",".join("?" * len(codes))
        rows = conn.execute(
            f"""SELECT front, back, reference, topic_code FROM flashcard
                WHERE deck = 'recognition' AND topic_code IN ({marks}) ORDER BY topic_code, id LIMIT 6""",
            codes,
        ).fetchall()
        order = {c: i for i, c in enumerate(codes)}
        for r in sorted(rows, key=lambda r: order.get(r["topic_code"], 99))[:3]:
            hints.append({"level": 2, "kind": "method", "title": f"Recognise the pattern ({r['topic_code']})",
                          "text": f"{r['front']}\n→ {r['back']}", "reference": r["reference"],
                          "generated": True, "citation": None})
    if not hints:
        chapters = list(dict.fromkeys(c.split(".")[0] for c in codes)) or []
        for ch in chapters[:2]:
            if ch in CHAPTER_METHOD:
                hints.append({"level": 2, "kind": "method", "title": f"Method (chapter {ch})",
                              "text": CHAPTER_METHOD[ch], "reference": f"Pitman chapter {ch}",
                              "generated": True, "citation": None})
    if not hints:
        hints.append({"level": 2, "kind": "method", "title": "Method",
                      "text": "Translate the text into events or random variables, name their distribution, then "
                              "write the asked quantity as a formula before computing. Check each option against "
                              "quick sanity bounds (0 <= P <= 1, variance >= 0).",
                      "reference": None, "generated": True, "citation": None})
    return hints


def solution_pages(conn: sqlite3.Connection, q: LoadedQuestion) -> list[dict]:
    """Official worked-solution pages for the question (same rule as GET /questions/{id})."""
    pages: list[dict] = []
    seen: set[tuple[int, int]] = set()
    for a in q.official_answers:
        if a["provenance"] != "official_exam_solution":
            continue
        c = a["citation"]
        for page_no in (c["page"], c["page"] + 1):
            if (c["document_id"], page_no) in seen:
                continue
            row = conn.execute("SELECT text FROM page WHERE document_id = ? AND page_no = ?",
                               (c["document_id"], page_no)).fetchone()
            if row:
                seen.add((c["document_id"], page_no))
                pages.append({"document_id": c["document_id"], "filename": c["filename"], "page": page_no,
                              "text": row["text"], "excerpt": a["excerpt"]})
    return pages


def _level3(conn: sqlite3.Connection, q: LoadedQuestion) -> list[dict]:
    hints = []
    for p in solution_pages(conn, q):
        cite = {"document_id": p["document_id"], "filename": p["filename"], "page": p["page"]}
        hints.append({"level": 3, "kind": "official_solution", "title": "Official worked solution (verbatim)",
                      "text": p["text"], "reference": f"{p['filename']}, p. {p['page']}",
                      "generated": False, "citation": cite})
    return hints


def build_hints(conn: sqlite3.Connection, q: LoadedQuestion) -> list[dict]:
    """All hints for the question, ordered by level. Level 3 appears only when an official
    worked solution exists."""
    return _level1(conn, q) + _level2(conn, q) + _level3(conn, q)
