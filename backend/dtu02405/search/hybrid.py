"""Hybrid retrieval: keyword (FTS5/BM25) + semantic vectors + math concepts.

Each engine ranks candidates on its own; the ranks are combined with weighted
reciprocal-rank fusion (RRF), which needs no score calibration between engines.
A small method-aware term then rewards candidates whose math concepts
(distribution, operator, technique) match the query's, so a question that only
shares words with the query sinks below one solved the same way.

Similar-question search uses the same engines seeded with a stored question and
adds a method check: topic tags and core concepts are compared and every match
is labelled ``same_method``, ``related`` or ``different_method`` (the "same
keywords, different method" case) instead of being presented as a match.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

import numpy as np

from . import mathterms, vectors
from .embedding import Embedder
from .fts import fts_query, official_answers, query_terms, snippet

RRF_K = 60
WEIGHTS = {"keyword": 1.0, "semantic": 1.0, "math": 0.5}
METHOD_BONUS = 0.02    # a perfect concept match is worth a little more than one top-rank engine vote
CANDIDATES = 200
CORE_PREFIXES = ("dist:", "concept:")


@dataclass
class SearchFilters:
    language: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    exam_id: int | None = None
    topics: list[str] = field(default_factory=list)     # topic codes; "4" matches 4, 4.2, 4.2.x
    concepts: list[str] = field(default_factory=list)   # mathterms tokens that must all be present
    kinds: list[str] = field(default_factory=list)      # document kinds, for pages

    def any_question_filter(self) -> bool:
        return bool(self.language or self.year_from or self.year_to or self.exam_id or self.topics)

    def any_page_filter(self) -> bool:
        return bool(self.language or self.year_from or self.year_to or self.topics or self.kinds)


# --------------------------------------------------------------------------- filters


def _topic_clause(target_type: str, id_expr: str, topics: list[str], args: list) -> str:
    likes = " OR ".join("(t.code = ? OR t.code LIKE ?)" for _ in topics)
    for code in topics:
        args.extend([code, code + ".%"])
    return (f"EXISTS (SELECT 1 FROM classification c JOIN topic t ON t.id = c.topic_id "
            f"WHERE c.target_type = '{target_type}' AND c.target_id = {id_expr} AND ({likes}))")


def allowed_questions(conn: sqlite3.Connection, f: SearchFilters) -> set[int] | None:
    if not f.any_question_filter():
        return None
    where, args = ["1=1"], []
    if f.language:
        where.append("q.language = ?")
        args.append(f.language)
    if f.year_from:
        where.append("CAST(substr(e.exam_date,1,4) AS INTEGER) >= ?")
        args.append(f.year_from)
    if f.year_to:
        where.append("CAST(substr(e.exam_date,1,4) AS INTEGER) <= ?")
        args.append(f.year_to)
    if f.exam_id:
        where.append("q.exam_id = ?")
        args.append(f.exam_id)
    if f.topics:
        where.append(_topic_clause("question", "q.id", f.topics, args))
    sql = f"SELECT q.id FROM question q JOIN exam e ON e.id = q.exam_id WHERE {' AND '.join(where)}"
    return {r[0] for r in conn.execute(sql, args)}


def allowed_pages(conn: sqlite3.Connection, f: SearchFilters) -> set[int] | None:
    if not f.any_page_filter():
        return None
    where, args = ["d.superseded_by IS NULL"], []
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
    if f.topics:
        where.append(_topic_clause("document", "d.id", f.topics, args))
    sql = f"SELECT p.id FROM page p JOIN source_document d ON d.id = p.document_id WHERE {' AND '.join(where)}"
    return {r[0] for r in conn.execute(sql, args)}


# --------------------------------------------------------------------------- engines


def _keyword(conn: sqlite3.Connection, text: str, table: str, allowed: set[int] | None) -> list[tuple[int, float]]:
    q = fts_query(text)
    if q is None:
        return []
    weights = "bm25(question_fts, 1.0, 1.5, 0.5)" if table == "question_fts" else "bm25(page_fts)"
    sql = f"SELECT rowid, {weights} AS s FROM {table} WHERE {table} MATCH ? ORDER BY s LIMIT ?"
    rows = conn.execute(sql, (q, CANDIDATES * 2)).fetchall()
    if not rows and " AND " in q:  # short query with one unmatched word: fall back to OR
        rows = conn.execute(sql, (q.replace(" AND ", " OR "), CANDIDATES * 2)).fetchall()
    out = [(int(r[0]), -float(r[1])) for r in rows if allowed is None or r[0] in allowed]
    return out[:CANDIDATES]


def _core(tokens: list[str]) -> set[str]:
    return {t for t in tokens if t.startswith(CORE_PREFIXES)}


def concept_similarity(a: list[str], b: list[str]) -> float:
    """Weighted Jaccard: distributions and techniques count twice as much as operators and symbols."""
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    w = lambda t: 2.0 if t.startswith(CORE_PREFIXES) else (1.0 if t.startswith("op:") else 0.5)  # noqa: E731
    inter = sum(w(t) for t in sa & sb)
    union = sum(w(t) for t in sa | sb)
    return inter / union if union else 0.0


@dataclass
class _Fused:
    target_id: int
    score: float = 0.0
    ranks: dict[str, int] = field(default_factory=dict)
    raw: dict[str, float] = field(default_factory=dict)


def fuse(rankings: dict[str, list[tuple[int, float]]], weights: dict[str, float] | None = None) -> dict[int, _Fused]:
    weights = weights or WEIGHTS
    out: dict[int, _Fused] = {}
    for engine, ranked in rankings.items():
        w = weights.get(engine, 1.0)
        for rank, (tid, raw) in enumerate(ranked, start=1):
            f = out.setdefault(tid, _Fused(tid))
            f.score += w / (RRF_K + rank)
            f.ranks[engine] = rank
            f.raw[engine] = round(raw, 4)
    return out


def _rank(conn: sqlite3.Connection, embedder: Embedder | None, target_type: str, text: str,
          qvec: np.ndarray | None, tokens: list[str], allowed: set[int] | None,
          required: list[str]) -> list[_Fused]:
    table = "question_fts" if target_type == "question" else "page_fts"
    rankings = {"keyword": _keyword(conn, text, table, allowed)}
    if embedder is not None:
        rankings["semantic"] = vectors.vector_search(
            conn, embedder, qvec if qvec is not None else text, target_type, CANDIDATES, allowed)
    rankings["math"] = vectors.math_search(conn, tokens, target_type, CANDIDATES, allowed)
    fused = fuse(rankings)
    terms = vectors.terms_of(conn, target_type, fused)
    for f in fused.values():
        cand = terms.get(f.target_id, [])
        f.raw["concepts"] = round(concept_similarity(tokens, cand), 3)
        f.score += METHOD_BONUS * f.raw["concepts"]
        f.raw["_terms"] = cand  # type: ignore[assignment]
    items = sorted(fused.values(), key=lambda f: -f.score)
    if required:
        items = [f for f in items if set(required) <= set(f.raw["_terms"])]  # type: ignore[arg-type]
    return items


# --------------------------------------------------------------------------- results


def _match_info(f: _Fused, tokens: list[str]) -> dict:
    cand: list[str] = f.raw.get("_terms", [])  # type: ignore[assignment]
    ov = mathterms.overlap(tokens, cand)
    return {"engines": f.ranks, "scores": {k: v for k, v in f.raw.items() if not k.startswith("_")},
            "shared_concepts": ov["shared"], "shared_concept_labels": mathterms.labels(ov["shared"])}


def _question_rows(conn: sqlite3.Connection, ids: list[int]) -> dict[int, sqlite3.Row]:
    if not ids:
        return {}
    rows = conn.execute(
        f"""SELECT qu.id, qu.question_no, qu.problem_no, qu.language, qu.problem_text, qu.stem_text,
                   qu.page_start, qu.parse_ok, e.id AS exam_id, e.exam_date, e.label,
                   d.id AS document_id, d.original_filename
            FROM question qu JOIN exam e ON e.id = qu.exam_id JOIN source_document d ON d.id = qu.document_id
            WHERE qu.id IN ({','.join('?' * len(ids))})""", ids).fetchall()
    return {r["id"]: r for r in rows}


def _topics(conn: sqlite3.Connection, target_type: str, ids: list[int]) -> dict[int, list[dict]]:
    if not ids:
        return {}
    out: dict[int, list[dict]] = {}
    for r in conn.execute(
        f"""SELECT c.target_id, t.code, t.name_en, t.name_da, c.role, c.method, c.reviewed
            FROM classification c JOIN topic t ON t.id = c.topic_id
            WHERE c.target_type = ? AND c.target_id IN ({','.join('?' * len(ids))})
            ORDER BY c.role = 'primary' DESC, t.code""", (target_type, *ids)):
        out.setdefault(r["target_id"], []).append(
            {"code": r["code"], "name_en": r["name_en"], "name_da": r["name_da"], "role": r["role"],
             "method": r["method"], "reviewed": bool(r["reviewed"])})
    return out


def _question_results(conn: sqlite3.Connection, fused: list[_Fused], text: str, tokens: list[str],
                      limit: int, group_languages: bool, exclude: set[tuple[int, int]] = frozenset()) -> list[dict]:
    head = fused[: limit * 4 + 10]
    rows = _question_rows(conn, [f.target_id for f in head])
    topics = _topics(conn, "question", list(rows))
    words = query_terms(text)
    out: list[dict] = []
    groups: dict[tuple[int, int], dict] = {}
    for f in head:
        r = rows.get(f.target_id)
        if r is None:
            continue
        key = (r["exam_id"], r["question_no"])
        if key in exclude:
            continue
        if group_languages and key in groups:
            groups[key]["also_in"].append({"language": r["language"], "question_id": r["id"]})
            continue
        if len(out) >= limit:
            continue
        item = {
            "type": "question",
            "question_id": r["id"],
            "exam": {"id": r["exam_id"], "date": r["exam_date"], "label": r["label"]},
            "question_no": r["question_no"],
            "problem_no": r["problem_no"],
            "language": r["language"],
            "snippet": snippet(r["problem_text"] + " " + r["stem_text"], words),
            "citation": {"document_id": r["document_id"], "filename": r["original_filename"],
                         "page": r["page_start"]},
            "parse_ok": bool(r["parse_ok"]),
            "official_answers": official_answers(conn, r["exam_id"], r["question_no"]),
            "topics": topics.get(r["id"], []),
            "score": round(f.score * 1000, 3),
            "match": _match_info(f, tokens),
            "also_in": [],
        }
        groups[key] = item
        out.append(item)
    return out


def _page_results(conn: sqlite3.Connection, fused: list[_Fused], text: str, tokens: list[str],
                  limit: int) -> list[dict]:
    head = fused[: limit * 2]
    ids = [f.target_id for f in head]
    if not ids:
        return []
    rows = {r["id"]: r for r in conn.execute(
        f"""SELECT p.id, p.document_id, p.page_no, p.text, d.original_filename, d.identifier, d.kind,
                   d.category, d.source_priority
            FROM page p JOIN source_document d ON d.id = p.document_id
            WHERE p.id IN ({','.join('?' * len(ids))})""", ids)}
    words = query_terms(text)
    scored = []
    for f in head:
        r = rows.get(f.target_id)
        if r is None:
            continue
        # Small boost for official DTU / Pitman material over external references (priority 1..7).
        boost = 1.0 + 0.04 * (7 - min(7, max(1, r["source_priority"] or 7)))
        scored.append((f.score * boost, f, r))
    scored.sort(key=lambda x: -x[0])
    return [
        {
            "type": "page",
            "page_id": r["id"],
            "document_id": r["document_id"],
            "filename": r["original_filename"],
            "identifier": r["identifier"],
            "kind": r["kind"],
            "category": r["category"],
            "source_priority": r["source_priority"],
            "page": r["page_no"],
            "snippet": snippet(r["text"], words),
            "score": round(s * 1000, 3),
            "match": _match_info(f, tokens),
        }
        for s, f, r in scored[:limit]
    ]


def hybrid_search(conn: sqlite3.Connection, text: str, embedder: Embedder | None, limit: int = 10,
                  filters: SearchFilters | None = None, include_pages: bool = True,
                  group_languages: bool = True) -> dict:
    """Search questions and pages with all engines. ``embedder=None`` runs keyword + math only."""
    vectors.ensure_schema(conn)
    f = filters or SearchFilters()
    tokens = mathterms.extract(text)
    qvec = embedder.embed_queries([text])[0] if embedder is not None else None
    questions: list[dict] = []
    if not f.kinds or "exam" in f.kinds:
        ranked = _rank(conn, embedder, "question", text, qvec, tokens, allowed_questions(conn, f), f.concepts)
        questions = _question_results(conn, ranked, text, tokens, limit, group_languages)
    pages: list[dict] = []
    if include_pages:
        ranked = _rank(conn, embedder, "page", text, qvec, tokens, allowed_pages(conn, f), f.concepts)
        pages = _page_results(conn, ranked, text, tokens, limit * 2)
    return {"terms": query_terms(text), "concepts": tokens, "concept_labels": mathterms.labels(tokens),
            "questions": questions, "pages": pages,
            "engines": ["keyword", "math"] + (["semantic"] if embedder is not None else []),
            "model_id": embedder.model_id if embedder is not None else None}


# --------------------------------------------------------------------------- similar questions


def method_verdict(topics_a: list[str], topics_b: list[str], terms_a: list[str], terms_b: list[str]) -> dict:
    """Compare two questions' method signals. Topics come from classification, terms from mathterms."""
    core_a, core_b = _core(terms_a), _core(terms_b)
    core_j = len(core_a & core_b) / len(core_a | core_b) if core_a | core_b else 0.0
    sec_a = {t for t in topics_a if "." in t}
    sec_b = {t for t in topics_b if "." in t}
    topics_known = bool(sec_a and sec_b)
    same_topic = bool(sec_a & sec_b)
    reasons: list[str] = []
    if topics_known:
        reasons.append("same Pitman section" if same_topic else
                       f"different Pitman section ({', '.join(sorted(sec_a))} vs {', '.join(sorted(sec_b))})")
    if core_a or core_b:
        shared = sorted(core_a & core_b)
        if shared:
            reasons.append("shared: " + ", ".join(mathterms.labels(shared, "en")))
        differ = sorted(core_a ^ core_b)
        if differ:
            reasons.append("differs: " + ", ".join(mathterms.labels(differ, "en")))
    if topics_known and not same_topic:
        verdict = "different_method"
    elif (core_a and core_b and core_j >= 0.5 and (same_topic or not topics_known)
          and (_techniques_agree(core_a, core_b))):
        verdict = "same_method"
    elif core_a and core_b and core_j < 0.25:
        verdict = "different_method"
    else:
        verdict = "related"
    return {"verdict": verdict, "concept_overlap": round(core_j, 3), "reasons": reasons}


