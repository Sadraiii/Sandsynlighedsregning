"""Sums and averages of independent variables: exact for normals, CLT approximation otherwise
(Pitman 3.3, 4.1, 5.4).

Two shapes are read:
* n independent copies with a common mean mu and variance sigma^2: S_n = X_1 + ... + X_n ~ N(n mu, n sigma^2)
  and the average ~ N(mu, sigma^2 / n) (exact for normal X_i, approximate by the CLT otherwise);
* named independent normals X ~ N(.,.), Y ~ N(.,.) and an event for a linear combination, P(X + Y > c).
"""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from .dist_normal_standardise import (INDEP_CUE, NORMAL_CUE, normal_params, phi_steps, sd_of, spread_given,
                                      unique_mean_var)
from .dist_poisson import (NUM, SNUM, Doc, Event, Hit, check_leftover, event_givens, event_latex, event_of,
                           resolve_asked, to_value, two_args)
from .moments_linearity import VARS, parse_linear

PITMAN_3_3 = Ref("Pitman section 3.3, Standard deviation and normal approximation (sums)")
PITMAN_4_1 = Ref("Pitman section 4.1, Probability densities (the normal distribution)")
PITMAN_5_4 = Ref("Pitman section 5.4, Operations (sums of independent normal variables)")

N_PATS = [r"\bn\s?=\s?(\d+)\b",
          r"\b(\d+)\s(?:uafhaengige|independent|iid|i\.i\.d\.?)\b",
          r"\b(?:summen|sum|gennemsnittet|average|the mean|totalen|total)\s(?:af|of)\s(?:de\s|the\s)?(\d+)\b",
          r"\b(\d+)\s(?:stk|enheder|units|items|personer|people|kunder|customers|pakker|packages|malinger|"
          r"measurements|observationer|observations|komponenter|components|dele|parts|flasker|bottles|poser|bags|"
          r"elever|students|passagerer|passengers)\b"]
SUM_Q = [r"\b(?:summen|sum|samlede|samlet|i alt|total\w*|tilsammen|together|combined)\b"]
AVG_Q = [r"\b(?:gennemsnit\w*|average|sample mean|middeltal\w*|empirisk\w* middelvaerdi)\b"]
DISCRETE = [r"\b(terning\w*|die|dice|binomial\w*|poisson\w*|antal(?:let)?|number of|heltal\w*|integer\w*|"
            r"bernoulli\w*|kast|tosses|plat|krone|coin)\b"]
NAMED_NOTATION = r"\b([xyz])\s?(?:~|∼|er|is|follows|folger)\s?(?:normalfordelt\s?|normally distributed\s?)?(?:n|normal)\s?\(([^()]*)\)"
NAMED_WORDS = (rf"\b([xyz])\s(?:er|is)\s(?:normal\w*)(?:\s(?:distributed|fordelt))?\s(?:med|with)\s"
               rf"(?:middelvaerdi(?:en)?|mean)\s({SNUM})\s(?:og|and)\s(varians(?:en)?|variance|spredning(?:en)?|"
               rf"standardafvigelse(?:n)?|standard deviation)\s({NUM})")
COMBO_EVENT = rf"p\s?\(\s?([0-9xyz+\-*., ]+?)\s?(<=|>=|≤|≥|<|>)\s?({SNUM})\s?\)"


def _named(doc: Doc, ex: Extraction) -> dict[sp.Symbol, tuple[Hit, Hit, str]]:
    out: dict[sp.Symbol, tuple[Hit, Hit, str]] = {}
    for m in re.finditer(NAMED_NOTATION, doc.n):
        ab = two_args(m.group(2))
        q = doc.quote(*m.span()).strip()
        if ab is None:
            ex.notes.append(f"Could not read the two parameters of '{q}' unambiguously.")
            continue
        out.setdefault(VARS[m.group(1)], (Hit((ab[0],), q, m.span()), Hit((ab[1],), q, m.span()), "var"))
    for m in re.finditer(NAMED_WORDS, doc.n):
        q = doc.quote(*m.span()).strip()
        kind = "var" if m.group(3).startswith("var") else "sd"
        out.setdefault(VARS[m.group(1)], (Hit((to_value(m.group(2)),), q, m.span()),
                                          Hit((to_value(m.group(4)),), q, m.span()), kind))
    return out


