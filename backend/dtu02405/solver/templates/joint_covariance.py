"""Covariance and correlation; Var(aX + bY) = a^2 Var X + b^2 Var Y + 2ab Cov(X, Y) (Pitman 6.4)."""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from .transform_change_of_variable import NUM, Found, X, Y, fmt, num_value, safe_expr

PITMAN_6_4 = Ref("Pitman section 6.4, Covariance and correlation")

_V = {"x": X, "y": Y}
_OPEN, _CLOSE = r"[\[(]", r"[\])]"
_FN = r"(?P<f>Var|var|V|Cov|cov|Corr|corr|Cor|ρ|SD|sd|σ)"
_IS = r"\s*(?:=|er|is|lig med)\s*"


def _givens(text: str) -> dict[str, Found]:
    """Var(X), Var(Y), SD(.), Cov(X,Y), Corr(X,Y), E(X), E(Y), E(XY) as stated with '= number'."""
    out: dict[str, list[Found]] = {}

    def add(key, v, m):
        out.setdefault(key, []).append(Found(v, m.group(0).strip(), m.start()))

    for m in re.finditer(rf"\b(?:Var|var|V)\s*{_OPEN}\s*(?P<v>[XY])\s*{_CLOSE}{_IS}(?P<n>{NUM})", text):
        add(f"Var({m.group('v')})", num_value(m.group("n")), m)
    for m in re.finditer(rf"\bvarians(?:en)?\s+(?:af|for|of)\s+(?P<v>[XY])\s+(?:er|is|=)\s*(?P<n>{NUM})", text, re.IGNORECASE):
        add(f"Var({m.group('v')})", num_value(m.group("n")), m)
    for m in re.finditer(rf"(?:\b(?:SD|sd)\s*{_OPEN}\s*(?P<v>[XY])\s*{_CLOSE}|σ_?\{{?(?P<w>[XY])\}}?){_IS}(?P<n>{NUM})", text):
        add(f"Var({m.group('v') or m.group('w')})", num_value(m.group("n")) ** 2, m)
    for m in re.finditer(rf"\b(?:Cov|cov)\s*{_OPEN}\s*(?:X\s*,\s*Y|Y\s*,\s*X)\s*{_CLOSE}{_IS}(?P<n>{NUM})", text):
        add("Cov", num_value(m.group("n")), m)
    for m in re.finditer(rf"(?:\b(?:Corr|corr|Cor)\s*{_OPEN}\s*(?:X\s*,\s*Y|Y\s*,\s*X)\s*{_CLOSE}|ρ(?:_?\{{?XY\}}?)?){_IS}(?P<n>{NUM})", text):
        add("Corr", num_value(m.group("n")), m)
    for m in re.finditer(rf"\bkorrelation(?:en|skoefficient(?:en)?)?\s+(?:mellem\s+X\s+og\s+Y\s+)?(?:er|=|lig med)\s*(?P<n>{NUM})",
                         text, re.IGNORECASE):
        add("Corr", num_value(m.group("n")), m)
    for m in re.finditer(rf"\bcorrelation(?: coefficient)?\s+(?:between\s+X\s+and\s+Y\s+)?(?:is|=)\s*(?P<n>{NUM})", text, re.IGNORECASE):
        add("Corr", num_value(m.group("n")), m)
    for m in re.finditer(rf"\bE\s*{_OPEN}\s*(?P<v>X\s*\*?\s*Y|XY|X|Y)\s*{_CLOSE}{_IS}(?P<n>{NUM})", text):
        add(f"E({m.group('v').replace(' ', '').replace('*', '')})", num_value(m.group("n")), m)
    for m in re.finditer(r"\b(?:ukorrelerede|uncorrelated|uafh(?:æ|ae)ngige|independent)\b", text, re.IGNORECASE):
        if not re.search(r"\b(?:ikke|not|non)\s*$", text[max(0, m.start() - 8):m.start()], re.IGNORECASE):
            add("Cov", sp.Integer(0), m)
    res = {}
    for k, lst in out.items():
        if len({f.value for f in lst}) == 1:
            res[k] = lst[0]
        else:
            res[k] = None  # contradictory readings
    return res


def _target(text: str):
    """The Var/Cov/Corr/SD(...) that is asked, i.e. not followed by '= number'."""
    found = []
    for m in re.finditer(rf"(?<![A-Za-z]){_FN}\s*{_OPEN}(?P<a>[^()\[\]]+){_CLOSE}", text):
        if re.match(rf"{_IS}{NUM}", text[m.end():]):
            continue
        f = {"var": "var", "v": "var", "cov": "cov", "corr": "corr", "cor": "corr", "ρ": "corr", "sd": "sd",
             "σ": "sd"}[m.group("f").lower()]
        args = [a for a in m.group("a").split(",")] if f in ("cov", "corr") else [m.group("a")]
        exprs = [safe_expr(a, _V) for a in args]
        if any(e is None for e in exprs) or (f in ("cov", "corr") and len(exprs) != 2):
            continue
        if not all(sp.Poly(e, X, Y).total_degree() <= 1 for e in exprs) or not all(e.free_symbols for e in exprs):
            continue
        found.append((f, exprs, m.group(0)))
    keys = {(f, tuple(e)) for f, e, _ in found}
    return found[0] if len(keys) == 1 else None


