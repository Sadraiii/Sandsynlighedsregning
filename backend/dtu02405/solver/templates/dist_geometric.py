"""Waiting for the first success: the geometric distribution (Pitman 3.4).

Pitman's geometric(p) lives on {1, 2, ...}: P(T = k) = (1-p)^(k-1) p, E(T) = 1/p (number of trials).
The course also uses the {0, 1, ...} version (number of failures before the first success):
P(F = k) = (1-p)^k p, E(F) = (1-p)/p. The version is read from the wording; if unclear, incomplete.
"""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from ._helpers import probabilities, sentence_of
from .dist_poisson import (NUM, Doc, Event, MEANING_MOMENT, MOMENT_MEANING, asked_given, check_leftover, event_givens,
                           event_latex, event_of, int_range, resolve_asked)

PITMAN_3_4 = Ref("Pitman section 3.4, The geometric and negative binomial distributions")

GEOM_PARAMS = [
    rf"\bgeometri\w*\s?\(\s?(?:p\s?=\s?)?({NUM})\s?\)",
    rf"\bgeometri\w*(?:\s(?:fordelt|distributed|distribution))?\s(?:med|with)\s(?:en\s|a\s)?"
    rf"(?:parameter(?:en)?|sandsynlighed(?:en)?|succes\w*|success probability|p)(?:\s?p)?\s?(?:=|er|is|pa)?\s?({NUM})",
    rf"(?<![a-z(])p\s?=\s?({NUM})",
]
SUPPORT_1 = [r"\{\s?1\s?,\s?2", r"\bantal(?:let)?(?: af)? (?:forsog|kast|gange|slag)\b.{0,50}?"
             r"\b(?:til og med|indtil|for at|til|for (?:den|det|man) forste|needed|until|to get)",
             r"\bnumber of (?:trials|tosses|rolls|throws|attempts)\b",
             r"\b(?:forste|first) (?:succes|success|sekser|six|plat|krone|head|tail|gang)\w*.{0,30}?"
             r"\b(?:i|on|in|ved) (?:det |the )?(?:\d+\.? )?(?:forsog|kast|trial|toss|roll|throw|attempt)",
             r"\b(?:i|on|in|ved) (?:det |the )?\d+\.? ?(?:forsog|kast|trial|toss|roll|throw|attempt)"]
SUPPORT_0 = [r"\{\s?0\s?,\s?1", r"\bantal(?:let)?(?: af)? (?:fejl|mislykkede|fiaskoer|nederlag|failures)\b",
             r"\bnumber of failures\b", r"\b(?:fejl|fiaskoer|failures)\w* (?:for|before|inden)\b"]
ORDINAL_TRIAL = [r"\b(?:i|on|in|ved) (?:det |the )?(\d+)(?:\.|st|nd|rd|th)? ?(?:forsog|kast|trial|toss|roll|throw|attempt)",
                 r"\b(?:forsog|kast|trial|toss|roll|throw|attempt)\w* (?:nr\.? ?|nummer |number |no\.? ?)(\d+)\b"]
NEG = [r"\bikke\b", r"\bnot\b", r"\bfejl", r"\bfail", r"\bdefekt", r"\bmislykke"]


