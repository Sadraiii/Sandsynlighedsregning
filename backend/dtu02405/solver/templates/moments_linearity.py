"""E and Var of a linear combination: E(aX + bY + c), Var(aX + b) = a^2 Var(X), Var of a sum of
independent variables (Pitman 3.2, 3.3). Also holds the linear-expression reader used by ``dist_clt_sum``."""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from .dist_poisson import NUM, SNUM, Doc, Hit, overlaps, to_value

PITMAN_3_2 = Ref("Pitman section 3.2, Expectation")
PITMAN_3_3 = Ref("Pitman section 3.3, Standard deviation and normal approximation")

VARS = {"x": sp.Symbol("X"), "y": sp.Symbol("Y"), "z": sp.Symbol("Z")}
_V = r"([xyz])"
_IS = r"\s?(?:er|is|=|lig med)\s?"
GIVEN_PATS = {
    "E": [rf"\be\s?[\(\[]\s?{_V}\s?[\)\]]\s?=\s?({SNUM})",
          rf"\b(?:middelvaerdi(?:en)?|forventning(?:svaerdi)?(?:en)?|mean|expected value|expectation)\s(?:af|for|of)\s"
          rf"{_V}{_IS}({SNUM})"],
    "Var": [rf"\b(?:var|v)\s?[\(\[]\s?{_V}\s?[\)\]]\s?=\s?({NUM})",
            rf"\b(?:varians(?:en)?|variance)\s(?:af|for|of)\s{_V}{_IS}({NUM})"],
    "SD": [rf"\bsd\s?[\(\[]\s?{_V}\s?[\)\]]\s?=\s?({NUM})",
           rf"\b(?:spredning(?:en)?|standardafvigelse(?:n)?|standard deviation)\s(?:af|for|of)\s{_V}{_IS}({NUM})"],
}
HAS_PAT = (rf"\b{_V}\s(?:har|has)\s(?:en\s|a\s)?(?:middelvaerdi(?:en)?|mean|expected value|forventning(?:svaerdi)?)\s?"
           rf"(?:=\s?)?({SNUM})\s(?:og|and)\s(?:en\s|a\s)?(varians(?:en)?|variance|spredning(?:en)?|standardafvigelse(?:n)?|"
           rf"standard deviation)\s?(?:=\s?)?({NUM})")
_EXPR = r"[0-9xyz+\-*/., ^()·⋅]+"
TARGET_PATS = [
    ("E", rf"\be\s?[\(\[]\s?({_EXPR}?)\s?[\)\]](?!\s?=\s?-?\d)"),
    ("Var", rf"\b(?:var|v)\s?[\(\[]\s?({_EXPR}?)\s?[\)\]](?!\s?=\s?\d)"),
    ("SD", rf"\bsd\s?[\(\[]\s?({_EXPR}?)\s?[\)\]](?!\s?=\s?\d)"),
    ("E", rf"\b(?:middelvaerdien|forventningen|forventningsvaerdien|the mean|the expected value|the expectation)\s"
          rf"(?:af|of)\s({_EXPR}?)(?=\s?(?:\?|$|,|\.\s|hvis|nar|if|when|given))"),
    ("Var", rf"\b(?:variansen|the variance)\s(?:af|of)\s({_EXPR}?)(?=\s?(?:\?|$|,|\.\s|hvis|nar|if|when|given))"),
    ("SD", rf"\b(?:spredningen|standardafvigelsen|the standard deviation)\s(?:af|of)\s({_EXPR}?)"
           rf"(?=\s?(?:\?|$|,|\.\s|hvis|nar|if|when|given))"),
]
INDEP = [r"\buafhaengig", r"\bindependent", r"\biid\b", r"\bi\.i\.d"]
COV = [r"\bkovarians", r"\bcovariance", r"\bkorrel", r"\bcorrelat", r"\bcov\s?\("]


