"""Normal approximation to the binomial with continuity correction (Pitman 2.2).

X ~ binomial(n, p) is approximated by a normal with mean np and SD sqrt(np(1-p));
P(a <= X <= b) ~ Phi((b + 1/2 - np)/sd) - Phi((a - 1/2 - np)/sd).
Phi is kept exact as (1 + erf(z / sqrt 2)) / 2.
"""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from ._helpers import has_cue, probabilities
from .repeated_binomial import (MEANING_REL, REL_LATEX, integers, polarity, question_span, sentence_span)
from .repeated_binomial import extract as binomial_extract

PITMAN_2_2 = Ref("Pitman section 2.2, Normal approximation to the binomial distribution")

APPROX_CUES = [r"tilnaerm", r"approksim", r"approxim", r"\bnormalfordeling", r"\bnormal approx",
               r"\bkontinuitetskorrektion", r"\bcontinuity correction", r"\bcentrale graensevaerdi",
               r"\bcentral limit", r"\bomtrent\b", r"\bca\.", r"\bcirka\b", r"\bapproximately\b"]
INCLUSIVE = [r"\binkl", r"\binclusive\b", r"\bincluded\b", r"\bmedregnet\b", r"\bbegge medtaget\b"]
_BETWEEN = re.compile(r"\b(?:mellem|between)\s+(\d+)\s+(?:og|and)\s+(\d+)\b", re.IGNORECASE)


def phi(z: sp.Expr) -> sp.Expr:
    return (1 + sp.erf(z / sp.sqrt(2))) / 2


def extract(text: str) -> Extraction:
    ex = Extraction(asked=r"P(X \in \text{asked set})",
                    asked_meaning="approximate probability for the number of successes X ~ binomial(n, p)")
    qa, qb = question_span(text)
    m = _BETWEEN.search(text, qa, qb)
    if m:
        ints = integers(text)
        aq = next((q for q in ints if q.start == m.start(1)), None)
        bq = next((q for q in ints if q.start == m.start(2)), None)
        probs = probabilities(text)
        rest = [q for q in ints if q is not aq and q is not bq]
        if not has_cue(text[qa:qb], INCLUSIVE):
            ex.notes.append("The question says 'mellem a og b' but not whether a and b are included "
                            "(inklusive?). Decide the integer range before applying the continuity correction.")
        if aq is None or bq is None or aq.value > bq.value:
            ex.notes.append("Could not read the range 'mellem a og b' as two integers a ≤ b.")
        if len(probs) != 1:
            ex.notes.append(f"Found {len(probs)} probabilities; read the success probability p from the text.")
        if len(rest) != 1:
            ex.notes.append(f"Found {len(rest)} candidates for the number of trials n "
                            f"({', '.join(q.text for q in rest) or 'none'}); read n from the text.")
        if ex.notes:
            return ex
        p, nq = probs[0], rest[0]
        if polarity(text[slice(*sentence_span(text, p.start))]) != polarity(text[qa:qb]):
            ex.notes.append("The given probability and the question seem to be about opposite events; decide "
                            "which event is the 'success' and use p or 1 - p.")
            return ex
        if bq.value > nq.value:
            ex.notes.append(f"Read b = {bq.text} larger than n = {nq.text}; check the text.")
            return ex
        ex.givens = [Given("n", nq.value, "number of independent trials", nq.text),
                     Given("p", p.value, "success probability in each trial", p.text),
                     Given("a", aq.value, "lower end of the range (included)", aq.text),
                     Given("b", bq.value, "upper end of the range (included)", bq.text)]
        ex.asked = rf"P({aq.text} \le X \le {bq.text})"
        ex.asked_meaning = "approximate probability that the number of successes is between a and b, both included"
    else:
        b = binomial_extract(text)
        if not b.complete:
            ex.notes += b.notes
            return ex
        ex.givens, ex.asked = b.givens, b.asked
        ex.asked_meaning = "approximate " + (b.asked_meaning or "")
        ex.notes += b.notes
    if not has_cue(text, APPROX_CUES):
        ex.notes.append("The text does not ask for an approximation; the exact binomial answer may be expected.")
    gv = {x.symbol: x.value for x in ex.givens}
    if gv["n"] * gv["p"] * (1 - gv["p"]) < 10:
        ex.notes.append("np(1-p) is below 10, so the normal approximation may be poor; the exact binomial "
                        "value is preferable.")
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    n, p = int(g["n"].value), sp.nsimplify(g["p"].value)
    mu = sp.nsimplify(n * p)
    var = sp.nsimplify(n * p * (1 - p))
    sd = sp.sqrt(var)
    half = sp.Rational(1, 2)
    if "a" in g:
        lo, hi = int(g["a"].value), int(g["b"].value)
        sym = rf"P({lo} \le X \le {hi})"
    else:
        rel, k = MEANING_REL[g["k"].meaning], int(g["k"].value)
        lo, hi = {"eq": (k, k), "ge": (k, None), "gt": (k + 1, None), "le": (None, k), "lt": (None, k - 1)}[rel]
        sym = rf"P(X {REL_LATEX[rel]} {k})"
    steps = [
        Step("Name the variable: X = number of successes, X ~ binomial(n, p). For large n it is approximately "
             "normal with the same mean and SD.", rf"X \sim \text{{binomial}}({n}, {sp.latex(p)})",
             origin=Origin.METHOD_TEMPLATE),
        Step("Mean and standard deviation.", r"\mu = np,\quad \sigma = \sqrt{np(1-p)}",
             rf"\mu = {n} \cdot {sp.latex(p)} = {sp.latex(mu)},\quad \sigma = \sqrt{{{sp.latex(var)}}} = {sp.latex(sd)}",
             sd),
    ]
    parts, zs = [], []
    if hi is not None and hi < n:
        zb = sp.nsimplify((hi + half - mu) / sd)
        zs.append(rf"z_+ = \frac{{{hi} + \tfrac12 - {sp.latex(mu)}}}{{{sp.latex(sd)}}} = {sp.latex(zb)} \approx {float(zb):.4f}")
        upper = phi(zb)
    else:
        upper, zb = sp.Integer(1), None
    if lo is not None and lo > 0:
        za = sp.nsimplify((lo - half - mu) / sd)
        zs.append(rf"z_- = \frac{{{lo} - \tfrac12 - {sp.latex(mu)}}}{{{sp.latex(sd)}}} = {sp.latex(za)} \approx {float(za):.4f}")
        lower = phi(za)
    else:
        lower, za = sp.Integer(0), None
    steps.append(Step("Continuity correction: widen the integer range by 1/2 at each end, then standardise.",
                      r"P(a \le X \le b) \approx \Phi\left(\frac{b + \frac12 - \mu}{\sigma}\right) - "
                      r"\Phi\left(\frac{a - \frac12 - \mu}{\sigma}\right)", r",\quad ".join(zs) or None))
    if zb is not None:
        parts.append(rf"\Phi({sp.latex(zb)})")
    else:
        parts.append("1")
    if za is not None:
        parts.append(rf"\Phi({sp.latex(za)})")
    res = sp.simplify(upper - lower)
    shown = " - ".join(parts)
    steps.append(Step("Look up Φ (here written exactly with erf: Φ(z) = (1 + erf(z/√2))/2).", sym,
                      rf"{sym} \approx {shown} = {sp.latex(res)} \approx {float(res):.4f}", res))
    return steps