def extract(text: str) -> Extraction:
    doc = Doc(text)
    ex = Extraction(asked=r"P(T \in \text{asked set})", asked_meaning="waiting time for the first success")
    hits = doc.hits(GEOM_PARAMS, "p")
    if hits:
        ps = {h.values[0] for h in hits}
        if len(ps) != 1:
            ex.notes.append(f"Found several success probabilities ({', '.join(h.quote for h in hits)}); read p.")
            return ex
        p, pquote, pspan = hits[0].values[0], hits[0].quote, [hits[0].span]
    else:
        probs = probabilities(text)
        if len(probs) != 1:
            ex.notes.append(f"Found {len(probs)} probabilities ({', '.join(q.text for q in probs) or 'none'}); "
                            "need exactly one success probability p per trial. Read p from the text.")
            return ex
        q = probs[0]
        sent = sentence_of(text, q)
        if re.search("|".join(NEG), Doc(sent).n):
            ex.notes.append(f"'{q.text}' is stated about a failure / negative event; decide whether p or 1 - p "
                            "is the success probability.")
            return ex
        p, pquote = q.value, q.text
        m = re.search(re.escape(Doc(q.text).n), doc.n)
        pspan = [m.span()] if m else []
    if not 0 < p < 1:
        ex.notes.append(f"Read p = {p}, which is not strictly between 0 and 1.")
        return ex
    qs = doc.question_span()
    s1, s0 = doc.any(SUPPORT_1), doc.any(SUPPORT_0)
    ords = doc.hits(ORDINAL_TRIAL, "k", span=qs, exclude=pspan)
    tmp = Extraction()
    ev, mom = resolve_asked(doc, tmp, qs, pspan + [h.span for h in ords], discrete=True, int_bounds=True)
    if ords:
        if ev is not None or mom is not None or len(ords) != 1 or not tmp.notes[0].startswith("Found 0"):
            ex.notes.append("Could not tell which trial number or event the question asks about; read it from "
                            "the text.")
            return ex
        k = ords[0].values[0]
        ev = Event(k, True, k, True, ords[0].quote, (ords[0].span,))
    else:
        ex.notes += tmp.notes
    if ev is None and mom is None:
        return ex
    if bool(s1) == bool(s0) and not (mom and mom[0] in ("Var", "SD")):
        ex.notes.append("Could not tell whether T counts trials up to and including the first success "
                        "(values 1, 2, ...; Pitman) or failures before it (values 0, 1, ...). Read it from the text.")
        return ex
    start = 1 if s1 else 0
    used = pspan + (list(ev.spans) if ev else [mom[1].span])
    if not check_leftover(doc, ex, qs, used):
        return ex
    ex.givens = [Given("p", p, "success probability per trial", pquote)]
    if s1 or s0:
        quote = doc.quote(*(s1 or s0).span()).strip()
        ex.givens.append(Given("start", sp.Integer(start), f"smallest value of T (support {{{start}, {start + 1}, ...}})",
                               quote, Origin.METHOD_TEMPLATE))
    if mom:
        ex.givens.append(asked_given(*mom))
        ex.asked = {"E": "E(T)", "Var": r"\mathrm{Var}(T)", "SD": r"\mathrm{SD}(T)"}[mom[0]]
        ex.asked_meaning = MOMENT_MEANING[mom[0]].split(": ")[1] + " of the geometric waiting time T"
    else:
        if (ev.hi is not None and ev.hi < start):
            ex.notes.append(f"'{ev.quote}' lies below the smallest value {start} of T; check the event.")
            return ex
        ex.givens += event_givens(ev)
        ex.asked = f"P({event_latex('T', ev.lo, ev.lo_inc, ev.hi, ev.hi_inc)})"
        ex.asked_meaning = f"probability of the asked event '{ev.quote}' for the geometric waiting time T"
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    L = sp.latex
    p = g["p"].value
    q = 1 - p
    s = int(g["start"].value) if "start" in g else 1
    steps = [Step(f"Name the variable: T geometric on {{{s}, {s + 1}, ...}} with success probability p.",
                  rf"P(T = k) = (1-p)^{{k - {s}}} p,\ k = {s}, {s + 1}, \ldots" if s else
                  r"P(T = k) = (1-p)^{k} p,\ k = 0, 1, \ldots", origin=Origin.METHOD_TEMPLATE)]
    if "asked" in g:
        key = MEANING_MOMENT[g["asked"].meaning]
        mean = 1 / p if s == 1 else q / p
        var = q / p**2
        res = {"E": mean, "Var": var, "SD": sp.sqrt(var)}[key]
        sym = {"E": "E(T)", "Var": r"\mathrm{Var}(T)", "SD": r"\mathrm{SD}(T)"}[key]
        form = {"E": r"E(T) = \frac{1}{p}" if s == 1 else r"E(T) = \frac{1-p}{p}",
                "Var": r"\mathrm{Var}(T) = \frac{1-p}{p^2}", "SD": r"\mathrm{SD}(T) = \frac{\sqrt{1-p}}{p}"}[key]
        steps.append(Step("Moments of the geometric distribution.", form, rf"{sym} = {L(sp.nsimplify(res))}",
                          sp.nsimplify(res)))
        return steps
    lo, lo_inc, hi, hi_inc = event_of(g)
    first, last = int_range(lo, lo_inc, hi, hi_inc, start=s)
    sym = f"P({event_latex('T', lo, lo_inc, hi, hi_inc)})"
    if last is not None and first == last:
        res = q ** (first - s) * p
        steps.append(Step("Probability of a single value: k - start failures, then a success.",
                          rf"P(T = k) = (1-p)^{{k - {s}}} p",
                          rf"P(T = {first}) = \left({L(q)}\right)^{{{first - s}}} \cdot {L(p)}"))
    else:
        tail = r"P(T \ge m) = (1-p)^{m - %d}" % s
        upper = "" if last is None else rf" - \left({L(q)}\right)^{{{last + 1 - s}}}"
        res = q ** (first - s) - (0 if last is None else q ** (last + 1 - s))
        steps.append(Step("Tail probabilities: T >= m means the first m - start trials all failed.",
                          tail + (r",\ P(m \le T \le n) = P(T \ge m) - P(T \ge n+1)" if last is not None else ""),
                          rf"{sym} = \left({L(q)}\right)^{{{first - s}}}{upper}"))
    res = sp.nsimplify(res)
    steps.append(Step("Compute.", sym, rf"{sym} = {L(res)}", res))
    return steps


