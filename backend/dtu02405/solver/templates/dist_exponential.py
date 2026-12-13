"""Exponential waiting times with RATE lambda, incl. the memoryless property (Pitman 4.2).

Pitman: T ~ exponential(lambda) has density lambda e^(-lambda t), E(T) = 1/lambda.
"Middelværdi 2" therefore means lambda = 1/2 (the 02402 convention beta = mean is a trap).
"""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from .dist_poisson import (NUM, Doc, Hit, MEANING_MOMENT, MOMENT_MEANING, _PER_UNIT, asked_given,
                           check_leftover, event_givens, event_latex, event_of, resolve_asked, to_value)

PITMAN_4_2 = Ref("Pitman section 4.2, Exponential and gamma distributions")

EXP_CUE = [r"\beksponential", r"\bexponential", r"\bexponentially"]
_IS = r"\s?(?:er|is|=|lig med|pa|of|af)?\s?"
RATE_PATS = [
    rf"\b(?:eksponential|exponential)\w*\s?\(\s?(?:(?:λ|lambda)\s?=\s?)?({NUM})\s?\)",
    rf"\b(?:intensitet(?:en)?|intensity|rate|raten|hastighed(?:en)?|parameter(?:en)?\s(?:λ|lambda)|λ|lambda)"
    rf"(?:\s?(?:λ|lambda))?{_IS}({NUM})",
]
MEAN_PATS = [
    rf"\b(?:middelvaerdi(?:en)?|middelventetid(?:en)?|middellevetid(?:en)?|forventet \w+|forventede \w+|"
    rf"forventning(?:en)?|gennemsnitlig\w* \w+|i gennemsnit|mean(?!\sof)|mean \w+ time|expected \w+|"
    rf"average \w+|on average){_IS}({NUM})",
]
BARE_PARAM = [rf"\bparameter(?:en)?{_IS}({NUM})"]
COND_CUE = [r"\bgivet at\b", r"\bgiven that\b", r"\ballerede\b", r"\balready\b", r"\byderligere\b",
            r"\badditional\b", r"\bbetinget\b", r"\bconditional\b", r"\bhar ventet\b", r"\bhas waited\b",
            r"\bhas lasted\b", r"\bhar varet\b", r"p\s?\([^()]*\|"]


def _memoryless(doc: Doc, span, exclude) -> tuple[list[tuple[Hit, Hit]], list[str]]:
    """Hits: ('s', 't') with T > s + t | T > s, read from P(T > a | T > s) or 'already waited s, at least t more'."""
    n = doc.n[:span[1]]
    out: list[tuple[Hit, Hit]] = []
    for m in re.finditer(rf"p\s?\(\s?[a-z]\s?>=?\s?({NUM})\s?\|\s?[a-z]\s?>=?\s?({NUM})\s?\)", n):
        if m.start() >= span[0]:
            a, s = to_value(m.group(1)), to_value(m.group(2))
            q = doc.quote(*m.span()).strip()
            out.append((Hit((s,), q, m.span()), Hit((a - s,), q, m.span())))
    if out:
        return out, []
    sm = list(re.finditer(rf"\b(?:allerede|already|har ventet|has waited|have waited|has lasted|har varet|"
                          rf"virket|worked|been working|fungeret)\D{{0,30}}?({NUM})", doc.n))
    tm = [m for m in re.finditer(rf"\b(?:yderligere|endnu|additional|another|further|more)\s(?:mindst\s|at least\s)?"
                                 rf"({NUM})|\b(?:mindst|at least)\s({NUM})\s?\S*\s(?:mere|til|more|longer|yderligere)",
                                 n) if m.start() >= span[0]]
    if len(sm) == 1 and len(tm) == 1:
        s = to_value(sm[0].group(1))
        t = to_value(tm[0].group(1) or tm[0].group(2))
        return [(Hit((s,), doc.quote(*sm[0].span()).strip(), sm[0].span()),
                 Hit((t,), doc.quote(*tm[0].span()).strip(), tm[0].span()))], []
    notes = []
    if sm or tm:
        notes.append("This looks like a memoryless question, but the elapsed time s and the extra time t "
                     "could not be read unambiguously. Use P(T > s + t | T > s) = P(T > t) = e^(-lambda t).")
    return [], notes


