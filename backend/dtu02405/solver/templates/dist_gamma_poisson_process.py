"""Gamma(r, lambda) as the r-th arrival time of a Poisson process / sum of r exponentials (Pitman 4.2).

Pitman's parametrisation: gamma(r, lambda) with RATE lambda, mean r / lambda.
P(T_r > t) = P(N(t) < r) = sum_{k < r} e^{-lambda t} (lambda t)^k / k!.
"""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from .transform_change_of_variable import NUM, REL, Found, fmt, num_value, parse_exponential, rel_norm, unique
from .transform_min_max import find_count

PITMAN_4_2 = Ref("Pitman section 4.2, Exponential and gamma distributions")
PITMAN_3_5 = Ref("Pitman section 3.5, The Poisson distribution")

_ORD_DA = {"anden": 2, "andet": 2, "tredje": 3, "fjerde": 4, "femte": 5, "sjette": 6, "syvende": 7,
           "ottende": 8, "niende": 9, "tiende": 10}
_ORD_EN = {"second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
           "ninth": 9, "tenth": 10}
_EVENT = r"(?:ankomst\w*|kunde\w*|haendelse\w*|hændelse\w*|opkald\w*|bil\w*|arrival\w*|event\w*|customer\w*|call\w*|jordskaelv\w*|jordskælv\w*|signal\w*)"
_SYM = r"(?P<s>[TSWXY])(?:_?\{?(?P<i>\d+)\}?)?"


def _rate(text: str) -> list[Found]:
    out = []
    for m in re.finditer(rf"(?:intensitet(?:en)?|rate|raten)\s*(?:er\s+|is\s+|=\s*|:\s*|lig med\s+|pa\s+|på\s+|of\s+)?"
                         rf"(?:(?:λ|lambda)\s*=\s*)?(?P<v>{NUM})", text, re.IGNORECASE):
        out.append(Found(num_value(m.group("v")), m.group(0), m.start()))
    for m in re.finditer(rf"(?:λ|lambda)\s*=\s*(?P<v>{NUM})", text):
        if not any(f.start <= m.start() < f.start + len(f.quote) for f in out):
            out.append(Found(num_value(m.group("v")), m.group(0), m.start()))
    return [f for f in out if f.value > 0]


def _shape(text: str) -> list[Found]:
    out = []
    for m in re.finditer(r"\br\s*=\s*(?P<v>\d+)(?![\w.,]\d)", text):
        out.append(Found(sp.Integer(m.group("v")), m.group(0), m.start()))
    for m in re.finditer(rf"\b(?P<v>\d+)\s*(?:\.|st|nd|rd|th|'te|’te|te)\s+{_EVENT}", text, re.IGNORECASE):
        out.append(Found(sp.Integer(m.group("v")), m.group(0), m.start()))
    words = {**_ORD_DA, **_ORD_EN}
    for m in re.finditer(rf"\b(?P<w>{'|'.join(words)})\s+(?:\w+\s+)?{_EVENT}", text, re.IGNORECASE):
        out.append(Found(sp.Integer(words[m.group("w").lower()]), m.group(0), m.start()))
    return out


def _gamma_explicit(text: str) -> tuple[Found, Found] | None:
    m = re.search(rf"\bgamma\w*\s*\(\s*(?:r\s*=\s*)?(?P<r>\d+)\s*[,;]\s*(?:(?:λ|lambda)\s*=\s*)?(?P<l>{NUM})\s*\)",
                  text, re.IGNORECASE)
    if not m:
        return None
    return Found(sp.Integer(m.group("r")), m.group(0), m.start()), Found(num_value(m.group("l")), m.group(0), m.start())