def _extract_named(doc: Doc, ex: Extraction, named) -> Extraction:
    qs = doc.question_span()
    evs = [m for m in re.finditer(COMBO_EVENT, doc.n[:qs[1]]) if m.start() >= qs[0]]
    combos = [(m, parse_linear(m.group(1))) for m in evs]
    combos = [(m, e) for m, e in combos if e is not None and len(e.free_symbols) >= 1]
    if len(combos) != 1:
        ex.notes.append("Found several normal variables but not exactly one event like 'P(X + Y > 5)' in the "
                        "question. Read the combination and the bound from the text.")
        return ex
    m, expr = combos[0]
    if sp.Poly(expr, *expr.free_symbols).total_degree() != 1:
        ex.notes.append(f"'{doc.quote(*m.span())}' is not linear in the variables.")
        return ex
    missing = [v for v in expr.free_symbols if v not in named]
    if missing:
        ex.notes.append(f"The distribution of {', '.join(map(str, missing))} was not found in the text.")
        return ex
    if len(expr.free_symbols) > 1 and not doc.any(INDEP_CUE):
        ex.notes.append("The text does not say the variables are independent; Var of a sum needs independence.")
        return ex
    used = [m.span()] + [h.span for v in named for h in named[v][:2]]
    if not check_leftover(doc, ex, qs, used):
        return ex
    for v in sorted(expr.free_symbols, key=str):
        mh, sh, kind = named[v]
        if sh.values[0] <= 0:
            ex.notes.append(f"The spread of {v} must be positive.")
            return ex
        ex.givens.append(Given(f"E({v})", mh.values[0], f"mean of {v}", mh.quote))
        ex.givens.append(Given(f"Var({v})" if kind == "var" else f"SD({v})", sh.values[0],
                               f"variance of {v} (N(mu, sigma^2): 2nd parameter)" if kind == "var"
                               else f"standard deviation of {v}", sh.quote))
    rel, c = m.group(2), to_value(m.group(3))
    lo, lo_inc, hi, hi_inc = {"<": (None, False, c, False), "<=": (None, False, c, True), "≤": (None, False, c, True),
                              ">": (c, False, None, False), ">=": (c, True, None, False),
                              "≥": (c, True, None, False)}[rel]
    ev = Event(lo, lo_inc, hi, hi_inc, doc.quote(*m.span()).strip(), (m.span(),))
    ex.givens += event_givens(ev)
    ex.givens.append(Given("combination", expr, "the linear combination in the asked event",
                           doc.quote(*m.span()).strip(), Origin.METHOD_TEMPLATE))
    ex.asked = f"P({event_latex(sp.latex(expr), lo, lo_inc, hi, hi_inc)})"
    ex.asked_meaning = "probability for a linear combination of independent normal variables"
    ex.complete = True
    return ex


