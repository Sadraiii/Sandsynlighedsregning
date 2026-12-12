"""E(Y) = E(E(Y|X)) and Var(Y) = E(Var(Y|X)) + Var(E(Y|X)) (Pitman 6.2-6.3)."""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from .transform_change_of_variable import (EXPR_STOP, NUM, X, fmt, num_value, parse_exponential, parse_poisson,
                                           parse_uniform, safe_expr)

PITMAN_6_2 = Ref("Pitman section 6.2, Conditional expectation")
PITMAN_6_3 = Ref("Pitman section 6.3, Conditional variance")

_O, _C = r"[\[(]", r"[\])]"
_BAR = r"(?:\||∣)"
_IS = r"\s*(?:=|er|is|lig med)\s*"


def _cond_formulas(text: str):
    """{'E': (expr, quote), 'Var': (expr, quote)}, conditioned variable letter and target letter."""
    out, letters = {}, set()
    for m in re.finditer(rf"\b(?P<f>E|Var|V)\s*{_O}\s*(?P<y>[A-Z])\s*{_BAR}\s*(?P<x>[A-Z])(?:\s*=\s*(?P<lx>[a-z]))?\s*{_C}"
                         rf"\s*=\s*(?P<e>.+?){EXPR_STOP}", text):
        var = m.group("x").lower()
        names = {var: X}
        if m.group("lx"):
            names[m.group("lx")] = X
        e = safe_expr(m.group("e"), names)
        if e is None:
            continue
        key = "E" if m.group("f") == "E" else "Var"
        if key in out and out[key][0] != e:
            return None, None
        out[key] = (e, m.group(0).strip())
        letters.add((m.group("y"), m.group("x")))
    if len(letters) != 1:
        return None, None
    return out, letters.pop()


def _x_law(text: str, xl: str):
    """('dist', Dist) for one readable distribution, else ('moments', {E, Var}) from 'E(X) = ..', 'Var(X) = ..'."""
    dists = parse_uniform(text) + parse_exponential(text) + parse_poisson(text)
    if len(dists) == 1:
        return "dist", dists[0]
    mom = {}
    for m in re.finditer(rf"\b(?P<f>E|Var|V|SD)\s*{_O}\s*{xl}\s*{_C}{_IS}(?P<n>{NUM})", text):
        f = {"V": "Var"}.get(m.group("f"), m.group("f"))
        v = num_value(m.group("n"))
        if f == "SD":
            f, v = "Var", v**2
        if f in mom and mom[f][0] != v:
            return None, None
        mom[f] = (v, m.group(0).strip())
    return ("moments", mom) if mom else (None, None)


def _target(text: str, yl: str):
    for m in re.finditer(rf"\b(?P<f>E|Var|V|SD)\s*{_O}\s*{yl}\s*{_C}", text):
        if not re.match(rf"{_IS}{NUM}", text[m.end():]):
            return {"V": "Var"}.get(m.group("f"), m.group("f")), m.group(0)
    m = re.search(rf"\b(?:middelv(?:æ|ae)rdi(?:en)?|forventede v(?:æ|ae)rdi|forventningen|expected value|expectation|mean)\s+(?:af|of|for)\s+{yl}\b",
                  text, re.IGNORECASE)
    if m:
        return "E", m.group(0)
    m = re.search(rf"\b(?:varians(?:en)?|variance)\s+(?:af|of|for)\s+{yl}\b", text, re.IGNORECASE)
    if m:
        return "Var", m.group(0)
    return None


def _expect(h: sp.Expr, g: dict[str, Given]) -> sp.Expr | None:
    """E(h(X)) from the law of X; None if not computable from what was given."""
    law = g["law"].meaning
    if law == "uniform":
        a, b = g["a"].value, g["b"].value
        return sp.nsimplify(sp.integrate(h, (X, a, b)) / (b - a))
    if law == "exponential":
        lam = g["lambda"].value
        return sp.nsimplify(sp.integrate(h * lam * sp.exp(-lam * X), (X, 0, sp.oo)))
    if law == "poisson":
        mu = g["mu"].value
        k = sp.Symbol("k", integer=True, nonnegative=True)
        return sp.nsimplify(sp.simplify(sp.summation(h.subs(X, k) * sp.exp(-mu) * mu**k / sp.factorial(k), (k, 0, sp.oo))))
    if not h.is_polynomial(X) or sp.degree(h, X) > 2 or "E(X)" not in g:
        return None
    m1 = g["E(X)"].value
    p = sp.Poly(h, X)
    if p.degree() == 2 and "Var(X)" not in g:
        return None
    m2 = (g["Var(X)"].value + m1**2) if "Var(X)" in g else None
    return sp.nsimplify(p.coeff_monomial(1) + p.coeff_monomial(X) * m1 + (p.coeff_monomial(X**2) * m2 if m2 is not None else 0))