def _cov_parts(g: dict[str, Given]):
    """(VarX, VarY, Cov) as SymPy values with a list of preparatory steps, or None if missing."""
    steps = []
    vx, vy = (g[k].value if k in g else None for k in ("Var(X)", "Var(Y)"))
    cov = g["Cov"].value if "Cov" in g else None
    if cov is None and "Corr" in g and vx is not None and vy is not None:
        cov = sp.nsimplify(g["Corr"].value * sp.sqrt(vx * vy))
        steps.append(Step("Covariance from the correlation.", r"Cov(X,Y) = \rho\,\sigma_X\sigma_Y",
                          rf"Cov(X,Y) = {fmt(g['Corr'].value)}\sqrt{{{fmt(vx)}\cdot{fmt(vy)}}} = {fmt(cov)}"))
    if cov is None and all(k in g for k in ("E(XY)", "E(X)", "E(Y)")):
        exy, ex_, ey = g["E(XY)"].value, g["E(X)"].value, g["E(Y)"].value
        cov = sp.nsimplify(exy - ex_ * ey)
        steps.append(Step("Covariance from the moments.", r"Cov(X,Y) = E(XY) - E(X)E(Y)",
                          rf"Cov(X,Y) = {fmt(exy)} - {fmt(ex_)}\cdot{fmt(ey)} = {fmt(cov)}"))
    return vx, vy, cov, steps


def _u(e: sp.Expr) -> str:
    return sp.latex(e.subs({X: sp.Symbol("X"), Y: sp.Symbol("Y")}, simultaneous=True))


def _coef(e: sp.Expr) -> tuple[sp.Expr, sp.Expr]:
    p = sp.Poly(e, X, Y)
    return p.coeff_monomial(X), p.coeff_monomial(Y)


def _bilinear(e1, e2, vx, vy, cov):
    a1, b1 = _coef(e1)
    a2, b2 = _coef(e2)
    need = {"Var(X)": a1 * a2 != 0, "Var(Y)": b1 * b2 != 0, "Cov": a1 * b2 + a2 * b1 != 0}
    missing = [k for k, n in need.items() if n and {"Var(X)": vx, "Var(Y)": vy, "Cov": cov}[k] is None]
    if missing:
        return None, missing
    val = (a1 * a2 * (vx or 0)) + (b1 * b2 * (vy or 0)) + (a1 * b2 + a2 * b1) * (cov or 0)
    return sp.nsimplify(val), (a1, b1, a2, b2)


def extract(text: str) -> Extraction:
    ex = Extraction(asked=r"Var(aX + bY)", asked_meaning="variance / covariance / correlation of linear combinations")
    found = _givens(text)
    bad = [k for k, v in found.items() if v is None]
    tgt = _target(text)
    labels = {"Var(X)": "variance of X", "Var(Y)": "variance of Y", "Cov": "covariance of X and Y",
              "Corr": "correlation of X and Y", "E(X)": "mean of X", "E(Y)": "mean of Y", "E(XY)": "mean of XY"}
    ex.givens = [Given(k, v.value, labels[k], v.quote) for k, v in found.items() if v is not None]
    if bad:
        ex.notes.append(f"Contradictory values found for {', '.join(bad)}; read them from the text.")
    if tgt is None:
        ex.notes.append("Could not find the asked quantity: write it as Var(aX + bY), Cov(aX + bY, cX + dY) or Corr(X, Y).")
    if bad or tgt is None:
        return ex
    f, exprs, q = tgt
    ex.givens.append(Given("target", None, f, q, Origin.METHOD_TEMPLATE))
    ex.asked = q
    g = {x.symbol: x for x in ex.givens}
    vx, vy, cov, _ = _cov_parts(g)
    e1, e2 = (exprs[0], exprs[0]) if f in ("var", "sd") else exprs
    val, info = _bilinear(e1, e2, vx, vy, cov)
    if val is None:
        ex.notes.append(f"Missing {', '.join(info)} for the asked quantity; read it from the text "
                        "(if X and Y are independent, Cov(X, Y) = 0).")
        return ex
    if f == "corr":
        v1, _ = _bilinear(e1, e1, vx, vy, cov)
        v2, _ = _bilinear(e2, e2, vx, vy, cov)
        if v1 is None or v2 is None or v1 <= 0 or v2 <= 0:
            ex.notes.append("Need both variances to compute a correlation.")
            return ex
    if f in ("var", "sd") and val < 0:
        ex.notes.append("The numbers give a negative variance; they were probably misread.")
        return ex
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    f = g["target"].meaning
    _, exprs, q = _target(g["target"].quote)
    vx, vy, cov, steps = _cov_parts(g)
    e1, e2 = (exprs[0], exprs[0]) if f in ("var", "sd") else exprs
    val, (a1, b1, a2, b2) = _bilinear(e1, e2, vx, vy, cov)
    sv = {"Var(X)": vx, "Var(Y)": vy, "Cov": cov}
    s = lambda k: fmt(sv[k]) if sv[k] is not None else "0"  # noqa: E731
    if f in ("var", "sd"):
        steps.append(Step("Variance of a linear combination (constants drop out).",
                          r"Var(aX + bY + c) = a^2 Var(X) + b^2 Var(Y) + 2ab\,Cov(X,Y)",
                          rf"Var({_u(e1)}) = ({fmt(a1)})^2\cdot {s('Var(X)')} + ({fmt(b1)})^2\cdot {s('Var(Y)')} "
                          rf"+ 2\cdot({fmt(a1)})({fmt(b1)})\cdot {s('Cov')} = {fmt(val)}", val if f == "var" else None))
        if f == "sd":
            r = sp.sqrt(val)
            steps.append(Step("Standard deviation.", r"SD = \sqrt{Var}", rf"SD({_u(e1)}) = \sqrt{{{fmt(val)}}} = {fmt(r)}", r))
        return steps
    steps.append(Step("Covariance is bilinear.",
                      r"Cov(aX+bY, cX+dY) = ac\,Var(X) + bd\,Var(Y) + (ad+bc)\,Cov(X,Y)",
                      rf"Cov({_u(e1)}, {_u(e2)}) = ({fmt(a1 * a2)})\cdot {s('Var(X)')} + ({fmt(b1 * b2)})\cdot {s('Var(Y)')}"
                      rf" + ({fmt(a1 * b2 + a2 * b1)})\cdot {s('Cov')} = {fmt(val)}", val if f == "cov" else None))
    if f == "corr":
        v1, _ = _bilinear(e1, e1, vx, vy, cov)
        v2, _ = _bilinear(e2, e2, vx, vy, cov)
        r = sp.nsimplify(sp.simplify(val / sp.sqrt(v1 * v2)))
        steps.append(Step("Divide by the standard deviations.", r"Corr(U,V) = \frac{Cov(U,V)}{\sqrt{Var(U)\,Var(V)}}",
                          rf"Corr = \frac{{{fmt(val)}}}{{\sqrt{{{fmt(v1)}\cdot{fmt(v2)}}}}} = {fmt(r)}", r))
    return steps