def _target(text: str):
    m = re.search(rf"P\s*\(\s*{_SYM}\s*(?P<r>{REL})\s*(?P<t>{NUM})\s*\)", text)
    if m:
        return "P", rel_norm(m.group("r")), num_value(m.group("t")), m.group(0), m.group("i")
    m = re.search(rf"\b(?P<f>E|Var|V|SD)\s*[\[(]\s*{_SYM}\s*[\])]", text)
    if m:
        return {"V": "Var"}.get(m.group("f"), m.group("f")), None, None, m.group(0), m.group("i")
    m = re.search(r"(forventede?|middelvaerdi|middelværdi|expected|mean)\s+(?:\w+\s+){0,2}?(ventetid\w*|tid\w*|waiting time|time)\b",
                  text, re.IGNORECASE)
    if m:
        return "E", None, None, m.group(0), None
    return None


def extract(text: str) -> Extraction:
    ex = Extraction(asked=r"P(T_r > t)", asked_meaning="probability or moment of the r-th arrival time T_r ~ gamma(r, lambda)")
    gx = _gamma_explicit(text)
    tgt = _target(text)
    if gx:
        r, lam = gx
    else:
        lam = unique(_rate(text))
        if lam is None:
            exps = parse_exponential(text)
            lam = Found(exps[0].params["lambda"], exps[0].quote, exps[0].start) if len(exps) == 1 else None
        shapes = _shape(text)
        if tgt and tgt[4]:
            shapes.append(Found(sp.Integer(tgt[4]), tgt[3], 0))
        if not shapes and re.search(r"\b(sum|summen)\b", text, re.IGNORECASE):
            c = find_count(text)
            shapes = [c] if c else []
        r = unique(shapes)
    if lam is None:
        ex.notes.append("Could not read the rate lambda (events per time unit). Note: a mean waiting time m "
                        "between events means lambda = 1/m.")
    if r is None:
        ex.notes.append("Could not read r (which arrival, or how many exponentials are summed).")
    if tgt is None:
        ex.notes.append("Could not read the target: write it as P(T > t), E(T) or Var(T).")
    if lam is None or r is None or tgt is None:
        return ex
    if r.value < 1:
        ex.notes.append("r must be a positive integer for the Poisson-process formula.")
        return ex
    what, rel, t, q, _ = tgt
    ex.givens = [Given("r", r.value, "shape: number of the arrival / number of exponentials summed", r.quote),
                 Given("lambda", lam.value, "rate of the Poisson process / of each exponential", lam.quote),
                 Given("target", None, f"{what}:{rel}", q, Origin.METHOD_TEMPLATE)]
    if t is not None:
        ex.givens.append(Given("t", t, "time in the asked event", q))
        ex.asked = r"P(T_r \le t)" if rel.startswith("<") else r"P(T_r > t)"
    else:
        ex.asked = {"E": "E(T_r)", "Var": "Var(T_r)", "SD": "SD(T_r)"}[what]
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    r, lam = int(g["r"].value), g["lambda"].value
    what, rel = g["target"].meaning.split(":")
    steps = [Step("The r-th arrival time is a sum of r independent exponential(lambda) gaps.",
                  r"T_r \sim \text{gamma}(r, \lambda)", rf"T_{{{r}}} \sim \text{{gamma}}({r}, {fmt(lam)})",
                  origin=Origin.METHOD_TEMPLATE)]
    if what == "P":
        t = g["t"].value
        mu = lam * t
        terms = [sp.exp(-mu) * mu**k / sp.factorial(k) for k in range(r)]
        surv = sp.nsimplify(sp.simplify(sum(terms)))
        steps.append(Step("T_r > t exactly when fewer than r arrivals happen in (0, t]; N(t) ~ Poisson(lambda t).",
                          r"P(T_r > t) = P(N(t) \le r-1) = \sum_{k=0}^{r-1} e^{-\lambda t}\frac{(\lambda t)^k}{k!}",
                          rf"\lambda t = {fmt(mu)},\quad P(T_{{{r}}} > {fmt(t)}) = \sum_{{k=0}}^{{{r - 1}}} e^{{-{fmt(mu)}}}\frac{{{fmt(mu)}^k}}{{k!}} = {fmt(surv)}"))
        if rel.startswith("<"):
            res = sp.nsimplify(1 - surv)
            steps.append(Step("Complement.", r"P(T_r \le t) = 1 - P(T_r > t)",
                              rf"P(T_{{{r}}} \le {fmt(t)}) = 1 - \left({fmt(surv)}\right) = {fmt(res)}", res))
        else:
            steps.append(Step("Result.", r"P(T_r > t)", rf"P(T_{{{r}}} > {fmt(t)}) = {fmt(surv)}", surv))
    elif what == "E":
        res = sp.Rational(r) / lam
        steps.append(Step("Mean of gamma(r, lambda).", r"E(T_r) = \frac{r}{\lambda}",
                          rf"E(T_{{{r}}}) = \frac{{{r}}}{{{fmt(lam)}}} = {fmt(res)}", res))
    else:
        var = sp.Rational(r) / lam**2
        res = var if what == "Var" else sp.sqrt(var)
        lat = r"Var(T_r) = \frac{r}{\lambda^2}" if what == "Var" else r"SD(T_r) = \frac{\sqrt r}{\lambda}"
        steps.append(Step(f"{what} of gamma(r, lambda).", lat, rf"{what}(T_{{{r}}}) = {fmt(res)}", res))
    return steps


