"""P(a < X <= b) = F(b) - F(a), quantiles and the median from a cdf (Pitman 4.5)."""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from .transform_change_of_variable import (EXPR_STOP, NUM, REL, X, fmt, num_value, parse_exponential,
                                           parse_support_1d, parse_uniform, rel_norm, safe_expr)

PITMAN_4_5 = Ref("Pitman section 4.5, Cumulative distribution functions")


def _cdf_from_text(text: str) -> tuple[list[Given], list[str]]:
    """Givens describing F: explicit 'F(x) = ... for a <= x <= b', or a uniform / exponential phrase."""
    found = []
    for m in re.finditer(rf"\bF(?:_?\{{?X\}}?)?\s*\(\s*x\s*\)\s*=\s*(?P<e>.+?){EXPR_STOP}", text):
        expr = safe_expr(m.group("e"), {"x": X})
        sup = parse_support_1d(text[m.end():m.end() + 60])
        if expr is not None and sup is not None and expr.has(X):
            a, b, q = sup
            found.append([Given("F(x)", expr, "cdf of X on its support", m.group(0).strip()),
                          Given("a", a, "left end of the support (F = 0 below)", q),
                          Given("b", b, "right end of the support (F = 1 above)", q)])
    if found:
        return (found[0], []) if len(found) == 1 else ([], ["Several formulas F(x) = ... found."])
    dists = parse_uniform(text) + parse_exponential(text)
    if len(dists) != 1:
        return [], ["Could not read the cdf: give it as F(x) = ... with its support (e.g. 'for 0 <= x <= 1'), "
                    "or read the distribution of X from the text."]
    d = dists[0]
    if d.kind == "uniform":
        a, b = d.params["a"], d.params["b"]
        return [Given("F(x)", (X - a) / (b - a), "uniform cdf (x - a)/(b - a)", d.quote),
                Given("a", a, "left end of the support", d.quote), Given("b", b, "right end of the support", d.quote)], []
    lam = d.params["lambda"]
    return [Given("F(x)", 1 - sp.exp(-lam * X), "exponential cdf 1 - e^{-lambda x}", d.quote),
            Given("a", sp.Integer(0), "support starts at 0", d.quote), Given("b", sp.oo, "support unbounded", d.quote)], []


def _F(g: dict[str, Given], t: sp.Expr) -> sp.Expr:
    a, b, F = g["a"].value, g["b"].value, g["F(x)"].value
    if t <= a:
        return sp.Integer(0)
    if b != sp.oo and t >= b:
        return sp.Integer(1)
    return sp.nsimplify(sp.simplify(F.subs(X, t)))


def _quantile(g: dict[str, Given], p: sp.Expr) -> sp.Expr | None:
    a, b, F = g["a"].value, g["b"].value, g["F(x)"].value
    try:
        sol = sp.solveset(sp.Eq(F, p), X, sp.Interval(a, b))
    except Exception:  # noqa: BLE001
        return None
    if isinstance(sol, sp.FiniteSet) and len(sol) == 1:
        return sp.simplify(next(iter(sol)))
    return None


def _target(text: str) -> tuple[list[Given], str | None, str | None]:
    n = text
    m = re.search(rf"P\s*\(\s*(?P<a>{NUM})\s*(?P<r1><=|≤|<)\s*X\s*(?P<r2><=|≤|<)\s*(?P<b>{NUM})\s*\)", n)
    if m:
        q = m.group(0)
        return [Given("lo", num_value(m.group("a")), "lower end of the event", q),
                Given("hi", num_value(m.group("b")), "upper end of the event", q)], "interval", r"P(a < X \le b)"
    m = re.search(rf"P\s*\(\s*X\s*(?P<r>{REL})\s*(?P<c>{NUM})\s*\)", n)
    if m:
        r = rel_norm(m.group("r"))
        kind = "le" if r.startswith("<") else "gt"
        return [Given("c", num_value(m.group("c")), "threshold of the event", m.group(0))], kind, rf"P(X {r} c)"
    m = re.search(r"\bmedian\w*\b", text, re.IGNORECASE)
    if m:
        return [Given("p", sp.Rational(1, 2), "the median is the 1/2 quantile", m.group(0))], "quantile", r"x_{0.5}"
    m = re.search(rf"(?P<p>{NUM})\s*(?P<pc>%|procent)?\s*-?\s*(?:fraktil|kvantil|quantile|percentil)\w*", text, re.IGNORECASE)
    if m:
        p = num_value(m.group("p")) / (100 if m.group("pc") else 1)
        if 0 < p < 1:
            return [Given("p", p, "probability level of the quantile", m.group(0))], "quantile", r"x_p"
    return [], None, None