def _techniques_agree(a: set[str], b: set[str]) -> bool:
    """When either side names a technique (memoryless, Bayes, CLT, ...), they must share one."""
    ta = {t for t in a if t.startswith("concept:")}
    tb = {t for t in b if t.startswith("concept:")}
    return not (ta or tb) or bool(ta & tb)


def _topic_codes(conn: sqlite3.Connection, qid: int) -> list[str]:
    return [t["code"] for t in _topics(conn, "question", [qid]).get(qid, [])]


def similar_questions(conn: sqlite3.Connection, question_id: int, embedder: Embedder | None,
                      limit: int = 10, filters: SearchFilters | None = None) -> dict:
    """Questions from other exams that look like ``question_id``, each with a method verdict."""
    vectors.ensure_schema(conn)
    src = conn.execute("SELECT id, exam_id, question_no, problem_text, stem_text FROM question WHERE id = ?",
                       (question_id,)).fetchone()
    if src is None:
        raise KeyError(question_id)
    text = vectors.question_text(src["problem_text"], src["stem_text"])
    tokens = mathterms.extract(text)
    qvec = None
    if embedder is not None:
        qvec = vectors.vector_of(conn, embedder.model_id, "question", question_id)
        if qvec is None:
            qvec = embedder.embed_queries([text])[0]
    f = filters or SearchFilters()
    ranked = _rank(conn, embedder, "question", text, qvec, tokens, allowed_questions(conn, f), f.concepts)
    # Same sitting (any language) is the question itself or its siblings in one problem: leave out.
    exclude = {(src["exam_id"], src["question_no"])}
    sitting = {(src["exam_id"], r[0]) for r in conn.execute(
        "SELECT question_no FROM question WHERE exam_id = ?", (src["exam_id"],))}
    items = _question_results(conn, ranked, text, tokens, limit * 2, True, exclude | sitting)
    src_topics = _topic_codes(conn, question_id)
    order = {"same_method": 0, "related": 1, "different_method": 2}
    for it in items:
        v = method_verdict(src_topics, [t["code"] for t in it["topics"]], tokens,
                           vectors.terms_of(conn, "question", [it["question_id"]]).get(it["question_id"], []))
        if v["verdict"] == "different_method" and it["match"]["engines"].get("keyword", 999) <= 10:
            v["label"] = "same keywords, different method"
        else:
            v["label"] = {"same_method": "same method", "related": "related",
                          "different_method": "different method"}[v["verdict"]]
        it["method_check"] = v
    # Stable sort keeps fused order inside each verdict group.
    items.sort(key=lambda it: order[it["method_check"]["verdict"]])
    return {"question_id": question_id, "concepts": tokens, "concept_labels": mathterms.labels(tokens),
            "topics": src_topics, "results": items[:limit],
            "model_id": embedder.model_id if embedder is not None else None}


def similar_to_text(conn: sqlite3.Connection, text: str, embedder: Embedder | None, limit: int = 10,
                    filters: SearchFilters | None = None) -> dict:
    """A new (pasted) question: hybrid search over questions, labelled by concept agreement."""
    res = hybrid_search(conn, text, embedder, limit, filters, include_pages=False)
    tokens = res["concepts"]
    for it in res["questions"]:
        terms = vectors.terms_of(conn, "question", [it["question_id"]]).get(it["question_id"], [])
        v = method_verdict([], [], tokens, terms)
        v["label"] = {"same_method": "same method", "related": "related",
                      "different_method": "different method"}[v["verdict"]]
        it["method_check"] = v
    return {"concepts": tokens, "concept_labels": res["concept_labels"], "results": res["questions"],
            "model_id": res["model_id"]}