def parse_linear(s: str) -> sp.Expr | None:
    """'3X - 2', '2x+3y', 'X - Y', '0,5X' -> SymPy in X, Y, Z; None if it is not a polynomial of those."""
    s = s.strip().replace("·", "*").replace("⋅", "*").replace("^", "**")
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)
    if not re.search(r"[xyz]", s) or "," in s:
        return None
    s = re.sub(r"(\d)\s*([xyz(])", r"\1*\2", s)
    s = re.sub(r"\)\s*([xyz\d(])", r")*\1", s)
    s = re.sub(r"([xyz])\s*([xyz(])", r"\1*\2", s)
    try:
        from sympy.parsing.sympy_parser import parse_expr
        e = parse_expr(s, local_dict=dict(VARS), evaluate=True)
    except Exception:  # noqa: BLE001 - any parse failure means "not an expression"
        return None
    e = sp.nsimplify(sp.expand(e), rational=True)
    if not e.free_symbols or not e.free_symbols <= set(VARS.values()):
        return None
    if not e.is_polynomial(*VARS.values()):
        return None
    return e


def var_givens(doc: Doc) -> tuple[dict[str, dict[sp.Symbol, list[Hit]]], list[tuple[int, int]]]:
    """{'E': {X: [hits]}, 'Var': ..., 'SD': ...} and the spans used."""
    out: dict[str, dict[sp.Symbol, list[Hit]]] = {"E": {}, "Var": {}, "SD": {}}
    spans: list[tuple[int, int]] = []
    for m in re.finditer(HAS_PAT, doc.n):
        v = VARS[m.group(1)]
        q = doc.quote(*m.span()).strip()
        out["E"].setdefault(v, []).append(Hit((to_value(m.group(2)),), q, m.span()))
        kind = "Var" if m.group(3).startswith("var") else "SD"
        out[kind].setdefault(v, []).append(Hit((to_value(m.group(4)),), q, m.span()))
        spans.append(m.span())
    for key, pats in GIVEN_PATS.items():
        for p in pats:
            for m in re.finditer(p, doc.n):
                if overlaps(m.span(), spans):
                    continue
                out[key].setdefault(VARS[m.group(1)], []).append(
                    Hit((to_value(m.group(2)),), doc.quote(*m.span()).strip(), m.span()))
                spans.append(m.span())
    return out, spans


def targets(doc: Doc, span, exclude) -> list[tuple[str, sp.Expr | None, str, tuple[int, int]]]:
    out = []
    taken = list(exclude)
    for key, p in TARGET_PATS:
        for m in re.finditer(p, doc.n[:span[1]]):
            if m.start() < span[0] or overlaps(m.span(), taken):
                continue
            taken.append(m.span())
            out.append((key, parse_linear(m.group(1)), doc.quote(*m.span()).strip(), m.span()))
    return out