def _var(h: sp.Expr, g: dict[str, Given]) -> sp.Expr | None:
    e1 = _expect(h, g)
    e2 = _expect(sp.expand(h**2), g)
    if e1 is None or e2 is None:
        if g["law"].meaning == "moments" and h.is_polynomial(X) and sp.degree(h, X) <= 1 and "Var(X)" in g:
            return sp.nsimplify(sp.Poly(h, X).coeff_monomial(X) ** 2 * g["Var(X)"].value)
        return None
    return sp.nsimplify(e2 - e1**2)


def _law_text(g: dict[str, Given]) -> str:
    law = g["law"].meaning
    if law == "uniform":
        return rf"X \sim \text{{uniform}}({fmt(g['a'].value)}, {fmt(g['b'].value)})"
    if law == "exponential":
        return rf"X \sim \text{{exponential}}({fmt(g['lambda'].value)})"
    if law == "poisson":
        return rf"X \sim \text{{Poisson}}({fmt(g['mu'].value)})"
    parts = [rf"E(X) = {fmt(g['E(X)'].value)}"] + ([rf"Var(X) = {fmt(g['Var(X)'].value)}"] if "Var(X)" in g else [])
    return ",\\ ".join(parts)


def extract(text: str) -> Extraction:
    ex = Extraction(asked="E(Y)", asked_meaning="unconditional mean / variance of Y from conditional ones")
    forms, letters = _cond_formulas(text)
    if not forms:
        ex.notes.append("Could not read E(Y | X) = ... as a formula in X. If the conditional distribution is given "
                        "in words (e.g. 'given X = x, Y is binomial(x, p)'), write E(Y|X) and Var(Y|X) from it first.")
        return ex
    yl, xl = letters
    kind, law = _x_law(text, xl)
    tgt = _target(text, yl)
    if "E" in forms:
        ex.givens.append(Given("E(Y|X)", forms["E"][0], f"conditional mean of {yl} given {xl}", forms["E"][1]))
    if "Var" in forms:
        ex.givens.append(Given("Var(Y|X)", forms["Var"][0], f"conditional variance of {yl} given {xl}", forms["Var"][1]))
    if kind == "dist":
        ex.givens.append(Given("law", None, law.kind, law.quote, Origin.METHOD_TEMPLATE))
        for k, v in law.params.items():
            ex.givens.append(Given(k, v, f"parameter {k} of the distribution of {xl}", law.quote))
    elif kind == "moments":
        ex.givens.append(Given("law", None, "moments", next(iter(law.values()))[1], Origin.METHOD_TEMPLATE))
        for k, (v, q) in law.items():
            ex.givens.append(Given(f"{k}(X)", v, f"{'mean' if k == 'E' else 'variance'} of {xl}", q))
    else:
        ex.notes.append(f"Could not read the distribution (or E, Var) of {xl}.")
    if tgt is None:
        ex.notes.append(f"Could not find what is asked: E({yl}), Var({yl}) or SD({yl}).")
    if kind is None or tgt is None:
        return ex
    what, q = tgt
    ex.givens.append(Given("target", None, what, q, Origin.METHOD_TEMPLATE))
    ex.asked = f"{what}({yl})"
    g = {x.symbol: x for x in ex.givens}
    if "E(Y|X)" not in g:
        ex.notes.append(f"E({yl}|{xl}) is needed; read it from the text.")
        return ex
    if _expect(g["E(Y|X)"].value, g) is None:
        ex.notes.append(f"Need more moments of {xl} to average E({yl}|{xl}).")
        return ex
    if what in ("Var", "SD"):
        if "Var(Y|X)" not in g:
            ex.notes.append(f"Var({yl}|{xl}) is needed for the variance formula; read it from the text.")
            return ex
        if _expect(g["Var(Y|X)"].value, g) is None or _var(g["E(Y|X)"].value, g) is None:
            ex.notes.append(f"Need more moments of {xl} for the conditional variance formula.")
            return ex
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    what = g["target"].meaning
    h = g["E(Y|X)"].value
    steps = [Step("Distribution of the conditioning variable.", r"X", _law_text(g), origin=Origin.METHOD_TEMPLATE)]
    ey = _expect(h, g)
    steps.append(Step("Average the conditional mean over X (rule of average conditional expectations).",
                      r"E(Y) = E\big(E(Y\mid X)\big)", rf"E(Y) = E\left({fmt(h)}\right) = {fmt(ey)}",
                      ey if what == "E" else None))
    if what == "E":
        return steps
    v = g["Var(Y|X)"].value
    ev, vh = _expect(v, g), _var(h, g)
    var = sp.nsimplify(ev + vh)
    steps += [Step("Mean of the conditional variance.", r"E\big(Var(Y\mid X)\big)", rf"E\left({fmt(v)}\right) = {fmt(ev)}"),
              Step("Variance of the conditional mean.", r"Var\big(E(Y\mid X)\big)", rf"Var\left({fmt(h)}\right) = {fmt(vh)}"),
              Step("Conditional variance formula.", r"Var(Y) = E\big(Var(Y\mid X)\big) + Var\big(E(Y\mid X)\big)",
                   rf"Var(Y) = {fmt(ev)} + {fmt(vh)} = {fmt(var)}", var if what == "Var" else None)]
    if what == "SD":
        sd = sp.sqrt(var)
        steps.append(Step("Standard deviation.", r"SD(Y) = \sqrt{Var(Y)}", rf"SD(Y) = {fmt(sd)}", sd))
    return steps


