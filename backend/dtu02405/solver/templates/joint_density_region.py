"""Joint density f(x, y): normalising constant, marginals, P((X, Y) in a region), independence (Pitman 5.1-5.2)."""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from .transform_change_of_variable import EXPR_STOP, LE, LT, NUM_DOT, REL, X, Y, fmt, num_value, rel_norm, safe_expr

PITMAN_5_1 = Ref("Pitman section 5.1, Uniform distributions in two dimensions")
PITMAN_5_2 = Ref("Pitman section 5.2, Densities")

_V = {"x": X, "y": Y}
_B = rf"(?:{LE}|{LT})"
_END = rf"(?:{NUM_DOT}|∞|oo)"


def _end(s: str) -> sp.Expr:
    return sp.oo if s in ("∞", "oo") else num_value(s)


def _support(window: str):
    """('chain', lo, u, v, hi, quote) for lo < u < v < hi, or ('rect', {x: (a, b), y: (c, d)}, quote)."""
    m = re.search(rf"(?P<lo>{NUM_DOT})\s*{_B}\s*(?P<u>[xy])\s*{_B}\s*(?P<v>[xy])\s*{_B}\s*(?P<hi>{_END})", window)
    if m and m.group("u") != m.group("v"):
        return ("chain", num_value(m.group("lo")), _V[m.group("u")], _V[m.group("v")], _end(m.group("hi")), m.group(0))
    m = re.search(rf"\bx\s*,\s*y\s*(?:>=|≥|>)\s*(?P<a>{NUM_DOT})", window)
    if m:
        a = num_value(m.group("a"))
        return ("rect", {X: (a, sp.oo), Y: (a, sp.oo)}, m.group(0))
    lims, quotes = {}, []
    for name, sym in _V.items():
        ms = [mm for mm in re.finditer(rf"(?P<a>{NUM_DOT})\s*{_B}\s*\b{name}\b\s*{_B}\s*(?P<b>{_END})", window)]
        mg = [mm for mm in re.finditer(rf"\b{name}\b\s*(?:>=|≥|>)\s*(?P<a>{NUM_DOT})", window)]
        if len(ms) == 1:
            lims[sym] = (num_value(ms[0].group("a")), _end(ms[0].group("b")))
            quotes.append(ms[0])
        elif not ms and len(mg) == 1:
            lims[sym] = (num_value(mg[0].group("a")), sp.oo)
            quotes.append(mg[0])
        else:
            return None
    a, b = min(q.start() for q in quotes), max(q.end() for q in quotes)
    if b - a > 60:
        return None
    return ("rect", lims, window[a:b])


def _limits(sup, inner: sp.Symbol):
    """Integration tuples (inner first) for the support, integrating ``inner`` first."""
    outer = Y if inner == X else X
    if sup[0] == "rect":
        return [(inner, *sup[1][inner]), (outer, *sup[1][outer])]
    _, lo, u, v, hi, _q = sup
    if inner == v:      # lo < u < v < hi: v from u to hi, then u from lo to hi
        return [(v, u, hi), (u, lo, hi)]
    return [(u, lo, v), (v, lo, hi)]


def _target(text: str):
    for m in re.finditer(rf"P\s*\(\s*(?P<l>[^()<>≤≥=]+?)\s*(?P<r>{REL})\s*(?P<rr>[^()<>≤≥=]+?)\s*\)", text):
        lhs, rhs = safe_expr(m.group("l"), _V), safe_expr(m.group("rr"), _V)
        if lhs is not None and rhs is not None and (lhs - rhs).free_symbols:
            return "P", (lhs, rel_norm(m.group("r")), rhs), m.group(0)
    m = re.search(r"marginal\w*\s+(?:t(?:æ|ae)thed\w*|density|densitet\w*|fordeling\w*)\s+(?:for|af|of|til)\s+(?P<v>[XY])\b",
                  text, re.IGNORECASE) or re.search(r"\bf_\{?(?P<v>[XY])\}?\s*\(\s*[xy]\s*\)(?!\s*=)", text)
    if m:
        return "marginal", m.group("v").lower(), m.group(0)
    m = re.search(r"\b(?i:er|are)\s+X\s+(?i:og|and)\s+Y\s+(?:\w+\s+)?(?i:uafh(?:æ|ae)ngige|independent)", text)
    if m:
        return "indep", None, m.group(0)
    return None


def _upper(e):
    return e.subs({X: sp.Symbol("X"), Y: sp.Symbol("Y")}, simultaneous=True)


def _cond(ev):
    lhs, r, rhs = ev
    return {"<": sp.StrictLessThan, "<=": sp.LessThan, ">": sp.StrictGreaterThan, ">=": sp.GreaterThan}[r](lhs, rhs)