def extract(text: str) -> Extraction:
    doc = Doc(text)
    ex = Extraction(asked=r"P(S_n \in \text{asked set})",
                    asked_meaning="probability for a sum or average of independent variables")
    named = _named(doc, ex)
    if len(named) >= 2:
        return _extract_named(doc, ex, named)
    qs = doc.question_span()
    ev, _ = resolve_asked(doc, ex, qs, [], discrete=False, moments=())
    if ev is None:
        return ex
    nh = doc.hits(N_PATS, "n", exclude=list(ev.spans))
    ns = {h.values[0] for h in nh}
    if len(ns) != 1:
        ex.notes.append(f"Found {len(ns)} candidate numbers of variables n ({', '.join(h.quote for h in nh) or 'none'}); "
                        "read n from the text.")
        return ex
    n = nh[0].values[0]
    means, vars_, sds, notes = normal_params(doc, exclude=[h.span for h in nh] + list(ev.spans))
    ex.notes += notes
    mean, spread, note = unique_mean_var(means, vars_, sds)
    if note:
        ex.notes.append(note + " (These are for ONE of the variables.)")
        return ex
    s_cue = doc.any(SUM_Q, qs, list(ev.spans))
    a_cue = doc.any(AVG_Q, qs, list(ev.spans))
    if bool(s_cue) == bool(a_cue):
        ex.notes.append("Could not tell whether the question asks about the sum or the average of the variables; "
                        "read it from the question.")
        return ex
    exact = doc.any(NORMAL_CUE) is not None
    if not exact and doc.any(DISCRETE):
        ex.notes.append("The variables look discrete (counts, dice, coins): the normal approximation may need a "
                        "continuity correction (+-1/2). Decide from the text, then standardise.")
        return ex
    used = [h.span for h in nh + means + vars_ + sds] + list(ev.spans)
    if not check_leftover(doc, ex, qs, used):
        return ex
    if not doc.any(INDEP_CUE):
        ex.notes.append("Assumed the variables are independent (the text does not say it explicitly).")
    if not exact:
        ex.notes.append("The variables are not stated to be normal: the result is the CLT approximation.")
    kind = "sum" if s_cue else "average"
    cue = s_cue or a_cue
    ex.givens = [Given("n", n, "number of independent variables", nh[0].quote),
                 Given("mu", mean.values[0], "mean of ONE variable", mean.quote), spread_given(spread)]
    ex.givens[-1].meaning += " of ONE variable"
    ex.givens.append(Given("asked", None, f"asked about the {kind}{'' if exact else ' (CLT approximation)'}",
                           doc.quote(*cue.span()).strip(), Origin.METHOD_TEMPLATE))
    ex.givens += event_givens(ev)
    var = "S" if kind == "sum" else r"\bar X"
    ex.asked = f"P({event_latex(var, ev.lo, ev.lo_inc, ev.hi, ev.hi_inc)})"
    ex.asked_meaning = f"probability of '{ev.quote}' for the {kind} of {n} independent variables"
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    L = sp.latex
    if "combination" in g:
        expr = g["combination"].value
        syms = sorted(expr.free_symbols, key=str)
        steps: list[Step] = []
        variances = {}
        for v in syms:
            if f"Var({v})" in g:
                variances[v] = g[f"Var({v})"].value
            else:
                variances[v] = g[f"SD({v})"].value ** 2
        mean = sp.nsimplify(expr.subs({v: g[f"E({v})"].value for v in syms}))
        var = sp.nsimplify(sum(expr.coeff(v) ** 2 * variances[v] for v in syms))
        w = L(expr)
        steps.append(Step("A linear combination of independent normals is normal.",
                          r"aX + bY + c \sim N\left(a\mu_X + b\mu_Y + c,\ a^2\sigma_X^2 + b^2\sigma_Y^2\right)",
                          origin=Origin.METHOD_TEMPLATE))
        steps.append(Step("Mean of the combination (linearity).", rf"E({w})", rf"E({w}) = {L(mean)}", mean))
        steps.append(Step("Variance of the combination (independence, squared coefficients).",
                          rf"\mathrm{{Var}}({w})",
                          rf"\mathrm{{Var}}({w}) = " + " + ".join(
                              rf"\left({L(expr.coeff(v))}\right)^2 \cdot {L(variances[v])}" for v in syms)
                          + rf" = {L(var)}", var))
        return steps + phi_steps(f"({w})", mean, sp.sqrt(var), *event_of(g))
    n, mu = g["n"].value, g["mu"].value
    sd1, steps = sd_of(g)
    kind = "sum" if "sum" in g["asked"].meaning else "average"
    approx = "CLT" in g["asked"].meaning
    var1 = sd1**2
    if kind == "sum":
        m, v, var = n * mu, n * var1, "S"
        steps.append(Step(("Central limit theorem: the sum is approximately normal." if approx else
                           "A sum of independent normals is normal.") + " Mean n mu, variance n sigma^2.",
                          r"S = X_1 + \cdots + X_n,\ E(S) = n\mu,\ \mathrm{Var}(S) = n\sigma^2",
                          rf"E(S) = {L(n)} \cdot {L(mu)} = {L(m)},\ \mathrm{{Var}}(S) = {L(n)} \cdot {L(var1)} = {L(v)}",
                          v))
    else:
        m, v, var = mu, sp.nsimplify(var1 / n), r"\bar X"
        steps.append(Step(("Central limit theorem: the average is approximately normal." if approx else
                           "The average of independent normals is normal.") + " Mean mu, variance sigma^2/n.",
                          r"\bar X = \frac{S}{n},\ E(\bar X) = \mu,\ \mathrm{Var}(\bar X) = \frac{\sigma^2}{n}",
                          rf"E(\bar X) = {L(mu)},\ \mathrm{{Var}}(\bar X) = \frac{{{L(var1)}}}{{{L(n)}}} = {L(v)}", v))
    sd = sp.sqrt(v)
    return steps + phi_steps(var, m, sd, *event_of(g),
                             desc=f"Standardise with mean {m} and sd sqrt({v}).")