TEMPLATE = MethodTemplate(
    id="joint.covariance",
    topic_code="6.4",
    name_en="Covariance, correlation and variance of sums",
    name_da="Kovarians, korrelation og varians af summer",
    triggers=(
        Trigger(r"\b(kovarians\w*|covariance|cov ?[(\[])", 3.0, "covariance"),
        Trigger(r"\b(korrelation\w*|correlation|corr ?[(\[]|ukorrelerede|uncorrelated)|ρ", 2.5, "correlation"),
        Trigger(r"\bvar ?[(\[] ?-?\d*\.?\d* ?\*? ?[xy] ?[+-]", 2.0, "variance of a sum / difference"),
        Trigger(r"\b(varians\w*|variance|var ?[(\[])", 0.5, "mentions variance"),
    ),
    recognise=(
        "Variances and a covariance (or correlation) of two variables are given.",
        "Asked: the variance of a linear combination, a covariance of combinations, or a correlation.",
    ),
    method=(
        "Write every given as Var(X), Var(Y), Cov(X, Y); convert a correlation by Cov = rho sigma_X sigma_Y, "
        "or use Cov = E(XY) - E(X)E(Y).",
        "Expand by bilinearity: Var(aX + bY) = a^2 Var X + b^2 Var Y + 2ab Cov(X, Y); constants drop out.",
        "Correlation: divide the covariance by the product of the standard deviations; check -1 <= rho <= 1.",
    ),
    formulas=(
        Formula("Covariance", r"Cov(X,Y) = E[(X-\mu_X)(Y-\mu_Y)] = E(XY) - E(X)E(Y)", (PITMAN_6_4,)),
        Formula("Variance of a sum", r"Var(aX+bY) = a^2Var(X) + b^2Var(Y) + 2ab\,Cov(X,Y)", (PITMAN_6_4,)),
        Formula("Bilinearity", r"Cov(aX+bY, cX+dY) = ac\,Var X + bd\,Var Y + (ad+bc)\,Cov(X,Y)", (PITMAN_6_4,)),
        Formula("Correlation", r"\rho = Corr(X,Y) = \frac{Cov(X,Y)}{SD(X)\,SD(Y)},\quad -1\le\rho\le1", (PITMAN_6_4,)),
        Formula("Sum of n variables", r"Var\Big(\sum_i X_i\Big) = \sum_i Var(X_i) + 2\sum_{i<j} Cov(X_i,X_j)", (PITMAN_6_4,)),
    ),
    traps=(
        "Var(X - Y) = Var X + Var Y - 2 Cov(X, Y): the variances still add.",
        "Coefficients are squared in the variance: Var(2X) = 4 Var X.",
        "Uncorrelated does not imply independent (it does for jointly normal variables).",
        "Correlation uses standard deviations, not variances.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_6_4,),
)
