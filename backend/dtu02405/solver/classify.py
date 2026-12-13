"""Rank method templates for a piece of question text.

Scoring is deterministic: every ``Trigger`` whose regex matches
``normalise(text)`` adds its weight once, and the fired trigger labels are
returned as cues for section A. Ties break on template id. If the
``classification`` table holds rows for the archive question (filled by the
"classify exam questions" work stream), matching templates get a boost and a
cue "archive classification: <code>". An empty table changes nothing.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from functools import lru_cache

from .model import MethodTemplate
from .quantities import normalise

# Boost for an archive classification row, by how specifically it names the template.
BOOST_TEMPLATE_ID = 3.0     # topic code equals the template id (or a problem type ending in it)
BOOST_TOPIC_CODE = 1.0      # topic code equals the template's Pitman section code


@dataclass(frozen=True)
class Candidate:
    template: MethodTemplate
    score: float
    cues: tuple[str, ...]

    @property
    def id(self) -> str:
        return self.template.id

    def to_json(self) -> dict:
        t = self.template
        return {"id": t.id, "name_en": t.name_en, "name_da": t.name_da, "topic_code": t.topic_code,
                "score": round(self.score, 3), "cues": list(self.cues)}


@dataclass(frozen=True)
class ArchiveCode:
    code: str
    name_en: str
    confidence: float | None


def all_templates() -> tuple[MethodTemplate, ...]:
    from .templates import ALL  # looked up per call: the registry is filled by other modules
    return ALL


@lru_cache(maxsize=4096)
def _compiled(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern)


def archive_codes(conn: sqlite3.Connection | None, question_id: int | None) -> list[ArchiveCode]:
    """Topic codes the classification table assigns to an archive question (empty when none)."""
    if conn is None or question_id is None:
        return []
    try:
        rows = conn.execute(
            """SELECT t.code, t.name_en, c.confidence FROM classification c JOIN topic t ON t.id = c.topic_id
               WHERE c.target_type = 'question' AND c.target_id = ?
               ORDER BY CASE c.role WHEN 'primary' THEN 0 ELSE 1 END, t.code""",
            (question_id,),
        ).fetchall()
    except sqlite3.Error:
        return []
    return [ArchiveCode(r["code"], r["name_en"], r["confidence"]) for r in rows]


def all_archive_codes(conn: sqlite3.Connection) -> dict[int, list[ArchiveCode]]:
    """Classification codes for every archive question, in one query."""
    out: dict[int, list[ArchiveCode]] = {}
    try:
        rows = conn.execute(
            """SELECT c.target_id, t.code, t.name_en, c.confidence FROM classification c
               JOIN topic t ON t.id = c.topic_id WHERE c.target_type = 'question'
               ORDER BY c.target_id, CASE c.role WHEN 'primary' THEN 0 ELSE 1 END, t.code"""
        ).fetchall()
    except sqlite3.Error:
        return out
    for r in rows:
        out.setdefault(r["target_id"], []).append(ArchiveCode(r["code"], r["name_en"], r["confidence"]))
    return out


# Taxonomy problem-type codes (seed/taxonomy.json) that each method template covers.
PROBLEM_TYPES: dict[str, tuple[str, ...]] = {
    "conditional.multiplication_rule": ("1.4.tree_diagram",),
    "events.complement_union": ("1.3.union_from_parts", "1.3.complement_at_least_one"),
    "conditional.total_probability": ("1.4.total_probability", "1.4.tree_diagram"),
    "conditional.bayes": ("1.5.posterior", "1.5.screening_test"),
    "events.independent_product": ("1.6.n_independent_events", "1.6.birthday_product", "1.4.independence_check"),
    "counting.equally_likely": ("1.1.count_ratio", "1.A.permutations", "1.A.combinations"),
    "repeated.binomial": ("2.1.binomial_pk", "2.1.binomial_mode", "2.1.binomial_parameters"),
    "repeated.normal_approx_binomial": ("2.2.continuity_correction", "2.2.square_root_law"),
    "repeated.hypergeometric": ("2.5.hypergeometric",),
    "dist.poisson": ("2.4.rare_events", "3.5.poisson_count", "3.5.poisson_sum"),
    "dist.geometric": ("3.4.first_success",),
    "moments.discrete_table": ("3.2.expectation_of_function",),
    "moments.linearity": ("3.3.variance_linear_combination",),
    "dist.clt_sum": ("3.3.clt_sum",),
    "dist.uniform": ("4.1.density_interval", "4.1.density_moments"),
    "dist.normal_standardise": ("4.1.normal_standardise",),
    "dist.exponential": ("4.2.memoryless",),
    "dist.gamma_poisson_process": ("4.2.poisson_process_arrivals", "4.2.gamma_waiting_time", "3.4.rth_success"),
    "transform.change_of_variable": ("4.4.density_of_function",),
    "dist.cdf_method": ("4.5.quantile", "4.5.cdf_to_density"),
    "transform.min_max": ("4.5.cdf_max_min", "4.6.kth_order_statistic"),
    "joint.density_region": ("5.1.area_ratio", "5.2.integrate_region", "5.2.marginal_density",
                             "3.1.marginal_from_joint"),
    "joint.bivariate_normal": ("5.3.linear_combination_normals", "6.5.conditional_normal",
                               "6.5.linear_combination_bivariate", "6.5.independence_rho"),
    "joint.conditional_expectation": ("6.2.tower_rule", "6.2.random_sum", "6.1.marginal_by_conditioning"),
    "joint.covariance": ("6.4.variance_with_covariance", "6.4.correlation"),
}


def _boost(t: MethodTemplate, code: str) -> float:
    if code == t.id or code in PROBLEM_TYPES.get(t.id, ()):
        return BOOST_TEMPLATE_ID
    if code == t.topic_code or code.rsplit(".", 1)[0] == t.topic_code and code.count(".") == 2:
        return BOOST_TOPIC_CODE
    return 0.0


def score_templates(text: str, codes: list[ArchiveCode] | None = None,
                    templates: tuple[MethodTemplate, ...] | None = None) -> list[Candidate]:
    """Rank ``templates`` for ``text`` given already-loaded archive codes."""
    norm = normalise(text)
    out: list[Candidate] = []
    for t in templates if templates is not None else all_templates():
        score, cues = 0.0, []
        for trig in t.triggers:
            try:
                hit = _compiled(trig.pattern).search(norm) is not None
            except re.error:
                hit = False
            if hit:
                score += trig.weight
                cues.append(trig.label)
        for c in codes or ():
            b = _boost(t, c.code)
            if b:
                score += b
                cues.append(f"archive classification: {c.code}")
        if score > 0:
            out.append(Candidate(t, score, tuple(cues)))
    out.sort(key=lambda c: (-c.score, c.template.id))
    return out


def rank(text: str, question_id: int | None = None, conn: sqlite3.Connection | None = None,
         templates: tuple[MethodTemplate, ...] | None = None) -> list[Candidate]:
    """Templates that fit ``text``, best first; zero scores are dropped."""
    return score_templates(text, archive_codes(conn, question_id), templates)