def extract(text: str) -> Extraction:
    doc = Doc(text)
    ex = Extraction(asked=r"E / \mathrm{Var}\text{ of a linear combination}",
                    asked_meaning="mean or variance of a linear combination of random variables")
    gv, gspans = var_givens(doc)
    qs = doc.question_span()
    ts = targets(doc, qs, gspans)
    if len(ts) != 1 or ts[0][1] is None:
        ex.notes.append(f"Found {len(ts)} asked expressions ({', '.join(t[2] for t in ts) or 'none'}); expected "
                        "exactly one like 'Var(3X - 2)' or 'E(X + Y)' written with X, Y. Read it from the text.")
        return ex
    key, expr, tquote, tspan = ts[0]
    syms = sorted(expr.free_symbols, key=str)
    deg = sp.Poly(expr, *syms).total_degree()
    if key != "E" and deg > 1:
        ex.notes.append(f"'{tquote}' is not linear; Var of a non-linear function needs the distribution itself.")
        return ex
    if key == "E" and deg > 1 and (len(syms) > 1 or deg > 2):
        ex.notes.append(f"'{tquote}': E of this expression needs more than means and variances "
                        "(e.g. E(XY) needs independence or the covariance).")
        return ex
    need: list[tuple[str, sp.Symbol]] = []
    for v in syms:
        if key == "E":
            need.append(("E", v))
            if deg == 2:
                need.append(("Var", v))
        else:
            need.append(("Var", v))
    ex.givens = []
    for kind, v in need:
        if kind == "E":
            hs = gv["E"].get(v, [])
            if len({h.values[0] for h in hs}) != 1:
                ex.notes.append(f"Need exactly one value of E({v}); found {len(hs)}. Read it from the text.")
                continue
            ex.givens.append(Given(f"E({v})", hs[0].values[0], f"mean of {v}", hs[0].quote))
        else:
            hv, hsd = gv["Var"].get(v, []), gv["SD"].get(v, [])
            vals = {h.values[0] for h in hv} | {h.values[0] ** 2 for h in hsd}
            if len(vals) != 1:
                ex.notes.append(f"Need exactly one variance or standard deviation of {v}; found "
                                f"{len(hv) + len(hsd)}. Read it from the text.")
                continue
            if hv:
                ex.givens.append(Given(f"Var({v})", hv[0].values[0], f"variance of {v}", hv[0].quote))
            else:
                ex.givens.append(Given(f"SD({v})", hsd[0].values[0], f"standard deviation of {v}", hsd[0].quote))
    if ex.notes:
        ex.givens = []
        return ex
    if key != "E" and len(syms) > 1:
        if doc.any(COV):
            ex.notes.append("The text mentions covariance / correlation: Var of a sum then has a covariance term "
                            "(Var(X+Y) = Var X + Var Y + 2 Cov(X, Y)); not handled here.")
            ex.givens = []
            return ex
        if not doc.any(INDEP):
            ex.notes.append("Var of a sum of several variables needs independence (or the covariance); the text "
                            "does not say the variables are independent. Check before adding variances.")
            ex.givens = []
            return ex
    ex.givens.append(Given("asked", expr, f"asked quantity: {key} of the expression", tquote, Origin.METHOD_TEMPLATE))
    ex.asked = {"E": "E", "Var": r"\mathrm{Var}", "SD": r"\mathrm{SD}"}[key] + rf"\left({sp.latex(expr)}\right)"
    ex.asked_meaning = f"{key} of {expr}"
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    L = sp.latex
    expr = g["asked"].value
    key = g["asked"].meaning.split(": ")[1].split(" ")[0]
    syms = sorted(expr.free_symbols, key=str)
    steps: list[Step] = []
    sym = {"E": "E", "Var": r"\mathrm{Var}", "SD": r"\mathrm{SD}"}[key] + rf"\left({L(expr)}\right)"
    if key == "E":
        poly = sp.Poly(expr, *syms)
        if poly.total_degree() <= 1:
            sub = expr.subs({v: sp.Symbol(f"E({v})") for v in syms})
            val = expr.subs({v: g[f"E({v})"].value for v in syms})
            steps.append(Step("Linearity of expectation (no independence needed).",
                              r"E(aX + bY + c) = a E(X) + b E(Y) + c", rf"{sym} = {L(sub)}"))
            steps.append(Step("Insert the means.", sym, rf"{sym} = {L(sp.nsimplify(val))}", sp.nsimplify(val)))
            return steps
        v = syms[0]
        ev_, var_ = g[f"E({v})"].value, g[f"Var({v})"].value
        ex2 = var_ + ev_**2
        steps.append(Step(f"E({v}^2) from the variance.", r"E(X^2) = \mathrm{Var}(X) + (E X)^2",
                          rf"E({v}^2) = {L(var_)} + \left({L(ev_)}\right)^2 = {L(ex2)}", ex2))
        val = sp.nsimplify(sp.expand(expr).subs(v**2, ex2).subs(v, ev_))
        steps.append(Step("Linearity of expectation.", sym, rf"{sym} = {L(val)}", val))
        return steps
    variances = {}
    for v in syms:
        if f"Var({v})" in g:
            variances[v] = g[f"Var({v})"].value
        else:
            sdv = g[f"SD({v})"].value
            variances[v] = sdv**2
            steps.append(Step(f"Variance of {v} from its standard deviation.", r"\mathrm{Var}(X) = \mathrm{SD}(X)^2",
                              rf"\mathrm{{Var}}({v}) = {L(sdv)}^2 = {L(sdv**2)}", sdv**2))
    coeffs = {v: expr.coeff(v) for v in syms}
    form = (r"\mathrm{Var}(aX + b) = a^2 \mathrm{Var}(X)" if len(syms) == 1 else
            r"\mathrm{Var}(aX + bY + c) = a^2 \mathrm{Var}(X) + b^2 \mathrm{Var}(Y)\ (X, Y \text{ independent})")
    shown = " + ".join(rf"\left({L(c)}\right)^2 \cdot {L(variances[v])}" for v, c in coeffs.items())
    var = sp.nsimplify(sum(c**2 * variances[v] for v, c in coeffs.items()))
    vsym = rf"\mathrm{{Var}}\left({L(expr)}\right)"
    steps.append(Step("Constants do not change the variance; coefficients come out squared.", form,
                      rf"{vsym} = {shown}"))
    if key == "Var":
        steps.append(Step("Compute.", vsym, rf"{vsym} = {L(var)}", var))
        return steps
    steps.append(Step("Variance.", vsym, rf"{vsym} = {L(var)}", var))
    sd = sp.sqrt(var)
    steps.append(Step("The standard deviation is the square root of the variance.", r"\mathrm{SD} = \sqrt{\mathrm{Var}}",
                      rf"{sym} = \sqrt{{{L(var)}}} = {L(sd)}", sd))
    return steps