def extract(text: str) -> Extraction:
    ex = Extraction(asked=r"P(a < X \le b)", asked_meaning="a probability or quantile read from the cdf F")
    fg, notes = _cdf_from_text(text)
    tg, kind, asked = _target(text)
    ex.notes += notes
    if kind is None:
        ex.notes.append("Could not find what is asked: write it as P(a < X <= b), P(X > c), 'median' or "
                        "'p-quantile' (fraktil).")
    if not fg or kind is None:
        ex.givens = fg + tg
        return ex
    ex.givens = fg + tg + [Given("kind", None, kind, tg[0].quote, Origin.METHOD_TEMPLATE)]
    ex.asked = asked
    g = {x.symbol: x for x in ex.givens}
    F, a, b = g["F(x)"].value, g["a"].value, g["b"].value
    ok_ends = sp.simplify(F.subs(X, a)) == 0 and (sp.simplify(sp.limit(F, X, b)) == 1)
    if not ok_ends:
        ex.notes.append("F read from the text is not 0 at the left end and 1 at the right end of the support; "
                        "check the formula and support before using it.")
        return ex
    if kind == "quantile":
        ex.asked_meaning = "the quantile x_p with F(x_p) = p"
        if _quantile(g, g["p"].value) is None:
            ex.notes.append("F(x) = p has no unique solution on the support; solve it by hand.")
            return ex
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    kind = g["kind"].meaning
    F, a, b = g["F(x)"].value, g["a"].value, g["b"].value
    steps = [Step("The cdf (0 left of the support, 1 right of it).", r"F(x) = P(X \le x)",
                  rf"F(x) = {fmt(F)},\quad {fmt(a)} \le x \le {fmt(b)}")]
    if kind == "interval":
        lo, hi = g["lo"].value, g["hi"].value
        Fa, Fb = _F(g, lo), _F(g, hi)
        r = sp.nsimplify(Fb - Fa)
        steps += [Step("Evaluate F at both ends.", r"F(b),\ F(a)", rf"F({fmt(hi)}) = {fmt(Fb)},\ F({fmt(lo)}) = {fmt(Fa)}"),
                  Step("Difference of the cdf.", r"P(a < X \le b) = F(b) - F(a)",
                       rf"P({fmt(lo)} < X \le {fmt(hi)}) = {fmt(Fb)} - \left({fmt(Fa)}\right) = {fmt(r)}", r)]
    elif kind in ("le", "gt"):
        c = g["c"].value
        Fc = _F(g, c)
        if kind == "le":
            steps.append(Step("Read off the cdf.", r"P(X \le c) = F(c)", rf"P(X \le {fmt(c)}) = {fmt(Fc)}", Fc))
        else:
            r = sp.nsimplify(1 - Fc)
            steps.append(Step("Complement of the cdf.", r"P(X > c) = 1 - F(c)",
                              rf"P(X > {fmt(c)}) = 1 - \left({fmt(Fc)}\right) = {fmt(r)}", r))
    else:
        p = g["p"].value
        q = _quantile(g, p)
        steps += [Step("Set the cdf equal to p.", r"F(x_p) = p", rf"{fmt(F)} = {fmt(p)}"),
                  Step("Solve on the support.", r"x_p = F^{-1}(p)", rf"x_{{{fmt(p)}}} = {fmt(q)}", q)]
    return steps


TEMPLATE = MethodTemplate(
    id="dist.cdf_method",
    topic_code="4.5",
    name_en="Cdf: interval probabilities, median and quantiles",
    name_da="Fordelingsfunktion: intervalsandsynligheder, median og fraktiler",
    triggers=(
        Trigger(r"\b(fordelingsfunktion\w*|cumulative distribution|cdf|kumulativ\w*)\b", 2.5, "mentions the cdf"),
        Trigger(r"\bf ?\( ?x ?\) ?= ?", 0.5, "a function F(x) = ... is given"),
        Trigger(r"\b(median\w*|fraktil\w*|kvantil\w*|quantile|percentil\w*|kvartil\w*)\b", 2.0, "asks for a median or quantile"),
        Trigger(r"p ?\( ?-?\d+([.,]\d+)? ?<=? ?x ?<=? ?-?\d", 1.0, "asks P(a < X <= b)"),
    ),
    recognise=(
        "The distribution is given by its cdf F(x) = P(X <= x), or is a standard one with a closed-form cdf.",
        "The question asks for P(a < X <= b), P(X > c), the median or a quantile.",
    ),
    method=(
        "Write F on the whole line: 0 left of the support, the formula on it, 1 right of it.",
        "Interval probability: P(a < X <= b) = F(b) - F(a); tail: P(X > c) = 1 - F(c).",
        "Quantile x_p: solve F(x_p) = p on the support (median: p = 1/2).",
        "If only a density is given, first integrate it to get F, or integrate the density over the interval.",
    ),
    formulas=(
        Formula("Interval from cdf", r"P(a < X \le b) = F(b) - F(a)", (PITMAN_4_5,)),
        Formula("Tail", r"P(X > x) = 1 - F(x)", (PITMAN_4_5,)),
        Formula("Density and cdf", r"F(x) = \int_{-\infty}^{x} f(t)\,dt,\qquad f(x) = F'(x)", (PITMAN_4_5,)),
        Formula("Quantile / median", r"F(x_p) = p,\qquad F(m) = \tfrac12", (PITMAN_4_5,), "F continuous and strictly increasing at x_p"),
    ),
    traps=(
        "Evaluating the formula for F outside its support (F is 0 below and 1 above, not the formula's value).",
        "For a continuous X, < and <= give the same probability; for a discrete X they do not.",
        "Exponential: the parameter is a rate lambda (mean 1/lambda), F(x) = 1 - e^{-lambda x}.",
        "Median of a skewed distribution is not the mean (exponential: median ln 2 / lambda).",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_4_5,),
)