TEMPLATE = MethodTemplate(
    id="repeated.normal_approx_binomial",
    topic_code="2.2",
    name_en="Normal approximation to the binomial (continuity correction)",
    name_da="Normalapproksimation til binomialfordelingen (kontinuitetskorrektion)",
    triggers=(
        Trigger(r"\bnormal\s*(fordelings)?(approksimation|approximation|tilnaermelse)|\bnormal approx", 3.0,
                "'normalapproksimation' / 'normal approximation'"),
        Trigger(r"\bkontinuitetskorrektion|\bcontinuity correction", 3.0, "continuity correction"),
        Trigger(r"\b(tilnaermet|tilnaermelsesvis|approksimativ\w*|approximately|omtrent|cirka)\b", 1.5,
                "asks for an approximate value"),
        Trigger(r"\b(centrale graensevaerdisaetning|central limit)", 1.5, "central limit theorem"),
        Trigger(r"\b\d{3,}\s+(gange|kast|forsog|times|trials|tosses|personer|people)\b", 1.0,
                "a large number of trials"),
        Trigger(r"\bmellem\s+\d+\s+og\s+\d+\b|\bbetween\s+\d+\s+and\s+\d+\b", 0.5, "a range of counts"),
    ),
    recognise=(
        "A binomial count with many trials (large n) and the question asks for an approximate probability.",
        "The rule of thumb: the approximation is good when np(1−p) is reasonably large (say at least 10).",
    ),
    method=(
        "Name the variable: X = number of successes ~ binomial(n, p); read n and p.",
        "Compute μ = np and σ = √(np(1−p)).",
        "Write the asked event as an integer range a ≤ X ≤ b (e.g. X ≥ k is k ≤ X ≤ n).",
        "Apply the continuity correction: use a − 1/2 and b + 1/2, then standardise z = (x − μ)/σ.",
        "Read Φ(z) from the normal table and subtract.",
    ),
    formulas=(
        Formula("Normal approximation with continuity correction",
                r"P(a \le X \le b) \approx \Phi\left(\frac{b + \frac12 - np}{\sqrt{np(1-p)}}\right) - "
                r"\Phi\left(\frac{a - \frac12 - np}{\sqrt{np(1-p)}}\right)", (PITMAN_2_2,), "n large, np(1−p) not small"),
        Formula("Standard normal cdf", r"\Phi(z) = \frac{1}{2}\left(1 + \operatorname{erf}\frac{z}{\sqrt2}\right)",
                (PITMAN_2_2,)),
    ),
    traps=(
        "Forgetting the continuity correction (± 1/2).",
        "Correcting in the wrong direction: for X ≥ k use k − 1/2; for X > k use k + 1/2.",
        "Using the variance np(1−p) instead of the SD √(np(1−p)) in the denominator.",
        "Reading Φ(z) when 1 − Φ(z) is needed for an upper tail.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_2_2,),
)