def extract(text: str) -> Extraction:
    doc = Doc(text)
    ex = Extraction(asked=r"P(T \in \text{asked set})", asked_meaning="probability for an exponential time T")
    rates = doc.hits(RATE_PATS, "rate")
    means = doc.hits(MEAN_PATS, "mean", exclude=[h.span for h in rates])
    bare = doc.hits(BARE_PARAM, "bare", exclude=[h.span for h in rates + means])
    lam = {h.values[0] for h in rates} | {1 / h.values[0] for h in means if h.values[0] != 0}
    if bare and not lam:
        ex.notes.append(f"'{bare[0].quote}': a bare 'parameter' could be the rate lambda (Pitman) or the mean "
                        "(other courses). Read from the text whether it is a rate (lambda) or a mean (1/lambda).")
        return ex
    if len(lam) != 1 or len(rates + means) == 0:
        ex.notes.append(f"Found {len(rates)} rate(s) and {len(means)} mean(s) "
                        f"({', '.join(h.quote for h in rates + means) or 'none'}); need exactly one value of lambda. "
                        "Read the rate lambda, or the mean 1/lambda, from the text.")
        return ex
    ph = (rates or means)[0]
    if ph.kind == "mean" and re.search(_PER_UNIT, doc.n[ph.span[1]:ph.span[1] + 30]):
        ex.notes.append(f"'{ph.quote}' is an average number of events per time unit, i.e. a rate lambda, "
                        "not a mean waiting time. Check which it is, then lambda = that rate.")
        return ex
    if ph.values[0] <= 0:
        ex.notes.append("The rate / mean must be positive.")
        return ex
    qs = doc.question_span()
    used = [h.span for h in rates + means]
    ex.notes.append("Check that lambda and the times in the question use the same time unit.")
    if doc.any(COND_CUE):
        ml, notes = _memoryless(doc, qs, used)
        ex.notes += notes
        if len(ml) != 1:
            if not notes:
                ex.notes.append("The question is conditional ('givet / given / allerede'); read the condition "
                                "T > s and the asked event from the text.")
            return ex
        sh, th = ml[0]
        s, t = sh.values[0], th.values[0]
        if not (s >= 0 and t > 0):
            ex.notes.append(f"'{th.quote}': could not read a positive extra time t.")
            return ex
        if not check_leftover(doc, ex, qs, used + [sh.span, th.span]):
            return ex
        ex.givens = [_param_given(ph), Given("s", s, "time already elapsed (condition T > s)", sh.quote),
                     Given("t", t, "extra time asked about (T > s + t)", th.quote)]
        ex.asked = r"P(T > s + t \mid T > s)"
        ex.asked_meaning = "probability of lasting t longer, given it has already lasted s (memoryless)"
        ex.complete = True
        return ex
    ev, mom = resolve_asked(doc, ex, qs, used, discrete=False)
    if ev is None and mom is None:
        return ex
    used += list(ev.spans) if ev else [mom[1].span]
    if not check_leftover(doc, ex, qs, used):
        return ex
    ex.givens = [_param_given(ph)]
    if mom:
        ex.givens.append(asked_given(*mom))
        ex.asked = {"E": "E(T)", "Var": r"\mathrm{Var}(T)", "SD": r"\mathrm{SD}(T)"}[mom[0]]
        ex.asked_meaning = MOMENT_MEANING[mom[0]].split(": ")[1] + " of the exponential time T"
    else:
        if (ev.lo is not None and ev.lo < 0) or (ev.hi is not None and ev.hi <= 0):
            ex.notes.append(f"'{ev.quote}': an exponential time is positive; check the event.")
            return ex
        ex.givens += event_givens(ev)
        ex.asked = f"P({event_latex('T', ev.lo, ev.lo_inc, ev.hi, ev.hi_inc)})"
        ex.asked_meaning = f"probability of the asked event '{ev.quote}' for the exponential time T"
    ex.complete = True
    return ex


def _param_given(h: Hit) -> Given:
    if h.kind == "mean":
        return Given("E(T)", h.values[0], "mean waiting time E(T) = 1/lambda", h.quote)
    return Given("lambda", h.values[0], "rate lambda (density lambda e^(-lambda t))", h.quote)


