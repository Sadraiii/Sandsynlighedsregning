"""P(a < X < b) for X ~ normal(mu, sigma^2) by standardising (Pitman 4.1).

Pitman writes normal(mu, sigma^2): the second parameter is the VARIANCE. Also holds the
Phi helpers and the mean / variance / sd readers shared with ``dist_clt_sum``.
"""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from .dist_poisson import (NUM, SNUM, Doc, Hit, check_leftover, event_givens, event_latex, event_of,
                           resolve_asked, two_args)

PITMAN_4_1 = Ref("Pitman section 4.1, Probability densities (the normal distribution)")
PITMAN_2_2 = Ref("Pitman section 2.2, Normal approximation (standard normal table)")

_IS = r"\s?(?:er|is|=|lig med|pa|of|af)?\s?"
MEAN_PATS = [rf"\b(?:middelvaerdi(?:en)?|forventningsvaerdi(?:en)?|forventning(?:en)?|expected value|"
             rf"mean(?!\sof)|μ|mu)(?:\s?μ)?{_IS}({SNUM})"]
VAR_PATS = [rf"\b(?:varians(?:en)?|variance)(?:\s?σ\^2)?{_IS}({NUM})", rf"(?:σ|sigma)\^2{_IS}({NUM})"]
SD_PATS = [rf"\b(?:spredning(?:en)?|standardafvigelse(?:n)?|standard deviation|sd)(?:\s?σ)?{_IS}({NUM})",
           rf"(?:σ|sigma)(?!\s?\^){_IS}({NUM})"]
NOTATION = r"(?:\bn|normal\w*)\s?\(([^()]*)\)"
NORMAL_CUE = [r"\bnormal", r"\bgauss", r"\bn\s?\(\s?-?\d"]
SUM_CUE = [r"\b(summen|sum|samlede|i alt|total|gennemsnit\w*|average|x\s?\+\s?y|x_?1\s?\+)\b"]
INDEP_CUE = [r"\buafhaengig", r"\bindependent", r"\biid\b", r"\bi\.i\.d"]


def phi(z: sp.Expr) -> sp.Expr:
    """Standard normal cdf, exact: (1 + erf(z / sqrt 2)) / 2."""
    return (1 + sp.erf(z / sp.sqrt(2))) / 2


def phi_steps(var: str, mu, sd, lo, lo_inc, hi, hi_inc, desc: str = "") -> list[Step]:
    """Standardise and write the probability with Phi; last step value = result."""
    L = sp.latex
    sym = f"P({event_latex(var, lo, lo_inc, hi, hi_inc)})"
    z = {}
    steps = [Step(desc or "Standardise: Z = (X - mu)/sigma is standard normal.",
                  rf"Z = \frac{{{var} - \mu}}{{\sigma}} \sim N(0, 1)",
                  rf"Z = \frac{{{var} - {L(mu)}}}{{{L(sd)}}}", origin=Origin.METHOD_TEMPLATE)]
    for name, v in (("lo", lo), ("hi", hi)):
        if v is not None:
            z[name] = sp.nsimplify((v - mu) / sd)
            steps.append(Step(f"z-value for {L(v)}.", rf"z = \frac{{x - \mu}}{{\sigma}}",
                              rf"z = \frac{{{L(v)} - {L(mu)}}}{{{L(sd)}}} = {L(z[name])}", z[name]))
    if "lo" in z and "hi" in z:
        form = rf"{sym} = \Phi(z_2) - \Phi(z_1)"
        shown = rf"\Phi\left({L(z['hi'])}\right) - \Phi\left({L(z['lo'])}\right)"
        res = phi(z["hi"]) - phi(z["lo"])
    elif "hi" in z:
        form, shown, res = rf"{sym} = \Phi(z)", rf"\Phi\left({L(z['hi'])}\right)", phi(z["hi"])
        if z["hi"].is_negative:
            shown += rf" = 1 - \Phi\left({L(-z['hi'])}\right)"
    else:
        form = rf"{sym} = 1 - \Phi(z)"
        shown = rf"1 - \Phi\left({L(z['lo'])}\right)"
        if z["lo"].is_negative:
            shown += rf" = \Phi\left({L(-z['lo'])}\right)"
        res = 1 - phi(z["lo"])
    res = sp.simplify(res)
    steps.append(Step("Write the probability with the standard normal cdf Phi (table, Pitman appendix).",
                      form, shown))
    steps.append(Step("Compute (Phi(z) = (1 + erf(z/sqrt 2))/2).", sym,
                      rf"{sym} = {shown} \approx {float(res):.4f}", res))
    return steps


def normal_params(doc: Doc, exclude=()) -> tuple[list[Hit], list[Hit], list[Hit], list[str]]:
    """(mean hits, variance hits, sd hits, notes); notation N(a, b) counts as mean a and VARIANCE b."""
    notes: list[str] = []
    means, vars_, sds = [], [], []
    taken = list(exclude)
    for m in re.finditer(NOTATION, doc.n):
        if any(not (m.end() <= a or m.start() >= b) for a, b in taken):
            continue
        content = m.group(1)
        if not re.search(r"\d", content):
            continue
        ab = two_args(content)
        q = doc.quote(*m.span()).strip()
        if ab is None:
            notes.append(f"Could not read the two parameters of '{q}' unambiguously (decimal comma?).")
            continue
        means.append(Hit((ab[0],), q, m.span(), "notation"))
        vars_.append(Hit((ab[1],), q, m.span(), "notation"))
        taken.append(m.span())
    means += doc.hits(MEAN_PATS, "mean", exclude=taken)
    taken += [h.span for h in means]
    vars_ += doc.hits(VAR_PATS, "var", exclude=taken)
    taken += [h.span for h in vars_]
    sds += doc.hits(SD_PATS, "sd", exclude=taken)
    return means, vars_, sds, notes