def _integrate(expr, lims):
    return sp.simplify(sp.integrate(expr, *lims))


def _clean(v) -> bool:
    return v is not None and not v.has(sp.Integral, sp.nan, sp.zoo, sp.oo, -sp.oo)


def _compute(g: dict[str, Given]):
    """All intermediate results; None when sympy cannot do it cleanly."""
    f, sup = g["f(x,y)"].value, _support(g["support"].quote)
    consts = sorted(f.free_symbols - {X, Y}, key=str)
    out = {"f": f, "const": None}
    try:
        if consts:
            c = consts[0]
            total = _integrate(f, _limits(sup, Y))
            cv = sp.solve(sp.Eq(total, 1), c)
            if len(cv) != 1 or not cv[0].is_positive:
                return None
            out.update(const=(c, total, cv[0]))
            f = f.subs(c, cv[0])
        else:
            total = _integrate(f, _limits(sup, Y))
            if total != 1:
                return None
        out["f1"] = f
        kind = g["target"].meaning
        if kind == "P":
            ev = _target(g["event"].quote)[1]
            p = _integrate(sp.Piecewise((f, _cond(ev)), (0, True)), _limits(sup, Y))
            if not _clean(p) or p.free_symbols:
                return None
            out["result"] = sp.nsimplify(p)
        elif kind in ("marginal", "indep"):
            fx = _integrate(f, _limits(sup, Y)[:1])
            fy = _integrate(f, _limits(sup, X)[:1])
            out.update(fx=fx, fy=fy)
            if kind == "marginal":
                out["result"] = fx if g["which"].meaning == "x" else fy
            else:
                out["result"] = sp.true if sup[0] == "rect" and sp.simplify(f - fx * fy) == 0 else sp.false
        else:
            out["result"] = out["const"][2]
    except Exception:  # noqa: BLE001 - not a clean case
        return None
    return out


def extract(text: str) -> Extraction:
    ex = Extraction(asked=r"P((X,Y) \in A)", asked_meaning="a probability, constant or marginal from the joint density")
    fm = None
    for m in re.finditer(rf"\bf(?:_\{{?X\s*,?\s*Y\}}?)?\s*\(\s*x\s*,\s*y\s*\)\s*=\s*(?P<e>.+?){EXPR_STOP}", text):
        expr = safe_expr(m.group("e"), _V, ("c", "k"))
        sup = _support(text[m.end():m.end() + 100])
        if expr is not None and sup is not None:
            fm = (m, expr, sup)
            break
    tgt = _target(text)
    if fm is None:
        ex.notes.append("Could not read the joint density as 'f(x,y) = ... for <support>' (formulas copied from a "
                        "PDF are often garbled). Read f and the region where it is positive from the text.")
    if fm is None:
        return ex
    m, f, sup = fm
    ex.givens = [Given("f(x,y)", f, "joint density on its support", m.group(0).strip()),
                 Given("support", None, "region where f > 0: " + sup[-1], sup[-1], Origin.METHOD_TEMPLATE)]
    consts = f.free_symbols - {X, Y}
    if tgt is None and not consts:
        ex.notes.append("Could not read what is asked: write it as P(X < Y), 'marginal density of X' or "
                        "'are X and Y independent'.")
        return ex
    if tgt is None:
        tgt = ("const", None, m.group(0).strip())
    kind, obj, q = tgt
    ex.givens.append(Given("target", None, kind, q, Origin.METHOD_TEMPLATE))
    if kind == "P":
        ex.givens.append(Given("event", None, "the event whose probability is asked", q, Origin.METHOD_TEMPLATE))
        ex.asked = rf"P\left({sp.latex(_upper(_cond(obj)))}\right)"
    elif kind == "marginal":
        ex.givens.append(Given("which", None, obj, q, Origin.METHOD_TEMPLATE))
        ex.asked = rf"f_{obj.upper()}({obj})"
    elif kind == "indep":
        ex.asked = r"f(x,y) = f_X(x) f_Y(y)\ ?"
    else:
        ex.asked = sp.latex(sorted(consts, key=str)[0])
    g = {x.symbol: x for x in ex.givens}
    if _compute(g) is None:
        ex.notes.append("The density read from the text does not integrate to 1 over the support (or the integral "
                        "is not clean); check the formula and the support.")
        return ex
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    out = _compute(g)
    sup = _support(g["support"].quote)
    lims = _limits(sup, Y)
    lat_lims = ", ".join(rf"{v}\in({fmt(a)},{fmt(b)})" for v, a, b in lims)
    steps = [Step("The joint density and its support.", r"f(x,y)",
                  rf"f(x,y) = {fmt(out['f'])},\quad {lat_lims}")]
    if out["const"]:
        c, total, cv = out["const"]
        steps.append(Step("Total probability is 1: integrate over the support and solve for the constant.",
                          r"\iint f(x,y)\,dx\,dy = 1", rf"{fmt(total)} = 1 \Rightarrow {fmt(c)} = {fmt(cv)}", cv))
    kind = g["target"].meaning
    if kind == "P":
        ev = _target(g["event"].quote)[1]
        steps.append(Step("Integrate the density over the part of the support where the event holds.",
                          r"P((X,Y)\in A) = \iint_{A} f(x,y)\,dx\,dy",
                          rf"P\left({sp.latex(_upper(_cond(ev)))}\right) = {fmt(out['result'])}", out["result"]))
    elif kind in ("marginal", "indep"):
        steps += [Step("Marginal of X: integrate out y.", r"f_X(x) = \int f(x,y)\,dy", rf"f_X(x) = {fmt(out['fx'])}",
                       out["fx"] if g.get("which") and g["which"].meaning == "x" else None),
                  Step("Marginal of Y: integrate out x.", r"f_Y(y) = \int f(x,y)\,dx", rf"f_Y(y) = {fmt(out['fy'])}",
                       out["fy"] if g.get("which") and g["which"].meaning == "y" else None)]
        if kind == "marginal":
            steps.append(Step("Result (on the range of the variable, 0 elsewhere).", r"f_{\text{marginal}}",
                              fmt(out["result"]), out["result"]))
        else:
            ok = out["result"] == sp.true
            steps.append(Step("Independent iff f(x,y) = f_X(x) f_Y(y) everywhere, which needs a product-shaped support.",
                              r"f(x,y) \overset{?}{=} f_X(x)\,f_Y(y)",
                              r"\text{yes: independent}" if ok else r"\text{no: not independent}", None))
    return steps