TEMPLATE = MethodTemplate(
    id="moments.linearity",
    topic_code="3.3",
    name_en="Mean and variance of linear combinations",
    name_da="Middelværdi og varians af lineære kombinationer",
    triggers=(
        Trigger(r"\b(var|v)\s?\(\s?-?\d*[.,]?\d*\s?\*?\s?[xyz]\s?[+-]", 2.5, "Var(aX + b) / Var(X + Y)"),
        Trigger(r"\be\s?\(\s?-?\d*[.,]?\d*\s?\*?\s?[xyz]\s?[+-]", 2.0, "E(aX + b) / E(X + Y)"),
        Trigger(r"\b(variansen|middelvaerdien|spredningen|the variance|the mean) (af|of) -?\d*\s?[xyz]\s?[+-]", 2.0,
                "mean/variance of an expression in X, Y"),
        Trigger(r"\b(e|var|v|sd)\s?\(\s?[xyz]\s?\)\s?=", 1.0, "E(X) = ..., Var(X) = ... given"),
        Trigger(r"\b(middelvaerdi|varians|spredning|mean|variance)\b", 0.3, "mean / variance mentioned"),
    ),
    recognise=(
        "Means and variances (or sds) of X (and Y) are given; asked for E or Var of an expression like 3X - 2 or X + Y.",
    ),
    method=(
        "Write the asked quantity as E(aX + bY + c) or Var(aX + bY + c).",
        "E is linear: E(aX + bY + c) = aE(X) + bE(Y) + c, always.",
        "Var(aX + b) = a^2 Var(X): constants drop out, coefficients are squared.",
        "Var(X + Y) = Var(X) + Var(Y) only for independent X, Y; Var(X - Y) is also Var(X) + Var(Y).",
        "An sd is the square root of the variance: convert before adding.",
    ),
    formulas=(
        Formula("Linearity of expectation", r"E(aX + bY + c) = aE(X) + bE(Y) + c", (PITMAN_3_2,)),
        Formula("Scaling the variance", r"\mathrm{Var}(aX + b) = a^2\,\mathrm{Var}(X)", (PITMAN_3_3,)),
        Formula("Variance of a sum", r"\mathrm{Var}(X + Y) = \mathrm{Var}(X) + \mathrm{Var}(Y)", (PITMAN_3_3,),
                "X, Y independent (uncorrelated)"),
        Formula("Computing formula", r"\mathrm{Var}(X) = E(X^2) - (E X)^2", (PITMAN_3_3,)),
    ),
    traps=(
        "Var(aX + b) is a^2 Var(X): not a Var(X), and the + b disappears.",
        "Var(X - Y) = Var(X) + Var(Y) (independent), not Var(X) - Var(Y).",
        "Adding standard deviations instead of variances.",
        "Var of a sum without independence needs the covariance term.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_3_2, PITMAN_3_3),
)