def unique_mean_var(means, vars_, sds) -> tuple[Hit | None, Hit | None, str | None]:
    """One mean and one spread (variance or sd), consistent; returns (mean, spread, note)."""
    mv = {h.values[0] for h in means}
    sq = {h.values[0] for h in vars_} | {h.values[0] ** 2 for h in sds}
    if len(mv) != 1 or len(sq) != 1:
        found = ", ".join(h.quote for h in means + vars_ + sds) or "none"
        return None, None, (f"Need exactly one mean and one variance or standard deviation; found {found}. "
                            "Read mu and sigma^2 from the text (normal(mu, sigma^2): the 2nd number is the variance).")
    spread = (vars_ or sds)[0]
    if spread.values[0] <= 0:
        return None, None, "The variance / standard deviation must be positive."
    return means[0], spread, None


def spread_given(h: Hit) -> Given:
    if h.kind == "sd":
        return Given("sigma", h.values[0], "standard deviation sigma", h.quote)
    return Given("sigma^2", h.values[0], "variance sigma^2 (normal(mu, sigma^2): 2nd parameter)", h.quote)


def sd_of(g: dict[str, Given]) -> tuple[sp.Expr, list[Step]]:
    if "sigma" in g:
        return g["sigma"].value, []
    v = g["sigma^2"].value
    sd = sp.sqrt(v)
    return sd, [Step("The second parameter is the variance; take the square root.", r"\sigma = \sqrt{\sigma^2}",
                     rf"\sigma = \sqrt{{{sp.latex(v)}}} = {sp.latex(sd)}", sd)]


def extract(text: str) -> Extraction:
    doc = Doc(text)
    ex = Extraction(asked=r"P(X \in \text{asked set})", asked_meaning="probability for a normal variable X")
    if doc.any(SUM_CUE) and doc.any(INDEP_CUE):
        ex.notes.append("The text talks about a sum/average of independent variables; use the template "
                        "'Sum of independent normals / CLT' (dist.clt_sum).")
        return ex
    means, vars_, sds, notes = normal_params(doc)
    ex.notes += notes
    mean, spread, note = unique_mean_var(means, vars_, sds)
    if note:
        ex.notes.append(note)
        return ex
    qs = doc.question_span()
    used = [h.span for h in means + vars_ + sds]
    ev, _ = resolve_asked(doc, ex, qs, used, discrete=False, moments=())
    if ev is None:
        return ex
    used += list(ev.spans)
    if not check_leftover(doc, ex, qs, used):
        return ex
    ex.givens = [Given("mu", mean.values[0], "mean mu", mean.quote), spread_given(spread)] + event_givens(ev)
    ex.asked = f"P({event_latex('X', ev.lo, ev.lo_inc, ev.hi, ev.hi_inc)})"
    ex.asked_meaning = f"probability of the asked event '{ev.quote}' for the normal variable X"
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    mu = g["mu"].value
    sd, steps = sd_of(g)
    var = sd**2
    steps.insert(0, Step("Name the variable: X ~ normal(mu, sigma^2).",
                         rf"X \sim N({sp.latex(mu)}, {sp.latex(var)})", origin=Origin.METHOD_TEMPLATE))
    return steps + phi_steps("X", mu, sd, *event_of(g))


TEMPLATE = MethodTemplate(
    id="dist.normal_standardise",
    topic_code="4.1",
    name_en="Normal probabilities by standardising",
    name_da="Normalfordelingen: sandsynligheder ved standardisering",
    triggers=(
        Trigger(r"\bnormalfordel|\bnormally distributed|\bnormal distribution\b|\bgauss", 3.0,
                "'normalfordelt' / 'normal distribution'"),
        Trigger(r"\bn\s?\(\s?-?\d+(?:[.,]\d+)?\s?[,;]\s?\d", 2.0, "notation N(mu, sigma^2)"),
        Trigger(r"\b(standardiser|standardise|standardize|standard normal|standardnormal)", 1.5, "standardising"),
        Trigger(r"φ|\bphi\b", 1.0, "Phi in the answer options"),
        Trigger(r"\b(spredning|standardafvigelse|standard deviation|varians|variance)\b", 0.5,
                "a variance or standard deviation is given"),
    ),
    recognise=(
        "X is normal with a given mean and variance (or standard deviation).",
        "The question asks for P(X < b), P(X > a) or P(a < X < b), often with options written with Phi.",
    ),
    method=(
        "Read mu and sigma^2; in normal(mu, sigma^2) the second number is the variance, so sigma = sqrt of it.",
        "Standardise: Z = (X - mu)/sigma ~ N(0, 1).",
        "Convert each bound to z = (x - mu)/sigma.",
        "P(X <= b) = Phi(z_b); P(X > a) = 1 - Phi(z_a); P(a < X < b) = Phi(z_b) - Phi(z_a).",
        "Look up Phi in the table or match the options written with Phi.",
    ),
    formulas=(
        Formula("Standardising", r"P(a < X \le b) = \Phi\left(\frac{b - \mu}{\sigma}\right) - "
                r"\Phi\left(\frac{a - \mu}{\sigma}\right)", (PITMAN_4_1,), "X ~ normal(mu, sigma^2)"),
        Formula("Symmetry", r"\Phi(-z) = 1 - \Phi(z)", (PITMAN_2_2,)),
    ),
    traps=(
        "normal(1, 4) has variance 4, so sigma = 2: dividing by 4 is wrong.",
        "P(X > a) = 1 - Phi(z), not Phi(z).",
        "For a continuous X, < and <= give the same probability; no continuity correction.",
        "Phi(-z) = 1 - Phi(z): check the sign of z before using the table.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_4_1,),
)
