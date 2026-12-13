"""Linear combinations of jointly normal variables; bivariate normal conditionals (Pitman 5.3, 6.5).

aX + bY ~ N(a mu_X + b mu_Y, a^2 s_X^2 + b^2 s_Y^2 + 2ab rho s_X s_Y) when (X, Y) is bivariate normal
(in particular when X, Y are independent normals). Pitman writes N(mu, sigma^2): the second number is a VARIANCE.
"""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from .transform_change_of_variable import NUM, NUM_DOT, REL, X, Y, fmt, num_value, rel_norm, safe_expr

PITMAN_5_3 = Ref("Pitman section 5.3, Independent normal variables")
PITMAN_6_5 = Ref("Pitman section 6.5, Bivariate normal")

_V = {"x": X, "y": Y}
LEQ = r"\le"


def Phi(z: sp.Expr) -> sp.Expr:
    return (1 + sp.erf(z / sp.sqrt(2))) / 2


def _normals(text: str) -> dict[str, dict]:
    """{'X': {'mu': (v, q), 'var': (v, q)}, 'Y': ...} from 'X ~ N(1, 4)' or '... normalfordelt med middelværdi 1 og varians 4'."""
    out: dict[str, dict] = {}

    def put(v, key, val, q):
        d = out.setdefault(v, {})
        if key in d and d[key][0] != val:
            d[key] = (None, q)          # contradictory
        else:
            d[key] = (val, q)

    for m in re.finditer(rf"\b(?P<v>[XY])\s*(?:~|∼|er|is)\s*N\s*\(\s*(?:(?P<a>{NUM_DOT})\s*,\s*(?P<b>{NUM_DOT})|(?P<c>{NUM})\s*;\s*(?P<d>{NUM}))\s*\)", text):
        mu, var = num_value(m.group("a") or m.group("c")), num_value(m.group("b") or m.group("d"))
        put(m.group("v"), "mu", mu, m.group(0))
        put(m.group("v"), "var", var, m.group(0))
    subj = r"(?P<v>X og Y|X and Y|X|Y)"
    subjects = list(re.finditer(rf"\b{subj}\b[^.;\n]{{0,60}}?normal\w*[^.;\n]{{0,40}}?", text))
    if re.search(r"normal", text, re.IGNORECASE):
        subjects += list(re.finditer(r"\b(?P<v>X|Y)\s+(?:har|has)\b", text))
    for m in subjects:
        tail = text[m.start():m.start() + 200]
        tail = re.split(r"[.;\n]\s", tail)[0]
        nxt = re.search(r"\b[XY]\s+(?:er|is|~|∼)\s", tail[len(m.group("v")):])
        if nxt:
            tail = tail[:len(m.group("v")) + nxt.start()]
        vs = ["X", "Y"] if " " in m.group("v") else [m.group("v")]
        mm = re.search(rf"(?:middelv(?:æ|ae)rdi(?:en)?|mean|forventning(?:en)?)\s*(?:er\s+|is\s+|=\s*|μ\s*=\s*)?(?P<n>{NUM})", tail, re.IGNORECASE)
        mv = re.search(rf"(?:varians(?:en)?|variance)\s*(?:er\s+|is\s+|=\s*|σ\^?2\s*=\s*|σ²\s*=\s*)?(?P<n>{NUM})", tail, re.IGNORECASE)
        ms = re.search(rf"(?:standardafvigelse(?:n)?|standard deviation|spredning(?:en)?)\s*(?:er\s+|is\s+|=\s*|σ\s*=\s*)?(?P<n>{NUM})", tail, re.IGNORECASE)
        for v in vs:
            if mm:
                put(v, "mu", num_value(mm.group("n")), mm.group(0))
            if mv:
                put(v, "var", num_value(mv.group("n")), mv.group(0))
            elif ms:
                put(v, "var", num_value(ms.group("n")) ** 2, ms.group(0))
    return out