TEMPLATE = MethodTemplate(
    id="dist.gamma_poisson_process",
    topic_code="4.2",
    name_en="Gamma distribution: arrival times in a Poisson process",
    name_da="Gammafordeling: ankomsttider i en Poissonproces",
    triggers=(
        Trigger(r"\bgamma\w*", 2.5, "gamma distribution"),
        Trigger(r"\bpoisson ?proces\w*|\bpoisson process\w*", 2.0, "Poisson process"),
        Trigger(r"\b(\d+\.|anden|tredje|fjerde|femte|second|third|fourth|fifth|\d+(st|nd|rd|th)) (\w+ )?(ankomst|kunde|haendelse|opkald|arrival|event|customer|call)", 2.0,
                "the r-th arrival / event"),
        Trigger(r"\b(ventetid\w*|waiting time|ankomsttid\w*|arrival time)\b", 1.0, "waiting time"),
        Trigger(r"\b(sum|summen) af .{0,40}eksponential|\bsum of .{0,40}exponential", 2.0, "sum of exponentials"),
        Trigger(r"\b(intensitet\w*|rate)\b", 0.3, "a rate is given"),
    ),
    recognise=(
        "Events arrive as a Poisson process with rate lambda; the question is about the time of the r-th event.",
        "Or: a sum of r independent exponential(lambda) variables.",
    ),
    method=(
        "Identify the rate lambda (events per time unit) and r (which event).",
        "T_r ~ gamma(r, lambda): density lambda^r t^{r-1} e^{-lambda t} / (r-1)!, mean r/lambda, variance r/lambda^2.",
        "For probabilities switch to counts: T_r > t exactly when N(t) <= r - 1, with N(t) ~ Poisson(lambda t).",
        "Sum the Poisson probabilities (or take the complement).",
    ),
    formulas=(
        Formula("Gamma density (rate lambda)", r"f(t) = \frac{\lambda^r t^{r-1} e^{-\lambda t}}{(r-1)!},\ t > 0", (PITMAN_4_2,)),
        Formula("Arrival time vs count", r"P(T_r > t) = P(N(t) < r) = \sum_{k=0}^{r-1} e^{-\lambda t}\frac{(\lambda t)^k}{k!}",
                (PITMAN_4_2, PITMAN_3_5)),
        Formula("Mean and variance", r"E(T_r) = \frac{r}{\lambda},\qquad Var(T_r) = \frac{r}{\lambda^2}", (PITMAN_4_2,)),
        Formula("Sum of exponentials", r"X_1 + \dots + X_r \sim \text{gamma}(r, \lambda)", (PITMAN_4_2,), "X_i i.i.d. exponential(lambda)"),
    ),
    traps=(
        "Rate vs mean: 'on average one every 10 minutes' is lambda = 1/10 per minute, not 10.",
        "Pitman uses rate lambda; software and some books use scale theta = 1/lambda.",
        "P(T_r > t) sums k = 0, ..., r - 1 (fewer than r events), not up to r.",
        "Units: lambda t must use the same time unit for both.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_4_2,),
)
