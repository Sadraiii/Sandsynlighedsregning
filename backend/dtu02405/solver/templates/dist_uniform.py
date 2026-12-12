"""X ~ uniform(a, b) on an interval: probabilities are lengths, E = (a+b)/2, Var = (b-a)^2/12 (Pitman 4.1)."""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from .dist_poisson import (SNUM, Doc, Hit, MEANING_MOMENT, MOMENT_MEANING, asked_given, check_leftover,
                           event_givens, event_latex, event_of, resolve_asked, to_value, two_args)

PITMAN_4_1 = Ref("Pitman section 4.1, Probability densities (uniform distribution)")

_U = r"(?:uniform\w*|ligeligt fordelt|jaevnt fordelt|ligefordelt|kontinuert ligefordelt|rektangulaert fordelt)"
BRACKET = rf"{_U}(?:\s(?:fordelt|distributed|distribution))?\s?(?:pa|on|over|i|in)?\s?(?:intervallet|the interval|interval)?\s?[\[(]([^\[\]()]*)[\])]"
NOTATION = r"\b(?:u|unif|uniform)\s?\(([^()]*)\)"
WORDS = rf"{_U}(?:\s(?:fordelt|distributed))?\s(?:mellem|between|fra|from)\s({SNUM})\s(?:og|and|til|to)\s({SNUM})"
DISCRETE = [r"\b(terning|die|dice|heltal|integer|diskret|discrete)\b"]


def extract(text: str) -> Extraction:
    doc = Doc(text)
    ex = Extraction(asked=r"P(X \in \text{asked set})", asked_meaning="probability for a uniform variable X")
    hits: list[Hit] = []
    for pat in (BRACKET, NOTATION):
        for m in re.finditer(pat, doc.n):
            if any(not (m.end() <= h.span[0] or m.start() >= h.span[1]) for h in hits):
                continue
            ab = two_args(m.group(1))
            q = doc.quote(*m.span()).strip()
            if ab is None:
                if re.search(r"\d", m.group(1)):
                    ex.notes.append(f"Could not read the two endpoints of '{q}' unambiguously (decimal comma?).")
                continue
            hits.append(Hit(ab, q, m.span()))
    for m in re.finditer(WORDS, doc.n):
        if not any(not (m.end() <= h.span[0] or m.start() >= h.span[1]) for h in hits):
            hits.append(Hit((to_value(m.group(1)), to_value(m.group(2))), doc.quote(*m.span()).strip(), m.span()))
    if len({h.values for h in hits}) != 1:
        ex.notes.append(f"Found {len(hits)} uniform intervals ({', '.join(h.quote for h in hits) or 'none'}); "
                        "read the endpoints a < b from the text.")
        return ex
    h = hits[0]
    a, b = h.values
    if not a < b:
        ex.notes.append(f"'{h.quote}': need a < b.")
        return ex
    if doc.any(DISCRETE):
        ex.notes.append("The text mentions dice / integers: if X is uniform on whole numbers, it is discrete "
                        "(each value has probability 1/n); this template is for an interval.")
        return ex
    qs = doc.question_span()
    used = [x.span for x in hits]
    ev, mom = resolve_asked(doc, ex, qs, used, discrete=False)
    if ev is None and mom is None:
        return ex
    used += list(ev.spans) if ev else [mom[1].span]
    if not check_leftover(doc, ex, qs, used):
        return ex
    ex.givens = [Given("a", a, "left endpoint of the interval", h.quote),
                 Given("b", b, "right endpoint of the interval", h.quote)]
    if mom:
        ex.givens.append(asked_given(*mom))
        ex.asked = {"E": "E(X)", "Var": r"\mathrm{Var}(X)", "SD": r"\mathrm{SD}(X)"}[mom[0]]
        ex.asked_meaning = MOMENT_MEANING[mom[0]].split(": ")[1] + " of the uniform variable X"
    else:
        ex.givens += [Given("c" if x.symbol == "a" else ("d" if x.symbol == "b" else "k"), x.value, x.meaning, x.quote)
                      for x in event_givens(ev)]
        ex.asked = f"P({event_latex('X', ev.lo, ev.lo_inc, ev.hi, ev.hi_inc)})"
        ex.asked_meaning = f"probability of the asked event '{ev.quote}' for the uniform variable X"
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    L = sp.latex
    a, b = g["a"].value, g["b"].value
    steps = [Step("Name the variable: X ~ uniform(a, b), density 1/(b - a) on (a, b).",
                  rf"X \sim U({L(a)}, {L(b)}),\ f(x) = \frac{{1}}{{{L(b - a)}}}", origin=Origin.METHOD_TEMPLATE)]
    if "asked" in g:
        key = MEANING_MOMENT[g["asked"].meaning]
        var = (b - a) ** 2 / 12
        res = {"E": (a + b) / 2, "Var": var, "SD": sp.sqrt(var)}[key]
        sym = {"E": "E(X)", "Var": r"\mathrm{Var}(X)", "SD": r"\mathrm{SD}(X)"}[key]
        form = {"E": r"E(X) = \frac{a+b}{2}", "Var": r"\mathrm{Var}(X) = \frac{(b-a)^2}{12}",
                "SD": r"\mathrm{SD}(X) = \frac{b-a}{\sqrt{12}}"}[key]
        steps.append(Step("Moments of the uniform distribution.", form, rf"{sym} = {L(res)}", res))
        return steps
    ren = {k2: g[k1] for k1, k2 in (("c", "a"), ("d", "b"), ("k", "k")) if k1 in g}
    lo, lo_inc, hi, hi_inc = event_of(ren)
    sym = f"P({event_latex('X', lo, lo_inc, hi, hi_inc)})"
    x1 = a if lo is None else sp.Max(a, sp.Min(lo, b))
    x2 = b if hi is None else sp.Min(b, sp.Max(hi, a))
    length = sp.Max(x2 - x1, 0)
    res = sp.nsimplify(length / (b - a))
    steps.append(Step("Probability = length of the part of (a, b) inside the event, divided by b - a.",
                      rf"{sym} = \frac{{\text{{length}}}}{{b - a}}",
                      rf"{sym} = \frac{{{L(x2)} - {L(x1)}}}{{{L(b)} - {L(a)}}}"))
    steps.append(Step("Compute.", sym, rf"{sym} = {L(res)}", res))
    return steps