def _rho(text: str):
    """(value, quote, kind) for correlation / covariance / independence."""
    found = []
    for m in re.finditer(rf"(?:\b(?:Corr|corr|Cor)\s*\(\s*X\s*,\s*Y\s*\)|ρ|\brho\b)\s*(?:=|er|is)\s*(?P<n>{NUM})", text):
        found.append((num_value(m.group("n")), m.group(0), "rho"))
    for m in re.finditer(rf"\b(?:korrelation(?:en|skoefficient(?:en)?)?|correlation(?: coefficient)?)\s+(?:mellem X og Y\s+|between X and Y\s+)?(?:(?:er|is|=|lig med|pa|på|of)\s*)?(?P<n>{NUM})",
                         text, re.IGNORECASE):
        found.append((num_value(m.group("n")), m.group(0), "rho"))
    for m in re.finditer(rf"\bCov\s*\(\s*X\s*,\s*Y\s*\)\s*=\s*(?P<n>{NUM})", text):
        found.append((num_value(m.group("n")), m.group(0), "cov"))
    for m in re.finditer(r"\b(?:uafh(?:æ|ae)ngige|independent)\b", text, re.IGNORECASE):
        if not re.search(r"\b(?:ikke|not|non)\s*$", text[max(0, m.start() - 8):m.start()], re.IGNORECASE):
            found.append((sp.Integer(0), m.group(0), "rho"))
    vals = {(v, k) for v, _, k in found}
    return found[0] if len(vals) == 1 else None


def _target(text: str):
    m = re.search(rf"\bE\s*\(\s*Y\s*(?:\||∣)\s*X\s*=\s*(?P<x>{NUM})\s*\)", text)
    if m:
        return "condE", num_value(m.group("x")), m.group(0)
    for m in re.finditer(rf"P\s*\(\s*(?P<l>[^()<>≤≥=]+?)\s*(?P<r>{REL})\s*(?P<rr>[^()<>≤≥=]+?)\s*\)", text):
        lhs, rhs = safe_expr(m.group("l"), _V), safe_expr(m.group("rr"), _V)
        if lhs is None or rhs is None:
            continue
        d = sp.expand(lhs - rhs)
        if d.free_symbols and d.is_polynomial(X, Y) and sp.Poly(d, X, Y).total_degree() == 1:
            return "P", (d, rel_norm(m.group("r"))), m.group(0)
    return None


def _joint_stated(text: str) -> str | None:
    m = re.search(r"\b(bivariat\w*|bivariate|todimensional\w*|simultant normal\w*|jointly normal|joint normal\w*|"
                  r"simultan\w* normal\w*)", text, re.IGNORECASE)
    return m.group(0) if m else None


def extract(text: str) -> Extraction:
    ex = Extraction(asked=r"P(aX + bY \le c)", asked_meaning="probability for a linear combination of jointly normal X, Y")
    nm = _normals(text)
    rho = _rho(text)
    tgt = _target(text)
    joint = _joint_stated(text)
    for v in ("X", "Y"):
        for k, label in (("mu", "mean"), ("var", "variance")):
            item = nm.get(v, {}).get(k)
            if item is None or item[0] is None:
                ex.notes.append(f"Could not read the {label} of {v} (N(mu, sigma^2): the second number is the variance).")
            else:
                ex.givens.append(Given(f"{'mu' if k == 'mu' else 'sigma^2'}_{v}", item[0], f"{label} of {v}", item[1]))
    if rho is None:
        ex.notes.append("Could not read the dependence: give the correlation rho (or Cov(X, Y)), or state independence.")
    else:
        ex.givens.append(Given("rho" if rho[2] == "rho" else "Cov", rho[0],
                               "correlation of X and Y" if rho[2] == "rho" else "covariance of X and Y", rho[1]))
        if rho[0] != 0 and joint is None:
            ex.notes.append("X and Y are correlated but not stated to be jointly (bivariate) normal: a linear "
                            "combination is then not guaranteed to be normal.")
    if tgt is None:
        ex.notes.append("Could not read the target: write it as P(aX + bY <= c) or E(Y | X = x).")
    if ex.notes:
        return ex
    g = {x.symbol: x for x in ex.givens}
    if any(g[f"sigma^2_{v}"].value <= 0 for v in "XY"):
        ex.notes.append("A variance read from the text is not positive.")
        return ex
    r = _corr(g)
    if not -1 <= r <= 1:
        ex.notes.append("The correlation is outside [-1, 1]; the numbers were probably misread.")
        return ex
    kind, _, q = tgt
    ex.givens.append(Given("target", None, kind, q, Origin.METHOD_TEMPLATE))
    ex.asked = q
    ex.complete = True
    return ex