TEMPLATE = MethodTemplate(
    id="joint.density_region",
    topic_code="5.2",
    name_en="Joint density: constant, marginals, probabilities of regions, independence",
    name_da="Simultan tæthed: konstant, marginaler, sandsynlighed for områder, uafhængighed",
    triggers=(
        Trigger(r"\b(simultan\w* taethed\w*|joint density|joint probability density|simultane? fordeling\w*)\b", 3.0, "joint density"),
        Trigger(r"\bf ?\( ?x ?, ?y ?\)", 2.5, "f(x, y) is given"),
        Trigger(r"\bmarginal\w*", 1.5, "marginal density / distribution"),
        Trigger(r"p ?\( ?[xy] ?[<>]=? ?[xy0-9]", 1.0, "probability of an event involving X and Y"),
        Trigger(r"\b(taethed\w*|density)\b", 0.3, "mentions a density"),
    ),
    recognise=(
        "A density f(x, y) of two variables is given on a region of the plane.",
        "Asked: the constant c, a marginal density, P((X, Y) in A) such as P(X < Y), or whether X and Y are independent.",
    ),
    method=(
        "Draw the support (where f > 0) in the (x, y)-plane.",
        "Constant: solve double integral of f over the support = 1.",
        "Marginal of X: integrate out y over the vertical slice at x (limits may depend on x!).",
        "P((X, Y) in A): integrate f over A intersected with the support; sketch the region to set the limits.",
        "Independence: f(x, y) = f_X(x) f_Y(y) for all x, y; a non-rectangular support already rules it out.",
    ),
    formulas=(
        Formula("Probability of a region", r"P((X,Y)\in A) = \iint_A f(x,y)\,dx\,dy", (PITMAN_5_2,)),
        Formula("Marginal density", r"f_X(x) = \int_{-\infty}^{\infty} f(x,y)\,dy", (PITMAN_5_2,)),
        Formula("Normalisation", r"\iint f(x,y)\,dx\,dy = 1", (PITMAN_5_2,)),
        Formula("Independence", r"f(x,y) = f_X(x)\,f_Y(y)\ \text{for all } x, y", (PITMAN_5_2,)),
        Formula("Uniform on a region", r"P((X,Y)\in A) = \frac{\text{area}(A \cap D)}{\text{area}(D)}", (PITMAN_5_1,)),
    ),
    traps=(
        "Limits that depend on the other variable (triangle 0 < x < y < 1): the inner limits are x to 1, not 0 to 1.",
        "Integrating over the event without intersecting it with the support.",
        "Concluding independence from a product-looking formula on a non-rectangular support.",
        "The marginal must be stated with its range; outside it the density is 0.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_5_2,),
)