TEMPLATE = MethodTemplate(
    id="dist.uniform",
    topic_code="4.1",
    name_en="Uniform distribution on an interval",
    name_da="Den kontinuerte ligefordeling (uniform fordeling)",
    triggers=(
        Trigger(r"\b(uniform|ligeligt fordelt|jaevnt fordelt|ligefordelt|rektangulaert)", 3.0,
                "'ligefordelt' / 'uniform'"),
        Trigger(r"\bu\s?\(\s?-?\d", 1.5, "notation U(a, b)"),
        Trigger(r"\b(tilfaeldigt|at random|vilkarligt)\b.{0,40}\b(interval|mellem|between)\b", 1.0,
                "a point chosen at random in an interval"),
    ),
    recognise=(
        "X is a point chosen at random in an interval (a, b): every sub-interval of the same length is equally likely.",
    ),
    method=(
        "Read a and b; the density is 1/(b - a) on (a, b).",
        "P(X in (c, d)) = length of (c, d) ∩ (a, b) divided by (b - a).",
        "E(X) = (a + b)/2, Var(X) = (b - a)^2/12.",
    ),
    formulas=(
        Formula("Uniform probabilities", r"P(c < X < d) = \frac{d - c}{b - a}", (PITMAN_4_1,), "a <= c <= d <= b"),
        Formula("Mean and variance", r"E(X) = \frac{a+b}{2},\ \mathrm{Var}(X) = \frac{(b-a)^2}{12}", (PITMAN_4_1,)),
    ),
    traps=(
        "Forgetting to cut the event to the interval (a, b).",
        "Var = (b - a)^2/12, not (b - a)/12; the sd is (b - a)/sqrt(12).",
        "A die is discrete uniform, not this distribution.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_4_1,),
)