def _corr(g: dict[str, Given]) -> sp.Expr:
    if "rho" in g:
        return g["rho"].value
    return sp.nsimplify(g["Cov"].value / sp.sqrt(g["sigma^2_X"].value * g["sigma^2_Y"].value))


def solve(g: dict[str, Given]) -> list[Step]:
    mx, my = g["mu_X"].value, g["mu_Y"].value
    vx, vy = g["sigma^2_X"].value, g["sigma^2_Y"].value
    rho = _corr(g)
    cov = sp.nsimplify(rho * sp.sqrt(vx * vy))
    steps = [Step("Parameters of the bivariate normal.", r"\mu_X,\ \mu_Y,\ \sigma_X^2,\ \sigma_Y^2,\ \rho",
                  rf"\mu_X = {fmt(mx)},\ \mu_Y = {fmt(my)},\ \sigma_X^2 = {fmt(vx)},\ \sigma_Y^2 = {fmt(vy)},\ \rho = {fmt(rho)}")]
    kind, obj, _ = _target(g["target"].quote)
    if kind == "condE":
        x0 = obj
        r = sp.nsimplify(my + rho * sp.sqrt(vy / vx) * (x0 - mx))
        steps.append(Step("Conditional mean of a bivariate normal (regression line).",
                          r"E(Y\mid X=x) = \mu_Y + \rho\frac{\sigma_Y}{\sigma_X}(x-\mu_X)",
                          rf"E(Y\mid X={fmt(x0)}) = {fmt(my)} + ({fmt(rho)})\cdot\sqrt{{{fmt(vy / vx)}}}\,({fmt(x0)} - {fmt(mx)}) = {fmt(r)}", r))
        return steps
    d, rel = obj
    a, b = sp.Poly(d, X, Y).coeff_monomial(X), sp.Poly(d, X, Y).coeff_monomial(Y)
    c = -sp.Poly(d, X, Y).coeff_monomial(1)
    lat = sp.latex(a * sp.Symbol("X") + b * sp.Symbol("Y"))
    m = sp.nsimplify(a * mx + b * my)
    v = sp.nsimplify(a**2 * vx + b**2 * vy + 2 * a * b * cov)
    steps += [Step("Rewrite the event as L = aX + bY compared with a constant.", r"L = aX + bY",
                   rf"L = {lat},\quad L {LEQ if rel.startswith('<') else '>'} {fmt(c)}", origin=Origin.METHOD_TEMPLATE),
              Step("A linear combination of jointly normal variables is normal; mean.", r"E(L) = a\mu_X + b\mu_Y",
                   rf"E(L) = {fmt(m)}"),
              Step("Variance (covariance term from rho).", r"Var(L) = a^2\sigma_X^2 + b^2\sigma_Y^2 + 2ab\rho\sigma_X\sigma_Y",
                   rf"Var(L) = ({fmt(a)})^2\cdot{fmt(vx)} + ({fmt(b)})^2\cdot{fmt(vy)} + 2({fmt(a)})({fmt(b)})\cdot{fmt(cov)} = {fmt(v)}")]
    z = sp.nsimplify((c - m) / sp.sqrt(v))
    if rel.startswith("<"):
        res = Phi(z)
        txt = rf"P(L \le {fmt(c)}) = \Phi\left({fmt(z)}\right) \approx {sp.N(res, 4)}"
    else:
        res = 1 - Phi(z)
        txt = rf"P(L > {fmt(c)}) = 1 - \Phi\left({fmt(z)}\right) \approx {sp.N(res, 4)}"
    steps.append(Step("Standardise and use the normal table.", r"P(L \le c) = \Phi\!\left(\frac{c - E(L)}{SD(L)}\right)",
                      txt, sp.nsimplify(res) if res.is_number else res))
    return steps


