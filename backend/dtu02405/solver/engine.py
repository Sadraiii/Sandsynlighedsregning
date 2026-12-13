"""The Problem Solver: pasted question text -> sections A to G (docs/SOLVER.md).

Deterministic and offline. Official DTU material (worked solution pages, answer
keys) is shown verbatim and is never overridden by a computed result: if the two
disagree, the response says so and the official answer stands.

Archive match rule (``match_archive``)
--------------------------------------
The pasted text is searched with FTS (top ``MATCH_POOL`` hits). For each hit we
measure how much of the hit's own wording appears in the pasted text, using
distinctive tokens (normalised words and numbers minus stop words):

* ``cov_stem``  share of the question stem's tokens present in the paste,
* ``cov_prob``  the same for the shared problem text ("Opgave"),
* ``cov_all``   the same for stem + problem together.

A hit *qualifies* when at least ``MIN_MATCHED_TOKENS`` of its tokens are present
and either the stem is covered (``cov_stem >= COVER``) and is long enough to be
distinctive on its own or comes with its problem text (``cov_prob >= COVER``),
or the paste is the problem text of a problem that holds only this one question.
Language twins (same exam and question number) count as one question. When two
different questions qualify, the best one is accepted only if its ``cov_all`` is
``MARGIN`` above the runner-up; otherwise there is no match and a warning lists
the candidates. Confidence is ``exact`` when ``cov_all >= EXACT`` and the stem
is covered at that level too (or the question was picked by id), else ``likely``.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from typing import Any

import sympy as sp

from ..search.fts import _STOP, official_answers, query_terms, search_questions, snippet
from ..textnorm import for_search
from . import classify
from .model import Extraction, MethodTemplate, Origin, Ref, Step, to_jsonable
from .official import solution_pages
from .quantities import normalise, parse_value

MATCH_POOL = 8
MIN_MATCHED_TOKENS = 5
COVER = 0.8
EXACT = 0.95
MARGIN = 0.15
STEM_ALONE_MIN_TOKENS = 6
SIMILAR_MAX = 8
CLOSE_CANDIDATE = 0.8   # a runner-up template scoring >= 80 % of the top one is reported


class NotFound(LookupError):
    """Unknown question_id or template_id."""


# ---------------------------------------------------------------------------- tokens

_STOP_NORM = {normalise(w) for w in _STOP}
_TOKEN = re.compile(r"\w+", re.UNICODE)


def tokens(text: str) -> set[str]:
    """Distinctive tokens: normalised words and numbers, stop words removed."""
    return {w for w in _TOKEN.findall(normalise(text or "")) if w not in _STOP_NORM}


def _cov(part: set[str], pasted: set[str]) -> float:
    return len(part & pasted) / len(part) if part else 0.0


# ---------------------------------------------------------------------------- items


def _ref(r: Ref) -> dict:
    return to_jsonable(r)


def item(text: str, origin: Origin, latex: str | None = None, refs: tuple[Ref, ...] = ()) -> dict:
    return {"text": text, "origin": origin.value, "latex": latex, "refs": [_ref(r) for r in refs]}


def _value(v: Any) -> Any:
    if v is None:
        return None
    try:
        return to_jsonable(sp.sympify(v))
    except (sp.SympifyError, TypeError):
        return None


# ---------------------------------------------------------------------------- archive rows


@dataclass
class ArchiveQuestion:
    id: int
    exam_id: int
    exam_label: str
    exam_date: str
    question_no: int
    problem_no: int | None
    language: str
    problem_text: str
    stem_text: str
    document_id: int
    filename: str
    page_start: int

    @property
    def exam(self) -> dict:
        return {"id": self.exam_id, "label": self.exam_label, "date": self.exam_date}

    @property
    def citation(self) -> dict:
        return {"document_id": self.document_id, "filename": self.filename, "page": self.page_start}

    @property
    def twin_key(self) -> tuple[int, int]:
        return (self.exam_id, self.question_no)


_Q_SELECT = """SELECT q.id, q.exam_id, e.label AS exam_label, e.exam_date, q.question_no, q.problem_no,
                      q.language, q.problem_text, q.stem_text, q.document_id, d.original_filename AS filename,
                      q.page_start
               FROM question q JOIN exam e ON e.id = q.exam_id JOIN source_document d ON d.id = q.document_id"""


def _row(r: sqlite3.Row) -> ArchiveQuestion:
    return ArchiveQuestion(r["id"], r["exam_id"], r["exam_label"], r["exam_date"], r["question_no"],
                           r["problem_no"], r["language"], r["problem_text"], r["stem_text"],
                           r["document_id"], r["filename"], r["page_start"])


def load_question(conn: sqlite3.Connection, question_id: int) -> ArchiveQuestion | None:
    r = conn.execute(_Q_SELECT + " WHERE q.id = ?", (question_id,)).fetchone()
    return _row(r) if r else None


def options_of(conn: sqlite3.Connection, question_id: int) -> list[dict]:
    return [{"option_no": r["option_no"], "text": r["text"]} for r in conn.execute(
        "SELECT option_no, text FROM answer_option WHERE question_id = ? ORDER BY option_no", (question_id,))]


def _problem_size(conn: sqlite3.Connection, q: ArchiveQuestion) -> int:
    if q.problem_no is None:
        return 0
    return conn.execute("SELECT COUNT(*) FROM question WHERE exam_id = ? AND language = ? AND problem_no = ?",
                        (q.exam_id, q.language, q.problem_no)).fetchone()[0]


# ---------------------------------------------------------------------------- match


@dataclass
class Match:
    question: ArchiveQuestion
    confidence: str
    cov_all: float


@dataclass
class _Scored:
    q: ArchiveQuestion
    cov_stem: float
    cov_prob: float
    cov_all: float
    qualifies: bool


def _score_hit(conn: sqlite3.Connection, q: ArchiveQuestion, pasted: set[str]) -> _Scored:
    s, p = tokens(q.stem_text), tokens(q.problem_text)
    cov_stem, cov_prob, cov_all = _cov(s, pasted), _cov(p, pasted), _cov(s | p, pasted)
    matched = len((s | p) & pasted)
    stem_ok = bool(s) and cov_stem >= COVER and (len(s) >= STEM_ALONE_MIN_TOKENS or (bool(p) and cov_prob >= COVER))
    problem_ok = len(p) >= STEM_ALONE_MIN_TOKENS and cov_prob >= COVER and _problem_size(conn, q) == 1
    return _Scored(q, cov_stem, cov_prob, cov_all, matched >= MIN_MATCHED_TOKENS and (stem_ok or problem_ok))


def match_archive(conn: sqlite3.Connection, text: str, warnings: list[str]) -> Match | None:
    """The archive question the pasted text reproduces, or None (see module docstring)."""
    try:
        hits = search_questions(conn, text, MATCH_POOL)
    except sqlite3.Error:
        return None
    pasted = tokens(text)
    best_per_twin: dict[tuple[int, int], _Scored] = {}
    for h in hits:
        q = load_question(conn, h["question_id"])
        if q is None:
            continue
        sc = _score_hit(conn, q, pasted)
        if not sc.qualifies:
            continue
        prev = best_per_twin.get(q.twin_key)
        if prev is None or (sc.cov_all, sc.cov_stem) > (prev.cov_all, prev.cov_stem):
            best_per_twin[q.twin_key] = sc
    ranked = sorted(best_per_twin.values(), key=lambda s: (-s.cov_all, -s.cov_stem, s.q.id))
    if not ranked:
        return None
    best = ranked[0]
    if len(ranked) > 1 and best.cov_all - ranked[1].cov_all < MARGIN:
        names = ", ".join(f"{s.q.exam_label} question {s.q.question_no}" for s in ranked[:4])
        warnings.append(f"The pasted text fits several archive questions equally well ({names}); "
                        "no single match is claimed. Open one from the similar questions to see its official material.")
        return None
    exact = best.cov_all >= EXACT and (best.cov_stem >= EXACT or not tokens(best.q.stem_text))
    return Match(best.q, "exact" if exact else "likely", best.cov_all)


# ---------------------------------------------------------------------------- pasted options

_BOX = r"(?:2|□|☐|❒)"
_DONT_KNOW = r"(?:ved\s+ikke|don'?t\s+know|do\s+not\s+know)"
_OPT = r"(.{1,40}?)"
_BOX_LAYOUT = re.compile(
    r"(?<!\S)1\s+" + _BOX + r"\s+" + _OPT
    + "".join(rf"\s+{k}\s+{_BOX}\s+{_OPT}" for k in range(2, 6))
    + rf"\s+6\s+{_BOX}\s+({_DONT_KNOW})", re.I | re.S)
_LINE_OPT = re.compile(r"^[ \t]*([1-6])[ \t]*[).][ \t]+(\S.*?)[ \t]*$", re.M)


def parse_pasted_options(text: str) -> tuple[list[dict], int | None]:
    """Answer options in the pasted text, and where they start; ([], None) unless unambiguous.

    Two layouts are recognised: the exam layout "1 2 8/15 2 2 1/3 ... 6 2 Ved ikke"
    (the check box extracts as "2"), and lines "1) 8/15". Every option except
    "Ved ikke" must parse as a number, otherwise nothing is returned.
    """
    for m in _BOX_LAYOUT.finditer(text):
        texts = [m.group(i).strip() for i in range(1, 6)]
        if all(parse_value(t) is not None for t in texts):
            opts = [{"option_no": i + 1, "text": t} for i, t in enumerate(texts)]
            opts.append({"option_no": 6, "text": m.group(6).strip()})
            return opts, m.start()
    run: list[re.Match[str]] = []
    best: list[re.Match[str]] = []
    for m in _LINE_OPT.finditer(text):
        n = int(m.group(1))
        if n == 1:
            run = [m]
        elif run and n == int(run[-1].group(1)) + 1:
            run.append(m)
        else:
            run = []
        if len(run) > len(best):
            best = list(run)
    if len(best) >= 3:
        texts = [m.group(2) for m in best]
        if all(parse_value(t) is not None or re.fullmatch(_DONT_KNOW, t, re.I) for t in texts):
            return [{"option_no": i + 1, "text": t} for i, t in enumerate(texts)], best[0].start()
    return [], None


# ---------------------------------------------------------------------------- values


def same_value(a: sp.Expr, b: sp.Expr) -> bool:
    """Exact SymPy equality first, then a relative float tolerance of 1e-9."""
    try:
        if sp.simplify(sp.sympify(a) - sp.sympify(b)) == 0:
            return True
    except Exception:  # noqa: BLE001 - symbolic comparison failure falls back to floats
        pass
    try:
        fa, fb = float(sp.N(a)), float(sp.N(b))
    except (TypeError, ValueError):
        return False
    return abs(fa - fb) <= 1e-9 * max(1.0, abs(fa), abs(fb))


def matching_option(value: sp.Expr, options: list[dict]) -> int | None:
    for o in options:
        v = parse_value(o["text"])
        if v is not None and same_value(value, v):
            return int(o["option_no"])
    return None


def _agreed_option(answers: list[dict]) -> int | None:
    opts = {a["option"] for a in answers}
    return next(iter(opts)) if len(opts) == 1 else None


# ---------------------------------------------------------------------------- similar (G)

_TYPE_CACHE: dict[tuple, dict[int, str | None]] = {}


def _db_key(conn: sqlite3.Connection) -> tuple:
    try:
        path = conn.execute("PRAGMA database_list").fetchone()["file"]
    except (sqlite3.Error, IndexError, TypeError):
        path = str(id(conn))
    n, mx = conn.execute("SELECT COUNT(*), COALESCE(MAX(id), 0) FROM question").fetchone()
    nc = conn.execute("SELECT COUNT(*) FROM classification WHERE target_type = 'question'").fetchone()[0]
    return (path or str(id(conn)), n, mx, nc, tuple(t.id for t in classify.all_templates()))


def archive_types(conn: sqlite3.Connection) -> dict[int, str | None]:
    """Top template id of every archive question (cached per process, keyed on the DB contents)."""
    key = _db_key(conn)
    cached = _TYPE_CACHE.get(key)
    if cached is not None:
        return cached
    opts: dict[int, list[str]] = {}
    for r in conn.execute("SELECT question_id, text FROM answer_option ORDER BY question_id, option_no"):
        opts.setdefault(r["question_id"], []).append(r["text"])
    codes = classify.all_archive_codes(conn)
    out: dict[int, str | None] = {}
    for r in conn.execute("SELECT id, problem_text, stem_text FROM question"):
        text = "\n".join([r["problem_text"], r["stem_text"], *opts.get(r["id"], [])])
        ranked = classify.score_templates(text, codes.get(r["id"]))
        out[r["id"]] = ranked[0].id if ranked else None
    _TYPE_CACHE.clear()
    _TYPE_CACHE[key] = out
    return out


def _solution_citation(answers: list[dict]) -> dict | None:
    for a in answers:
        if a["provenance"] == "official_exam_solution":
            c = a["citation"]
            return {"document_id": c["document_id"], "filename": c["filename"], "page": c["page"]}
    return None


def similar_questions(conn: sqlite3.Connection, text: str, template: MethodTemplate | None,
                      exclude: tuple[int, int] | None, language: str | None) -> list[dict]:
    """Section G: same problem type first (with official worked solutions first), then FTS neighbours."""
    try:
        fts_hits = search_questions(conn, text, 30)
    except sqlite3.Error:
        fts_hits = []
    fts_rank = {h["question_id"]: i for i, h in enumerate(fts_hits)}
    types = archive_types(conn) if template else {}
    pool = set(fts_rank) | ({qid for qid, t in types.items() if t == template.id} if template else set())
    by_twin: dict[tuple[int, int], ArchiveQuestion] = {}
    for qid in sorted(pool):
        q = load_question(conn, qid)
        if q is None or q.twin_key == exclude:
            continue
        prev = by_twin.get(q.twin_key)

        def pref(x: ArchiveQuestion) -> tuple:
            return (x.id not in fts_rank, x.language != (language or "da"), x.id)
        if prev is None or pref(q) < pref(prev):
            by_twin[q.twin_key] = q
    rows = []
    for q in by_twin.values():
        same = bool(template) and types.get(q.id) == template.id
        answers = official_answers(conn, q.exam_id, q.question_no)
        sol = _solution_citation(answers)
        rows.append((q, same, answers, sol))
    rows.sort(key=lambda r: (not r[1], r[3] is None, fts_rank.get(r[0].id, 10_000),
                             -(int(r[0].exam_date[:4]) if r[0].exam_date[:4].isdigit() else 0), r[0].id))
    terms = query_terms(text)
    out = []
    for q, same, answers, sol in rows[:SIMILAR_MAX]:
        reasons = []
        if same and template:
            reasons.append(f"same problem type: {template.name_en}")
        if q.id in fts_rank:
            reasons.append("similar wording (full-text search)")
        body = q.problem_text + " " + q.stem_text
        out.append({
            "question_id": q.id, "exam": q.exam, "question_no": q.question_no,
            "snippet": snippet(body, terms) if terms else for_search(body)[:220],
            "same_type": same, "reason": "; ".join(reasons),
            "official_answer": _agreed_option(answers), "solution": sol,
        })
    return out


# ---------------------------------------------------------------------------- solve


def _template_json(t: MethodTemplate) -> dict:
    return {"id": t.id, "name_en": t.name_en, "name_da": t.name_da, "topic_code": t.topic_code,
            "refs": [_ref(r) for r in t.refs]}


def _step_json(s: Step) -> dict:
    return {"description": s.description, "latex": s.latex, "substituted": s.substituted,
            "value": _value(s.value), "origin": Origin(s.origin).value}


def _extraction_json(ex: Extraction) -> dict:
    return {"givens": [{"symbol": g.symbol, "value": _value(g.value), "meaning": g.meaning, "quote": g.quote,
                        "origin": Origin(g.origin).value} for g in ex.givens],
            "asked": ex.asked, "asked_meaning": ex.asked_meaning, "complete": bool(ex.complete),
            "notes": list(ex.notes)}


def list_templates() -> list[dict]:
    return [{"id": t.id, "name_en": t.name_en, "name_da": t.name_da, "topic_code": t.topic_code}
            for t in classify.all_templates()]


def _template_by_id(template_id: str) -> MethodTemplate:
    for t in classify.all_templates():
        if t.id == template_id:
            return t
    raise NotFound(f"unknown template: {template_id}")


def _extracts_completely(t: MethodTemplate, text: str) -> bool:
    try:
        return t.solve is not None and t.extract(text).complete
    except Exception:  # noqa: BLE001
        return False


def solve(conn: sqlite3.Connection, text: str, question_id: int | None = None,
          template_id: str | None = None) -> dict:
    """Solve pasted question text; the JSON of docs/SOLVER.md. Raises NotFound for unknown ids."""
    warnings: list[str] = []
    override = _template_by_id(template_id) if template_id else None

    # --- match
    match: Match | None
    if question_id is not None:
        q = load_question(conn, question_id)
        if q is None:
            raise NotFound(f"question not found: {question_id}")
        match = Match(q, "exact", 1.0)
    else:
        match = match_archive(conn, text, warnings)

    pasted_options, options_at = parse_pasted_options(text)
    work_text = text[:options_at] if options_at else text  # numbers in the options are not givens
    match_json = None
    options: list[dict] = pasted_options
    answers: list[dict] = []
    class_text = text
    if match:
        mq = match.question
        options = options_of(conn, mq.id)
        answers = official_answers(conn, mq.exam_id, mq.question_no)
        class_text = "\n".join([mq.problem_text, mq.stem_text, *(o["text"] for o in options), text])
        match_json = {"question_id": mq.id, "exam": mq.exam, "question_no": mq.question_no,
                      "problem_no": mq.problem_no, "language": mq.language, "confidence": match.confidence,
                      "citation": mq.citation, "options": options}

    # --- classify
    candidates = classify.rank(class_text, match.question.id if match else None, conn)
    codes = classify.archive_codes(conn, match.question.id) if match else []
    chosen: MethodTemplate | None = override or (candidates[0].template if candidates else None)
    preferred_complete = False
    if not override and len(candidates) > 1:
        # Close call: prefer the close candidate whose givens can all be read from the text.
        close = [c for c in candidates if c.score >= CLOSE_CANDIDATE * candidates[0].score]
        if len(close) > 1 and not _extracts_completely(close[0].template, work_text):
            better = next((c for c in close[1:] if _extracts_completely(c.template, work_text)), None)
            if better is not None:
                chosen, preferred_complete = better.template, True
    cand = next((c for c in candidates if chosen and c.id == chosen.id), None)

    # --- A
    a_items: list[dict] = []
    if chosen is None:
        a_items.append(item("The problem type was not recognised: no method template's cues occur in the text.",
                            Origin.METHOD_TEMPLATE))
        warnings.append("No method template fits this text, so no method or derivation is shown. "
                        "Pick a problem type manually, or check the wording (paste the full question incl. "
                        "the problem text).")
    else:
        how = "chosen manually" if override else "recognised"
        a_items.append(item(f"Problem type ({how}): {chosen.name_en} (Pitman {chosen.topic_code})",
                            Origin.METHOD_TEMPLATE, refs=chosen.refs))
        for line in chosen.recognise:
            a_items.append(item(line, Origin.METHOD_TEMPLATE))
        for cue in (cand.cues if cand else ()):
            if not cue.startswith("archive classification:"):
                a_items.append(item(f"Cue in the text: {cue}", Origin.METHOD_TEMPLATE))
        if override and not cand:
            warnings.append(f"None of the cues for '{chosen.name_en}' occur in the text; check that the type fits.")
        if preferred_complete:
            a_items.append(item(f"Chosen over '{candidates[0].template.name_en}' (similar score) because every "
                                "given it needs could be read from the text.", Origin.METHOD_TEMPLATE))
        elif not override and len(candidates) > 1 and candidates[1].score >= CLOSE_CANDIDATE * candidates[0].score:
            warnings.append(f"The type is not clear-cut: '{candidates[1].template.name_en}' scores almost as high "
                            f"({candidates[1].score:g} vs {candidates[0].score:g}). Compare the methods.")
    for c in codes:
        a_items.append(item(f"Archive classification: {c.code} {c.name_en}", Origin.COURSE_SOURCE))

    # --- B, C, D, E.steps
    b: dict = _extraction_json(Extraction())
    c_items: list[dict] = []
    formulas: list[dict] = []
    steps: list[dict] = []
    result_value: sp.Expr | None = None
    if chosen is not None:
        try:
            ex = chosen.extract(work_text)
        except Exception as e:  # noqa: BLE001 - template bugs must never become a 500
            ex = Extraction(notes=["The numbers could not be read automatically; read them from the text."])
            warnings.append(f"Template '{chosen.id}' failed while reading the givens ({type(e).__name__}: {e}).")
        b = _extraction_json(ex)
        c_items = [item(line, Origin.METHOD_TEMPLATE) for line in chosen.method]
        formulas = [{"name": f.name, "latex": f.latex, "refs": [_ref(r) for r in f.refs],
                     "condition": f.condition,
                     "origin": (Origin.COURSE_SOURCE if f.refs else Origin.METHOD_TEMPLATE).value}
                    for f in chosen.formulas]
        if ex.complete and chosen.solve is not None:
            try:
                raw_steps = chosen.solve({g.symbol: g for g in ex.givens})
                steps = [_step_json(s) for s in raw_steps]
                if raw_steps and raw_steps[-1].value is not None:
                    result_value = sp.sympify(raw_steps[-1].value)
            except Exception as e:  # noqa: BLE001
                steps, result_value = [], None
                warnings.append(f"Template '{chosen.id}' failed while computing ({type(e).__name__}: {e}); "
                                "follow the method in C by hand.")
        elif not ex.complete:
            warnings.append("Not every given could be read unambiguously from the text, so no result is "
                            "computed. See the notes in B.")

    # --- E.official
    official = [{**p, "origin": Origin.OFFICIAL_SOLUTION.value} for p in solution_pages(conn, answers)]

    # --- F
    official_json = None
    official_option: int | None = None
    if answers:
        opts = sorted({a["option"] for a in answers})
        official_option = answers[0]["option"]
        if len(opts) > 1:
            warnings.append(f"Official sources disagree on this question (options {', '.join(map(str, opts))}); "
                            "check the original documents.")
        official_json = {"option": official_option, "sources": answers}
    result_json = None
    if result_value is not None:
        matched = matching_option(result_value, options) if options else None
        result_json = {"value": _value(result_value), "origin": Origin.VERIFIED_DERIVATION.value,
                       "matched_option": matched}
        if official_option is None:
            agreement = "no_official"
        else:
            official_text = next((o["text"] for o in options if o["option_no"] == official_option), None)
            official_val = parse_value(official_text) if official_text else None
            if official_val is not None:
                agrees = same_value(result_value, official_val)
            else:
                agrees = matched == official_option
            agreement = "agrees" if agrees else "disagrees"
            if not agrees:
                warnings.insert(0, f"The computed result {result_value} does not match the official answer "
                                   f"(option {official_option}). The official answer stands: check the "
                                   "assumptions of the derivation, i.e. which number was read as which given in B, "
                                   "and whether the problem type is right.")
        if options and matched is None and agreement != "disagrees":
            warnings.append(f"The computed result {result_value} equals none of the answer options.")
    else:
        agreement = "not_computed"
    traps = [item(t, Origin.METHOD_TEMPLATE) for t in chosen.traps] if chosen else []

    # --- G
    similar = similar_questions(conn, class_text, chosen, match.question.twin_key if match else None,
                                match.question.language if match else None)

    return to_jsonable({
        "input": {"text": text, "normalised": normalise(text)},
        "match": match_json,
        "source_page": match.question.citation if match else None,
        "candidates": [c.to_json() for c in candidates],
        "template": _template_json(chosen) if chosen else None,
        "sections": {
            "A": {"items": a_items},
            "B": b,
            "C": {"items": c_items},
            "D": {"formulas": formulas},
            "E": {"official": official, "steps": steps},
            "F": {"result": result_json, "official_answer": official_json, "agreement": agreement,
                  "traps": traps},
            "G": {"similar": similar},
        },
        "warnings": warnings,
    })
