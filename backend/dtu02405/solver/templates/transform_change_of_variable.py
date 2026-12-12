"""Density of Y = g(X) by change of variable (Pitman 4.4).

Also holds small text helpers shared by the chapter 4-6 templates (labelled
numbers, a conservative expression parser, distribution phrases, supports).
Every helper returns the exact matched substring so it can be used as a quote.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import sympy as sp
from sympy.parsing.sympy_parser import parse_expr, standard_transformations

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger

# ---------------------------------------------------------------- shared helpers

# A number as written in the text: 2, 0.5, 0,5 (Danish comma), 1/3, -1. Not followed by a letter
# (so "2x" is never read as the number 2).
NUM = r"[-−]?\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?(?![\w(]|[.,]\d)"
# A number inside "(a, b)" or "N(a, b)": comma is the separator, so only a dot decimal is allowed.
NUM_DOT = r"[-−]?\d+(?:\.\d+)?(?:/\d+)?(?![\w(]|\.\d)"
LE = r"(?:<=|≤|=<|⩽)"
LT = r"(?:<(?!=))"
REL = r"(?:<=|>=|≤|≥|⩽|⩾|<|>)"

X = sp.Symbol("x", real=True)
Y = sp.Symbol("y", real=True)
T = sp.Symbol("t", real=True)


def num_value(s: str) -> sp.Rational:
    s = s.replace("−", "-").replace(" ", "").replace(",", ".")
    if "/" in s:
        p, q = s.split("/")
        return sp.Rational(p) / sp.Rational(q)
    return sp.Rational(s)


def rel_norm(r: str) -> str:
    """Relation symbol to one of < <= > >=."""
    return {"≤": "<=", "=<": "<=", "⩽": "<=", "≥": ">=", "⩾": ">="}.get(r, r)


@dataclass
class Found:
    value: sp.Expr
    quote: str
    start: int


def find_all(text: str, pattern: str, group: str = "v", flags: int = re.IGNORECASE) -> list[Found]:
    """All matches of ``pattern``; the value is the number in ``group``; quote is the whole match."""
    out = []
    for m in re.finditer(pattern, text, flags):
        out.append(Found(num_value(m.group(group)), m.group(0).strip(), m.start()))
    return out


def unique(found: list[Found]) -> Found | None:
    """The single value found (several matches with the same value count as one), else None."""
    vals = {f.value for f in found}
    return found[0] if len(vals) == 1 else None


_FUNCS = {"exp": sp.exp, "log": sp.log, "ln": sp.log, "sqrt": sp.sqrt}
_SAFE_AFTER = r"\s*(?:\(|(?:exp|log|ln|sqrt)\(|-?\d+(?:\.\d+)?(?![\w(])|-?[a-z](?![\w(]))"


def safe_expr(s: str, variables: dict[str, sp.Symbol], constants: tuple[str, ...] = ()) -> sp.Expr | None:
    """Parse a short formula from pasted text, or None when the reading is not unambiguous.

    Refuses anything a PDF copy could have mangled: lost superscripts ("x 2"), exponents or
    denominators without brackets that run into a letter ("e^-2x", "1/2x"), unknown words.
    """
    s = s.strip().rstrip(".").strip()
    if not s or len(s) > 80:
        return None
    s = (s.replace("−", "-").replace("–", "-").replace("·", "*").replace("⋅", "*").replace("×", "*")
         .replace("²", "^2").replace("³", "^3").replace("√", "sqrt").replace("π", "pi"))
    s = re.sub(r"(\d),(\d)", r"\1.\2", s)
    s = s.replace("{", "(").replace("}", ")").replace("[", "(").replace("]", ")").lower()
    if not re.fullmatch(r"[0-9a-z.+\-*/^() ]+", s) or s.count("(") != s.count(")"):
        return None
    if re.search(r"[\w)]\s+[\w(]", s):          # two tokens with no operator between them
        return None
    for m in re.finditer(r"[\^/]", s):
        if not re.match(_SAFE_AFTER, s[m.end():]):
            return None
    allowed = set(variables) | set(constants)

    def split_word(m: re.Match) -> str:
        w = m.group(0)
        if w in _FUNCS or w in ("e", "pi") or w in allowed:
            return w
        if all(ch in allowed for ch in w):     # "cxy" -> c*x*y
            return "*".join(w)
        raise ValueError(w)

    try:
        s = re.sub(r"[a-z]+", split_word, s)
    except ValueError:
        return None
    s = re.sub(r"(\d)\s*(?=[a-z(])", r"\1*", s)
    s = re.sub(r"\)\s*(?=[a-z0-9(])", ")*", s)
    s = re.sub(r"\b([a-z])\s*(?=\()", lambda m: m.group(1) + ("*" if m.group(1) in allowed or m.group(1) == "e" else ""), s)
    s = s.replace("^", "**")
    local = {**_FUNCS, "e": sp.E, "pi": sp.pi, **variables,
             **{c: sp.Symbol(c, positive=True) for c in constants}}
    try:
        expr = parse_expr(s, local_dict=local, global_dict={"Integer": sp.Integer, "Float": sp.Float,
                                                              "Rational": sp.Rational, "Symbol": sp.Symbol},
                          transformations=standard_transformations, evaluate=True)
    except Exception:  # noqa: BLE001 - any parse failure means "not readable"
        return None
    if not isinstance(expr, sp.Expr):
        return None
    expr = sp.nsimplify(expr, rational=True)
    if expr.free_symbols - set(variables.values()) - {sp.Symbol(c, positive=True) for c in constants}:
        return None
    return expr


# Expression captured after "f(x) =": stops at a comma+space, ';', 'for/når/hvis/when/if', '.' + space, newline.
EXPR_STOP = r"(?=\s*(?:,\s|;|\s(?:for|nar|når|hvis|when|if|og|and|ellers|otherwise|where|hvor)\b|\.\s|\.$|\n|$))"


@dataclass
class Dist:
    kind: str                       # uniform / exponential / poisson / density
    params: dict[str, sp.Expr]
    quote: str
    start: int
    density: sp.Expr | None = None  # for kind == density: f(x) on (a, b)
    support_quote: str | None = None


_UNI_WORD = r"(?:uniform\w*|ligefordelt\w*|jaevnt fordelt|jævnt fordelt|kontinuert ligefordelt)"
_INTERVAL = rf"[(\[]\s*(?P<a>{NUM_DOT})\s*[,;]\s*(?P<b>{NUM_DOT})\s*[)\]]"


def parse_uniform(text: str) -> list[Dist]:
    out = []
    pats = [rf"{_UNI_WORD}[^.;\n]{{0,40}}?(?:pa|på|on|over|i|in)\s+(?:intervallet\s+|the interval\s+)?{_INTERVAL}",
            rf"\b(?:U|Unif|Uniform)\s*{_INTERVAL}"]
    for p in pats:
        for m in re.finditer(p, text, re.IGNORECASE):
            a, b = num_value(m.group("a")), num_value(m.group("b"))
            if a < b and not any(d.start <= m.start() < d.start + len(d.quote) for d in out):
                out.append(Dist("uniform", {"a": a, "b": b}, m.group(0), m.start()))
    return out


_EXP_WORD = r"(?:eksponential\w*|exponential\w*|eksponentielt? fordelt\w*)"
_RATE_LABEL = r"(?:intensitet(?:en)?|rate|parameter(?:en)?|λ|lambda)"
_MEAN_LABEL = r"(?:middelv(?:æ|ae)rdi(?:en)?|mean|forventet v(?:æ|ae)rdi|forventning(?:en)?)"


def parse_exponential(text: str) -> list[Dist]:
    """'eksponentialfordelt med intensitet 2', 'exponential with rate 1/2', '... med middelværdi 3'."""
    out = []
    pre = rf"{_EXP_WORD}[^.;\n]{{0,30}}?"
    for p, is_mean in ((rf"{pre}{_RATE_LABEL}\s*(?:er|is|=|lig med|pa|på|of)?\s*(?:(?:λ|lambda)\s*=\s*)?(?P<v>{NUM})", False),
                       (rf"{pre}{_MEAN_LABEL}\s*(?:er|is|=|lig med|pa|på|of)?\s*(?P<v>{NUM})", True),
                       (rf"\b(?:exponential|eksponential)\s*\(\s*(?:(?:λ|lambda)\s*=\s*)?(?P<v>{NUM})\s*\)", False)):
        for m in re.finditer(p, text, re.IGNORECASE):
            v = num_value(m.group("v"))
            if v <= 0 or any(d.start <= m.start() < d.start + len(d.quote) for d in out):
                continue
            out.append(Dist("exponential", {"lambda": 1 / v if is_mean else v}, m.group(0), m.start()))
    return out


def parse_poisson(text: str) -> list[Dist]:
    out = []
    pats = [rf"poisson\w*[^.;\n]{{0,30}}?(?:parameter(?:en)?|middelv(?:æ|ae)rdi(?:en)?|mean|λ|lambda|μ|mu)\s*(?:er|is|=|lig med|pa|på|of)?\s*(?:(?:λ|μ)\s*=\s*)?(?P<v>{NUM})",
            rf"\bPoisson\s*\(\s*(?P<v>{NUM})\s*\)"]
    for p in pats:
        for m in re.finditer(p, text, re.IGNORECASE):
            v = num_value(m.group("v"))
            if v > 0 and not any(d.start <= m.start() < d.start + len(d.quote) for d in out):
                out.append(Dist("poisson", {"mu": v}, m.group(0), m.start()))
    return out


def parse_support_1d(fragment: str, var: str = "x") -> tuple[sp.Expr, sp.Expr, str] | None:
    """'0 < x < 1', '0 ≤ x ≤ 2', 'x > 0', 'x ≥ 0' at the start of ``fragment`` (within 40 chars)."""
    v = rf"\b{var}\b"
    m = re.match(rf"[^<>≤≥\n]{{0,40}}?(?P<q>(?P<a>{NUM_DOT})\s*(?:{LE}|{LT})\s*{v}\s*(?:{LE}|{LT})\s*(?P<b>{NUM_DOT}|∞|oo))",
                 fragment, re.IGNORECASE)
    if m:
        b = sp.oo if m.group("b") in ("∞", "oo") else num_value(m.group("b"))
        return num_value(m.group("a")), b, m.group("q")
    m = re.match(rf"[^<>≤≥\n]{{0,40}}?(?P<q>{v}\s*(?:>=|≥|>|⩾)\s*(?P<a>{NUM_DOT}))", fragment, re.IGNORECASE)
    if m:
        return num_value(m.group("a")), sp.oo, m.group("q")
    return None


def parse_density_1d(text: str, name: str = r"f(?:_?\{?X\}?)?") -> Dist | None:
    """'f(x) = 2x for 0 < x < 1' (also f_X(x)); only when both formula and support are readable."""
    for m in re.finditer(rf"\b{name}\s*\(\s*x\s*\)\s*=\s*(?P<e>.+?){EXPR_STOP}", text):
        expr = safe_expr(m.group("e"), {"x": X})
        sup = parse_support_1d(text[m.end():m.end() + 60])
        if expr is not None and sup is not None:
            a, b, q = sup
            return Dist("density", {"a": a, "b": b}, m.group(0).strip(), m.start(), density=expr, support_quote=q)
    return None


def fmt(v: sp.Expr) -> str:
    return sp.latex(v)


# ---------------------------------------------------------------- the template

PITMAN_4_4 = Ref("Pitman section 4.4, Change of variable")

_Y_DEF = rf"\b(?P<n>[UVWYZ])\s*=\s*(?P<e>[^=\n]*?[xX][^=\n]*?){EXPR_STOP}"


def _x_distribution(text: str) -> tuple[list[Dist], list[str]]:
    found = parse_uniform(text) + parse_exponential(text)
    d = parse_density_1d(text)
    if d:
        found.append(d)
    return found, []


def _fx(dist_kind: str, g: dict[str, Given]) -> tuple[sp.Expr, sp.Expr, sp.Expr]:
    if dist_kind == "uniform":
        a, b = g["a"].value, g["b"].value
        return 1 / (b - a), a, b
    if dist_kind == "exponential":
        lam = g["lambda"].value
        return lam * sp.exp(-lam * X), sp.Integer(0), sp.oo
    return g["f_X(x)"].value, g["a"].value, g["b"].value


def _transform(fx: sp.Expr, a: sp.Expr, b: sp.Expr, gx: sp.Expr):
    """(inverse h(y), y-support, f_Y(y)) when g is strictly monotone on (a, b), else None."""
    dg = sp.diff(gx, X)
    inner = sp.Interval.open(a, b)
    try:
        zeros = sp.solveset(sp.Eq(dg, 0), X, inner)
        if zeros != sp.S.EmptySet:
            return None
        mid = (a + b) / 2 if b != sp.oo else a + 1
        sign = sp.sign(dg.subs(X, mid))
        if sign == 0 or not dg.subs(X, mid).is_real:
            return None
        cands = sp.solve(sp.Eq(Y, gx), X)
        gm = gx.subs(X, mid)
        inv = [h for h in cands if sp.simplify(h.subs(Y, gm) - mid) == 0]
        if len(inv) != 1:
            return None
        h = inv[0]
        ga, gb = sp.limit(gx, X, a, "+"), sp.limit(gx, X, b, "-")
        lo, hi = (ga, gb) if sign > 0 else (gb, ga)
        fy = sp.simplify(fx.subs(X, h) * sign * sp.diff(h, Y))
    except Exception:  # noqa: BLE001 - sympy could not do it: not a clean case
        return None
    if fy.has(sp.nan, sp.zoo) or not lo.is_comparable or not hi.is_comparable:
        return None
    return h, (lo, hi), fy


def extract(text: str) -> Extraction:
    ex = Extraction(asked=r"f_Y(y)", asked_meaning="density of Y = g(X)")
    dists, _ = _x_distribution(text)
    ydefs = [(m, safe_expr(m.group("e"), {"x": X})) for m in re.finditer(_Y_DEF, text)]
    ydefs = [(m, e) for m, e in ydefs if e is not None and e.has(X)]
    if len(dists) != 1:
        ex.notes.append(f"Found {len(dists)} readable distributions for X; read the density f_X(x) and its "
                        "support (the interval where f_X > 0) from the text.")
    if len(ydefs) != 1:
        ex.notes.append("Could not read the transformation Y = g(X) unambiguously (exponents and fractions "
                        "copied from a PDF are often garbled); read g from the text.")
    if ex.notes:
        return ex
    d, (m, gx) = dists[0], ydefs[0]
    if d.kind == "uniform":
        ex.givens += [Given("a", d.params["a"], "left end of the support of X", d.quote),
                      Given("b", d.params["b"], "right end of the support of X", d.quote)]
    elif d.kind == "exponential":
        ex.givens.append(Given("lambda", d.params["lambda"], "rate of the exponential X (support x > 0)", d.quote))
    else:
        ex.givens += [Given("f_X(x)", d.density, "density of X on its support", d.quote),
                      Given("a", d.params["a"], "left end of the support of X", d.support_quote),
                      Given("b", d.params["b"], "right end of the support of X", d.support_quote)]
    ex.givens.append(Given("g(x)", gx, f"the transformation {m.group('n')} = g(X)", m.group(0).strip()))
    ex.asked = rf"f_{m.group('n')}(y)"
    g = {gv.symbol: gv for gv in ex.givens}
    fx, a, b = _fx(d.kind, g)
    if _transform(fx, a, b, gx) is None:
        ex.notes.append("g is not strictly monotone on the support of X (or has no clean inverse): use the "
                        "cdf method F_Y(y) = P(g(X) <= y) and differentiate, or sum over the inverse branches.")
        return ex
    ex.givens.append(Given("X distribution", None, d.kind, d.quote, Origin.METHOD_TEMPLATE))
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    kind = g["X distribution"].meaning
    fx, a, b = _fx(kind, g)
    gx = g["g(x)"].value
    h, (lo, hi), fy = _transform(fx, a, b, gx)
    dh = sp.diff(h, Y)
    return [
        Step("Density and support of X.", r"f_X(x),\quad a < x < b",
             rf"f_X(x) = {fmt(fx)},\quad {fmt(a)} < x < {fmt(b)}"),
        Step("g is strictly monotone on the support (g' does not change sign), so invert y = g(x).",
             r"x = g^{-1}(y)", rf"g(x) = {fmt(gx)} \;\Rightarrow\; x = {fmt(h)}"),
        Step("Support of Y: the image of the support of X.", r"g(a),\ g(b)",
             rf"{fmt(lo)} < y < {fmt(hi)}"),
        Step("Derivative of the inverse.", r"\frac{d}{dy} g^{-1}(y)", rf"\frac{{dx}}{{dy}} = {fmt(dh)}"),
        Step("Change of variable formula.", r"f_Y(y) = f_X\!\left(g^{-1}(y)\right)\left|\frac{d}{dy}g^{-1}(y)\right|",
             rf"f_Y(y) = {fmt(fy)},\quad {fmt(lo)} < y < {fmt(hi)}\ (0\ \text{{otherwise}})", fy),
    ]


TEMPLATE = MethodTemplate(
    id="transform.change_of_variable",
    topic_code="4.4",
    name_en="Density of a function of X (change of variable)",
    name_da="Tæthed af en funktion af X (variabelskift)",
    triggers=(
        Trigger(r"\b(taethed\w*|density|densitet\w*)\b.{0,60}\b[uvwyz] ?= ?", 2.0, "asks for the density of a new variable Y = g(X)"),
        Trigger(r"\b[uvwyz] ?= ?(e\^|exp|log|ln|sqrt|1 ?/ ?x|x ?\^|x2|x3|-x)", 1.5, "Y defined as a function of X"),
        Trigger(r"\b(variabelskift|change of variables?|transformation|transformere\w*)\b", 2.0, "'change of variable' wording"),
        Trigger(r"\b(taethed\w*|density)\b", 0.5, "mentions a density"),
        Trigger(r"\bf_?y ?\(y\)", 1.5, "f_Y(y) appears"),
    ),
    recognise=(
        "X has a known density and a new variable Y = g(X) is defined from it.",
        "The question asks for the density (or distribution) of Y.",
    ),
    method=(
        "Write down f_X(x) and the support of X (where f_X > 0).",
        "Check that g is strictly monotone on that support; if not, use the cdf method instead: "
        "F_Y(y) = P(g(X) <= y), solve the inequality for X, then differentiate.",
        "Solve y = g(x) for x = g^{-1}(y) and find the support of Y as the image of the support of X.",
        "Apply f_Y(y) = f_X(g^{-1}(y)) |d g^{-1}(y)/dy| and state the support of Y.",
        "Sanity check: f_Y must integrate to 1 over the support of Y.",
    ),
    formulas=(
        Formula("Change of variable (one-to-one g)",
                r"f_Y(y) = f_X\!\left(g^{-1}(y)\right)\left|\frac{d}{dy}g^{-1}(y)\right| = \frac{f_X(x)}{|g'(x)|}\Big|_{x=g^{-1}(y)}",
                (PITMAN_4_4,), "g strictly increasing or decreasing on the support of X"),
        Formula("Many-to-one g", r"f_Y(y) = \sum_{x:\,g(x)=y} \frac{f_X(x)}{|g'(x)|}", (PITMAN_4_4,)),
        Formula("Linear change", r"Y = aX + b:\quad f_Y(y) = \frac{1}{|a|} f_X\!\left(\frac{y-b}{a}\right)", (PITMAN_4_4,)),
        Formula("Cdf method", r"F_Y(y) = P(g(X) \le y),\qquad f_Y(y) = F_Y'(y)", (PITMAN_4_4,)),
    ),
    traps=(
        "Forgetting the absolute value of the Jacobian |dx/dy| (a decreasing g gives a negative derivative).",
        "Forgetting to transform the support: the answer is incomplete without the range of y.",
        "Using the formula when g is not one-to-one (e.g. Y = X^2 with X on (-1, 1)): sum over both branches.",
        "Substituting y into f_X directly instead of x = g^{-1}(y).",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_4_4,),
)