TEMPLATE = MethodTemplate(
    id="joint.bivariate_normal",
    topic_code="6.5",
    name_en="Bivariate normal and linear combinations of normal variables",
    name_da="Bivariat normalfordeling og linearkombinationer af normalfordelte variable",
    triggers=(
        Trigger(r"\b(bivariat\w*|bivariate|todimensional\w* normal\w*|simultant normal\w*|jointly normal|standard bivariate)\b", 3.0, "bivariate / jointly normal"),
        Trigger(r"\bnormal\w*", 1.0, "normal distribution"),
        Trigger(r"\b[xy] ?(~|∼) ?n ?\(", 1.5, "X ~ N(mu, sigma^2)"),
        Trigger(r"\b(korrelation\w*|correlation|ρ|rho)\b", 0.7, "correlation given"),
        Trigger(r"p ?\( ?-?\d*\.?\d* ?\*? ?[xy] ?[+-] ?\d*\.?\d* ?\*? ?[xy]", 1.0, "probability for a combination of X and Y"),
    ),
    recognise=(
        "X and Y are normal and either independent or jointly (bivariate) normal with correlation rho.",
        "Asked: a probability for a linear combination such as X + Y, X - Y or 2X - Y, or E(Y | X = x).",
    ),
    method=(
        "Move everything to one side: the event is L = aX + bY <= c (or > c).",
        "L is normal (jointly normal variables); compute E(L) = a mu_X + b mu_Y.",
        "Var(L) = a^2 sigma_X^2 + b^2 sigma_Y^2 + 2ab rho sigma_X sigma_Y.",
        "Standardise: P(L <= c) = Phi((c - E L)/SD(L)) and read the table.",
        "Conditional: given X = x, Y is normal with mean mu_Y + rho (sigma_Y/sigma_X)(x - mu_X), variance (1 - rho^2) sigma_Y^2.",
    ),
    formulas=(
        Formula("Linear combination", r"aX+bY \sim N\!\left(a\mu_X+b\mu_Y,\ a^2\sigma_X^2+b^2\sigma_Y^2+2ab\rho\sigma_X\sigma_Y\right)",
                (PITMAN_5_3, PITMAN_6_5), "(X, Y) bivariate normal, e.g. independent normals (rho = 0)"),
        Formula("Construction", r"Y = \mu_Y + \sigma_Y\left(\rho Z_1 + \sqrt{1-\rho^2}\,Z_2\right)", (PITMAN_6_5,), "Z_1, Z_2 i.i.d. N(0,1)"),
        Formula("Conditional distribution", r"Y\mid X=x \sim N\!\left(\mu_Y + \rho\frac{\sigma_Y}{\sigma_X}(x-\mu_X),\ (1-\rho^2)\sigma_Y^2\right)", (PITMAN_6_5,)),
        Formula("Standardising", r"P(L\le c) = \Phi\!\left(\frac{c-\mu_L}{\sigma_L}\right)", (PITMAN_5_3,)),
    ),
    traps=(
        "N(mu, sigma^2): the second parameter is the variance; take the square root before standardising.",
        "Var(X - Y) adds the variances (minus 2 Cov), it never subtracts them.",
        "Uncorrelated implies independent only for jointly normal variables.",
        "Normal marginals alone do not make (X, Y) bivariate normal.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_5_3, PITMAN_6_5),
)
