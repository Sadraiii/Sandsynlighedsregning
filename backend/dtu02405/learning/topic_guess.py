"""Fallback topic guess for exam questions: keyword rules over the question text.

Used by `questions.topic_codes` only when the `classification` table has no
rows for a question. Rules match Danish and English terms and map them to
Pitman section codes from `seed/taxonomy.json`. Results carry method "guess"
and a confidence below 1, so the UI can show that they are not reviewed.
"""
from __future__ import annotations

import re
import sqlite3

from ..textnorm import for_search
from .questions import QuestionTopic

# (pattern, section code, weight). Patterns run on lower-cased, normalised text.
# Stems are kept short so Danish inflections match (fordelt / fordeling / fordelte).
RULES: list[tuple[str, str, float]] = [
    # Chapter 1
    (r"lige ?sandsynlig|equally likely|udfaldsrum|sample space|terning|\bdice?\b|kortspil|deck of cards", "1.1", 1.0),
    (r"inklusion|eksklusion|inclusion|exclusion|foreningsm|union of", "1.3", 1.5),
    (r"betinget sandsynlighed|conditional probability|givet at|given that", "1.4", 2.0),
    (r"uafh[æa]ngig|independen", "1.4", 1.0),
    (r"\bbayes|total sandsynlighed|law of total probability|loven om total", "1.5", 3.0),
    (r"\bfalsk positiv|false positive|test(en)? er positiv|tests? positive|sygdom|disease", "1.5", 1.5),
    (r"f[øo]lge af h[æa]ndelser|sequence of events|uendelig[e]? mange|infinitely many", "1.6", 1.0),
    # Chapter 2
    (r"binomial", "2.1", 3.0),
    (r"\bn ?uafh[æa]ngige? forsøg|independent trials|bernoulli|plat|krone|coin", "2.1", 1.0),
    (r"normalapproksimation|normal approximation|approksim\w* med (en )?normal|central ?gr[æa]nsev[æa]rdi|central limit", "2.2", 4.0),
    (r"poissonapproksimation|poisson approximation|approksim\w* med (en )?poisson", "2.4", 4.0),
    (r"hypergeometrisk|hypergeometric|uden tilbagel[æa]gning|without replacement|stikpr[øo]ve|random sample", "2.5", 3.0),
    # Chapter 3
    (r"marginal|simultan\w* fordeling|joint distribution|stokastisk variabel|random variable", "3.1", 1.0),
    (r"middelv[æa]rdi|forventet|forventning|expectation|expected value|\bmean\b|indikator|indicator|markov", "3.2", 1.5),
    (r"\bvarians|variance|standardafvigelse|standard deviation|spredning|chebyshev|tjebyshev|store tals lov|law of large", "3.3", 2.0),
    (r"geometrisk|geometric|negativ binomial|negative binomial|f[øo]rste succes|first success", "3.4", 3.0),
    (r"poisson", "3.5", 2.5),
    (r"symmetri|symmetry|ombytt?elig|exchangeab", "3.6", 1.5),
    # Chapter 4
    (r"t[æa]thed|density|ligefordel|uniform", "4.1", 1.5),
    (r"normalfordel|normally distributed|normal distribution|standard ?normal|\bphi\b|φ", "4.1", 2.0),
    (r"eksponentialfordel|eksponentielt fordelt|exponential|gammafordel|gamma distribution|poissonproces|poisson process", "4.2", 3.0),
    (r"hukommelsesl[øo]s|memoryless|ventetid|waiting time|levetid|lifetime", "4.2", 1.0),
    (r"hazard|intensitet|failure rate|fejlrate|d[øo]dsrate|overlevelse|survival", "4.3", 2.5),
    (r"transformation|variabelskift|change of variables?|t[æa]theden af (y|z)\b|density of (y|z)\b", "4.4", 2.0),
    (r"fordelingsfunktion|distribution function|\bcdf\b|maksimum|minimum|\bmax\b|\bmin\b|largest|smallest|st[øo]rste|mindste", "4.5", 1.5),
    (r"ordens?statistik|order statistic|betafordel|beta distribution|\bbeta\b", "4.6", 2.5),
    # Chapter 5
    (r"ligefordelt i (en |et )?(cirkel|kvadrat|trekant|enhedscirkel)|uniform(ly)? (distributed )?(on|in) (the |a )?(unit )?(disk|circle|square|triangle)", "5.1", 3.0),
    (r"simultan\w* t[æa]thed|joint density|f\(x, ?y\)", "5.2", 2.5),
    (r"rayleigh|chi[- ]?(i )?anden|chi[- ]?square|χ", "5.3", 3.0),
    (r"foldning|convolution|summen af|sum of|x ?\+ ?y|kvotient|ratio|x ?/ ?y", "5.4", 1.0),
    # Chapter 6
    (r"betinget fordeling|conditional distribution", "6.1", 2.5),
    (r"betinget middelv[æa]rdi|conditional expectation|e\(x ?\| ?y|e\[x ?\| ?y", "6.2", 3.0),
    (r"betinget t[æa]thed|conditional density", "6.3", 3.0),
    (r"kovarians|covarians|covariance|korrelation|correlation|\bcov\b|\bcorr\b|\bρ\b", "6.4", 3.0),
    (r"bivariat normal|bivariate normal|todimensional normal|2-dimensional normal", "6.5", 3.0),
]

_COMPILED = [(re.compile(p), code, w) for p, code, w in RULES]


def score_text(text: str) -> dict[str, float]:
    """Summed rule weights per section code for one text."""
    t = for_search(text).lower()
    scores: dict[str, float] = {}
    for rx, code, w in _COMPILED:
        if rx.search(t):
            scores[code] = scores.get(code, 0.0) + w
    # Combinations that change the meaning of single terms.
    if "2.4" in scores:  # Poisson approximation to the binomial, not the Poisson distribution itself
        scores.pop("2.1", None)
    if "2.2" in scores:  # normal approximation, not a normal density question
        scores.pop("4.1", None)
    return scores


def rank(scores: dict[str, float], known: set[str] | None = None, top: int = 3) -> list[tuple[str, float]]:
    """Best 1-3 codes with a confidence 0..1 (capped at 0.8: a guess is never certain)."""
    items = [(c, s) for c, s in scores.items() if known is None or c in known]
    if not items:
        return []
    items.sort(key=lambda cs: (-cs[1], cs[0]))
    best = items[0][1]
    kept = [(c, s) for c, s in items if s >= 0.5 * best][:top]
    return [(c, round(min(0.8, s / (s + 2.0)), 2)) for c, s in kept]


def guess_topics(conn: sqlite3.Connection, question_id: int) -> list[QuestionTopic]:
    q = conn.execute("SELECT problem_text, stem_text FROM question WHERE id = ?", (question_id,)).fetchone()
    if q is None:
        return []
    options = " ".join(r[0] for r in conn.execute(
        "SELECT text FROM answer_option WHERE question_id = ? ORDER BY option_no", (question_id,)))
    names = {r["code"]: r["name_en"] for r in conn.execute("SELECT code, name_en FROM topic")}
    # The stem says what is asked; count it double against shared problem context.
    scores = score_text(f"{q['problem_text']} {options}")
    for code, s in score_text(q["stem_text"]).items():
        scores[code] = scores.get(code, 0.0) + 2 * s
    return [QuestionTopic(code, names[code], "guess", conf) for code, conf in rank(scores, set(names))]