def solve(g: dict[str, Given]) -> list[Step]:
    L = sp.latex
    steps: list[Step] = []
    if "lambda" in g:
        lam = g["lambda"].value
    else:
        m = g["E(T)"].value
        lam = 1 / m
        steps.append(Step("The mean of exponential(lambda) is 1/lambda, so lambda = 1/mean.",
                          r"\lambda = \frac{1}{E(T)}", rf"\lambda = \frac{{1}}{{{L(m)}}} = {L(lam)}", lam))
    steps.insert(0, Step("Name the variable: T ~ exponential(lambda), rate lambda.",
                         r"f(t) = \lambda e^{-\lambda t},\ P(T > t) = e^{-\lambda t},\ t \ge 0",
                         origin=Origin.METHOD_TEMPLATE))
    if "s" in g:
        s, t = g["s"].value, g["t"].value
        res = sp.exp(-lam * t)
        steps.append(Step("Memoryless property: having lasted s does not change the remaining time.",
                          r"P(T > s + t \mid T > s) = \frac{e^{-\lambda (s+t)}}{e^{-\lambda s}} = P(T > t)",
                          rf"P(T > {L(s + t)} \mid T > {L(s)}) = P(T > {L(t)})"))
        steps.append(Step("Compute.", r"P(T > t) = e^{-\lambda t}",
                          rf"P(T > {L(t)}) = e^{{-{L(lam)} \cdot {L(t)}}} = {L(res)} \approx {float(res):.4f}", res))
        return steps
    if "asked" in g:
        key = MEANING_MOMENT[g["asked"].meaning]
        res = {"E": 1 / lam, "Var": 1 / lam**2, "SD": 1 / lam}[key]
        sym = {"E": "E(T)", "Var": r"\mathrm{Var}(T)", "SD": r"\mathrm{SD}(T)"}[key]
        form = {"E": r"E(T) = \frac{1}{\lambda}", "Var": r"\mathrm{Var}(T) = \frac{1}{\lambda^2}",
                "SD": r"\mathrm{SD}(T) = \frac{1}{\lambda}"}[key]
        steps.append(Step("Moments of the exponential distribution.", form, rf"{sym} = {L(res)}", res))
        return steps
    lo, lo_inc, hi, hi_inc = event_of(g)
    sym = f"P({event_latex('T', lo, lo_inc, hi, hi_inc)})"
    a = lo if lo is not None and lo > 0 else 0
    surv_a = sp.exp(-lam * a)
    surv_b = sp.exp(-lam * hi) if hi is not None else sp.Integer(0)
    res = sp.simplify(surv_a - surv_b)
    shown = (rf"e^{{-{L(lam)} \cdot {L(a)}}}" if a != 0 else "1") + (
        rf" - e^{{-{L(lam)} \cdot {L(hi)}}}" if hi is not None else "")
    steps.append(Step("Use the survival function P(T > t) = e^(-lambda t); < and <= are the same here.",
                      rf"{sym} = P(T > a) - P(T > b)", rf"{sym} = {shown}"))
    steps.append(Step("Compute.", sym, rf"{sym} = {L(res)} \approx {float(res):.4f}", res))
    return steps


TEMPLATE = MethodTemplate(
    id="dist.exponential",
    topic_code="4.2",
    name_en="Exponential distribution (waiting times, memoryless)",
    name_da="Eksponentialfordelingen (ventetider, hukommelsesløshed)",
    triggers=(
        Trigger(r"\beksponential|\bexponential", 3.0, "'eksponentialfordelt' / 'exponential'"),
        Trigger(r"\b(hukommelseslos|memoryless|lack of memory)", 2.0, "memoryless property"),
        Trigger(r"\b(ventetid|waiting time|levetid|lifetime|life time|holdbarhed)", 1.0, "a waiting time / lifetime"),
        Trigger(r"\b(intensitet|intensity|rate)\b", 1.0, "a rate / intensity"),
        Trigger(r"\b(allerede|already|yderligere|additional)\b", 0.5, "already waited / additional time"),
    ),
    recognise=(
        "T is a waiting time or lifetime, exponential with a rate (intensitet) or a mean.",
        "Asks P(T > t), P(T < t), P(a < T < b), E(T), or P(T > s + t | T > s) (memoryless).",
    ),
    method=(
        "Read lambda: a rate/intensitet is lambda; a mean (middelværdi) m gives lambda = 1/m.",
        "Use P(T > t) = e^(-lambda t), P(T <= t) = 1 - e^(-lambda t).",
        "For an interval: P(a < T < b) = e^(-lambda a) - e^(-lambda b).",
        "Given T > s, the remaining time is again exponential(lambda): P(T > s + t | T > s) = e^(-lambda t).",
    ),
    formulas=(
        Formula("Exponential density", r"f(t) = \lambda e^{-\lambda t}", (PITMAN_4_2,), "t >= 0, rate lambda"),
        Formula("Survival function", r"P(T > t) = e^{-\lambda t}", (PITMAN_4_2,)),
        Formula("Mean and variance", r"E(T) = \frac{1}{\lambda},\ \mathrm{Var}(T) = \frac{1}{\lambda^2}",
                (PITMAN_4_2,)),
        Formula("Memoryless property", r"P(T > s + t \mid T > s) = P(T > t)", (PITMAN_4_2,)),
    ),
    traps=(
        "Rate vs mean: 'middelværdi 2' means lambda = 1/2, so P(T > t) = e^(-t/2), not e^(-2t).",
        "Memoryless: the answer to P(T > s + t | T > s) does not depend on s.",
        "Mixing units: a rate per hour with a time in minutes.",
        "The standard deviation equals the mean 1/lambda; the variance is 1/lambda^2.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_4_2,),
)