TEMPLATE = MethodTemplate(
    id="dist.clt_sum",
    topic_code="5.4",
    name_en="Sums and averages: sum of normals, central limit theorem",
    name_da="Summer og gennemsnit: sum af normalfordelte, den centrale grænseværdisætning",
    triggers=(
        Trigger(r"\b(central\w* graensevaerdi|central limit|clt)\b", 3.0, "central limit theorem"),
        Trigger(r"\b(summen|sum|samlede|i alt|total)\b.{0,60}\b(uafhaengige|independent)\b|"
                r"\b(uafhaengige|independent)\b.{0,80}\b(summen|sum|samlede|i alt|total)\b", 2.0,
                "a sum of independent variables"),
        Trigger(r"\b(gennemsnit\w*|average)\b.{0,60}\b(uafhaengige|independent|\d+ malinger|\d+ observ)", 1.5,
                "an average of independent observations"),
        Trigger(r"\b[xyz]\s?(~|er)\s?n\s?\(.{0,80}\b[xyz]\s?(~|er)\s?n\s?\(", 2.0, "two named normal variables"),
        Trigger(r"\bnormal", 0.5, "normal distribution mentioned"),
    ),
    recognise=(
        "n independent variables with the same mean and variance are added (or averaged): total weight, total time.",
        "Or: two independent normal variables are combined, X + Y, X - Y, 2X - Y.",
    ),
    method=(
        "Read n and the mean and variance (or sd) of ONE variable.",
        "Sum: mean n mu, variance n sigma^2 (sd sigma sqrt(n)); average: mean mu, variance sigma^2/n.",
        "Normal summands give an exact normal; otherwise the CLT gives an approximation for large n.",
        "Standardise and use Phi.",
    ),
    formulas=(
        Formula("Sum of n i.i.d. variables", r"E(S_n) = n\mu,\ \mathrm{SD}(S_n) = \sigma\sqrt{n}", (PITMAN_3_3,)),
        Formula("Average", r"E(\bar X_n) = \mu,\ \mathrm{SD}(\bar X_n) = \frac{\sigma}{\sqrt{n}}", (PITMAN_3_3,)),
        Formula("Central limit theorem", r"P\left(\frac{S_n - n\mu}{\sigma\sqrt n} \le z\right) \approx \Phi(z)",
                (PITMAN_3_3,), "n large, independent, same distribution"),
        Formula("Sum of independent normals", r"X + Y \sim N(\mu_X + \mu_Y, \sigma_X^2 + \sigma_Y^2)", (PITMAN_5_4,),
                "X, Y independent normal"),
    ),
    traps=(
        "The sd of a sum is sigma sqrt(n), not n sigma (that would be for n copies of the SAME variable, nX).",
        "Var(X - Y) = Var(X) + Var(Y) for independent X, Y.",
        "Sum vs average: the average has sd sigma/sqrt(n).",
        "For integer-valued summands a continuity correction (+-1/2) may be expected.",
        "N(mu, sigma^2): the second parameter is the variance.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_3_3, PITMAN_5_4),
)