TEMPLATE = MethodTemplate(
    id="joint.conditional_expectation",
    topic_code="6.2",
    name_en="Conditional expectation and the conditional variance formula",
    name_da="Betinget middelværdi og formlen for betinget varians",
    triggers=(
        Trigger(r"\b(betinget middelvaerdi|betingede middelvaerdi|conditional expectation|conditional mean)\b", 3.0, "conditional expectation"),
        Trigger(r"\b(betinget varians|betingede varians|conditional variance)\b", 3.0, "conditional variance"),
        Trigger(r"\be ?[(\[] ?[a-z] ?[|∣] ?[a-z]", 2.5, "E(Y | X) appears"),
        Trigger(r"\bvar ?[(\[] ?[a-z] ?[|∣] ?[a-z]", 2.5, "Var(Y | X) appears"),
        Trigger(r"\b(givet|given) [a-z] ?= ?[a-z]\b", 1.0, "'given X = x' wording"),
        Trigger(r"\b(tilfaeldigt antal|random number of|random sum|stokastisk sum)\b", 1.5, "random sum"),
    ),
    recognise=(
        "Y is described in two stages: first X is drawn, then Y given X = x has a known distribution.",
        "Asked: the unconditional mean or variance of Y (or of a random sum).",
    ),
    method=(
        "Write E(Y | X) and Var(Y | X) as functions of X from the stage-two distribution.",
        "Average: E(Y) = E(E(Y | X)) using the distribution of X.",
        "Variance: Var(Y) = E(Var(Y | X)) + Var(E(Y | X)); both pieces only need moments of X.",
        "Random sum S = X_1 + ... + X_N: E(S) = E(N) mu, Var(S) = E(N) sigma^2 + Var(N) mu^2.",
    ),
    formulas=(
        Formula("Rule of average conditional expectations", r"E(Y) = E\big(E(Y\mid X)\big) = \sum_x E(Y\mid X=x)P(X=x)", (PITMAN_6_2,)),
        Formula("Conditional variance formula", r"Var(Y) = E\big(Var(Y\mid X)\big) + Var\big(E(Y\mid X)\big)", (PITMAN_6_3,)),
        Formula("Random sum", r"E(S) = E(N)\mu,\qquad Var(S) = E(N)\sigma^2 + Var(N)\mu^2", (PITMAN_6_3,),
                "N independent of the i.i.d. X_i with mean mu, variance sigma^2"),
        Formula("Second moment", r"E(X^2) = Var(X) + (EX)^2", (PITMAN_6_3,)),
    ),
    traps=(
        "Dropping a term of the variance formula: Var(Y) is not just E(Var(Y | X)).",
        "E(Y | X) is a random variable (a function of X), E(Y | X = x) is a number.",
        "E(X^2) is not (EX)^2: add Var(X).",
        "Random sum: Var(S) is not Var(N) Var(X).",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_6_2, PITMAN_6_3),
)