TEMPLATE = MethodTemplate(
    id="dist.geometric",
    topic_code="3.4",
    name_en="Geometric distribution (waiting for the first success)",
    name_da="Den geometriske fordeling (ventetid til første succes)",
    triggers=(
        Trigger(r"\bgeometri", 3.0, "'geometrisk fordelt' / 'geometric'"),
        Trigger(r"\b(forste|first) (succes|success|sekser|six|gang)", 2.0, "waiting for the first success"),
        Trigger(r"\b(indtil|until|til og med|before|for)\b.{0,30}\b(succes|success|sekser|six)", 1.0,
                "trials until a success"),
        Trigger(r"\b(antal|number of) (forsog|kast|trials|tosses|rolls|fejl|failures)\b", 0.5,
                "counts trials or failures"),
    ),
    recognise=(
        "Independent trials with the same success probability p are repeated until the first success.",
        "T is the number of trials (values 1, 2, ...) or the number of failures before the success (0, 1, ...).",
    ),
    method=(
        "Read p, and decide the version: trials incl. the success ({1, 2, ...}, Pitman) or failures ({0, 1, ...}).",
        "P(T = k) = (1-p)^(k-1) p on {1, 2, ...}; P(T > k) = (1-p)^k (the first k trials fail).",
        "For an interval use P(m <= T <= n) = P(T >= m) - P(T >= n+1).",
        "E(T) = 1/p for trials, (1-p)/p for failures; Var = (1-p)/p^2 in both versions.",
    ),
    formulas=(
        Formula("Geometric on {1, 2, ...}", r"P(T = k) = (1-p)^{k-1} p", (PITMAN_3_4,), "k = 1, 2, ..."),
        Formula("Tail", r"P(T > k) = (1-p)^k", (PITMAN_3_4,), "version on {1, 2, ...}"),
        Formula("Mean and variance", r"E(T) = \frac{1}{p},\ \mathrm{Var}(T) = \frac{1-p}{p^2}", (PITMAN_3_4,),
                "version on {1, 2, ...}; on {0, 1, ...} the mean is (1-p)/p"),
    ),
    traps=(
        "Mixing the versions {1, 2, ...} (trials) and {0, 1, ...} (failures): the mean differs by 1.",
        "Exponent off by one: P(T = k) has k - 1 failures on {1, 2, ...}.",
        "P(T > k) = (1-p)^k but P(T >= k) = (1-p)^(k-1).",
        "Using p for the wrong event: the success is what ends the waiting.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_3_4,),
)
