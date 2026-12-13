"""Minimum and maximum of independent variables (Pitman 4.6).

min of independent exponentials is exponential with the sum of the rates;
P(max <= t) is the product of the cdfs; P(min > t) the product of the survival functions.
"""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from .transform_change_of_variable import (NUM, REL, T, Found, fmt, num_value, parse_exponential,
                                           parse_uniform, rel_norm)

PITMAN_4_6 = Ref("Pitman section 4.6, Order statistics (minimum and maximum)")

_WORD_NUMS = {"to": 2, "tre": 3, "fire": 4, "fem": 5, "seks": 6, "syv": 7, "otte": 8, "ni": 9, "ti": 10,
              "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_INDEP = r"(?:uafh(?:æ|ae)ngige|independent|i\.i\.d\.?|iid)"


def find_count(text: str) -> Found | None:
    """Number of i.i.d. variables: '5 uafhængige', 'three independent', 'X1, ..., X5'."""
    out = []
    for m in re.finditer(rf"\b(?P<n>\d+|{'|'.join(_WORD_NUMS)})\s+(?:\w+\s+)?{_INDEP}", text, re.IGNORECASE):
        w = m.group("n").lower()
        out.append(Found(sp.Integer(_WORD_NUMS.get(w, w)), m.group(0), m.start()))
    for m in re.finditer(r"\bX_?\{?1\}?\s*,\s*(?:\.\.\.|…|\\ldots|\\dots)\s*,\s*X_?\{?(?P<n>\d+)\}?", text):
        out.append(Found(sp.Integer(m.group("n")), m.group(0), m.start()))
    vals = {f.value for f in out}
    return out[0] if len(vals) == 1 and out[0].value >= 2 else None


def find_rate_list(text: str) -> tuple[list[sp.Expr], str] | None:
    """'intensiteter 2 og 3', 'rates 1, 2 and 3', 'parametre henholdsvis 1/2 og 1'."""
    sep = r"(?:\s*,\s+|\s+og\s+|\s+and\s+|\s*&\s*)"
    m = re.search(rf"(?:intensiteter(?:ne)?|rates|parametre(?:ne)?|parameters)\s*(?:er\s+|are\s+|=\s*|:\s*)?"
                  rf"(?:henholdsvis\s+|respectively\s+)?(?:(?:λ|lambda)\w*\s*=\s*)?(?P<l>{NUM}(?:{sep}{NUM})+)",
                  text, re.IGNORECASE)
    if not m:
        return None
    parts = re.split(sep, m.group("l"))
    if any(re.search(r"\d,\d", p) for p in parts) and "," in m.group("l").replace(", ", ""):
        return None
    vals = [num_value(p) for p in parts]
    return (vals, m.group(0)) if all(v > 0 for v in vals) else None


def _target(text: str):
    """(kind min/max, what: P/E, relation, t, quote)."""
    defs = {m.group("s"): m.group("f").lower() for m in
            re.finditer(r"\b(?P<s>[A-Z])\s*=\s*(?P<f>min|max)\w*\s*[({]", text, re.IGNORECASE)
            if m.group("s").isupper()}
    sym = r"(?:min|max)\w*\s*\([^()]*\)" + ("|" + "|".join(map(re.escape, defs)) if defs else "")
    m = re.search(rf"P\s*\(\s*(?P<s>{sym})\s*(?P<r>{REL})\s*(?P<t>{NUM})\s*\)", text, re.IGNORECASE)
    if m:
        s = m.group("s")
        kind = defs.get(s) or s[:3].lower()
        return kind, "P", rel_norm(m.group("r")), num_value(m.group("t")), m.group(0)
    m = re.search(rf"\bE\s*[\[(]\s*(?P<s>{sym})\s*[\])]", text)
    if m:
        s = m.group("s")
        return defs.get(s) or s[:3].lower(), "E", None, None, m.group(0)
    return None


def extract(text: str) -> Extraction:
    ex = Extraction(asked=r"P(\min > t)", asked_meaning="a probability or mean of the minimum / maximum")
    rates = find_rate_list(text)
    exps, unis = parse_exponential(text), parse_uniform(text)
    count = find_count(text)
    tgt = _target(text)
    if rates:
        ex.givens.append(Given("rates", None, "exponential rates " + ", ".join(map(str, rates[0])), rates[1]))
        for i, v in enumerate(rates[0], 1):
            ex.givens.append(Given(f"lambda_{i}", v, f"rate of variable {i}", rates[1]))
        family = "exponential"
    elif len(exps) == 1 and count:
        ex.givens += [Given("n", count.value, "number of i.i.d. variables", count.quote),
                      Given("lambda", exps[0].params["lambda"], "common exponential rate", exps[0].quote)]
        family = "exponential"
    elif len(unis) == 1 and count:
        ex.givens += [Given("n", count.value, "number of i.i.d. variables", count.quote),
                      Given("a", unis[0].params["a"], "left end of the uniform interval", unis[0].quote),
                      Given("b", unis[0].params["b"], "right end of the uniform interval", unis[0].quote)]
        family = "uniform"
    else:
        ex.notes.append("Could not read the variables: give the rates of the independent exponentials "
                        "('intensiteter 2 og 3'), or the number of i.i.d. variables and their distribution.")
        family = None
    if tgt is None:
        ex.notes.append("Could not read the target: write it as P(min(...) > t), P(max(...) <= t), E(min(...)) "
                        "or define M = min(...) and ask P(M > t).")
    if family is None or tgt is None:
        return ex
    kind, what, rel, t, q = tgt
    ex.givens.append(Given("target", None, f"{what}:{kind}:{rel}", q, Origin.METHOD_TEMPLATE))
    if t is not None:
        ex.givens.append(Given("t", t, "threshold in the asked event", q))
    ex.givens.append(Given("family", None, family, ex.givens[0].quote, Origin.METHOD_TEMPLATE))
    ex.asked = (rf"P(\{kind} {rel.replace('<=', r'\le').replace('>=', r'\ge ')} t)" if what == "P"
                else rf"E(\{kind})")
    ex.complete = True
    return ex


def _cdfs(g: dict[str, Given]) -> tuple[list[sp.Expr], sp.Expr, sp.Expr, str]:
    """cdfs F_i(t) on the common support [lo, hi], plus a LaTeX description."""
    if g["family"].meaning == "uniform":
        n, a, b = int(g["n"].value), g["a"].value, g["b"].value
        return [(T - a) / (b - a)] * n, a, b, rf"{n}\ \text{{i.i.d. uniform}}({fmt(a)}, {fmt(b)})"
    if "n" in g:
        n, lam = int(g["n"].value), g["lambda"].value
        return [1 - sp.exp(-lam * T)] * n, sp.Integer(0), sp.oo, rf"{n}\ \text{{i.i.d. exponential}}({fmt(lam)})"
    lams = [g[k].value for k in sorted(k for k in g if k.startswith("lambda_"))]
    return ([1 - sp.exp(-lam * T) for lam in lams], sp.Integer(0), sp.oo,
            r"\text{independent exponentials with rates } " + ", ".join(map(fmt, lams)))


def solve(g: dict[str, Given]) -> list[Step]:
    what, kind, rel = g["target"].meaning.split(":")
    Fs, lo, hi, desc = _cdfs(g)
    steps = [Step("The variables.", r"X_1, \dots, X_n \text{ independent}", desc)]
    if kind == "min":
        surv = sp.simplify(sp.Mul(*[1 - F for F in Fs]))
        steps.append(Step("The minimum exceeds t exactly when every variable does; multiply (independence).",
                          r"P(\min > t) = \prod_i P(X_i > t)", rf"P(\min > t) = {fmt(surv)}"))
        if g["family"].meaning == "exponential":
            tot = sp.nsimplify(sum(-sp.log(1 - F).diff(T) for F in Fs))
            steps.append(Step("So the minimum is exponential with the sum of the rates.",
                              r"\min \sim \text{exponential}(\lambda_1 + \dots + \lambda_n)",
                              rf"\lambda_{{\min}} = {fmt(sp.simplify(tot))}"))
        Fk = 1 - surv
    else:
        Fk = sp.Mul(*Fs)
        steps.append(Step("The maximum is at most t exactly when every variable is; multiply (independence).",
                          r"P(\max \le t) = \prod_i P(X_i \le t)", rf"P(\max \le t) = {fmt(Fk)}"))
    if what == "P":
        t = g["t"].value
        Ft = sp.Integer(0) if t <= lo else (sp.Integer(1) if hi != sp.oo and t >= hi else sp.nsimplify(Fk.subs(T, t)))
        r = Ft if rel.startswith("<") else sp.nsimplify(1 - Ft)
        lat = r"P(\%s \le t)" % kind if rel.startswith("<") else r"P(\%s > t)" % kind
        steps.append(Step("Insert t (for continuous variables < and <= give the same).", lat,
                          rf"{lat.replace('t)', fmt(t) + ')')} = {fmt(r)}", r))
    else:
        e = sp.nsimplify(sp.simplify(lo + sp.integrate(1 - Fk, (T, lo, hi))))
        steps.append(Step("Mean from the tail: for a variable bounded below by lo, E = lo + integral of P(>t).",
                          r"E(M) = \ell + \int_{\ell}^{\infty} P(M > t)\,dt",
                          rf"E(\{kind}) = {fmt(lo)} + \int_{{{fmt(lo)}}}^{{{fmt(hi)}}} \left(1 - ({fmt(Fk)})\right)dt = {fmt(e)}", e))
    return steps


TEMPLATE = MethodTemplate(
    id="transform.min_max",
    topic_code="4.6",
    name_en="Minimum and maximum of independent variables",
    name_da="Minimum og maksimum af uafhængige variable",
    triggers=(
        Trigger(r"\b(minimum|maksimum|maximum|mindste|storste|min ?\(|max ?\()", 2.5, "minimum / maximum of variables"),
        Trigger(r"\b(forst\w*|first|sidste|last) (til at|to) ", 1.0, "'first / last to ...' (min / max of times)"),
        Trigger(r"\b(levetid\w*|lifetime\w*|komponent\w*|component\w*)\b", 0.5, "lifetimes of components"),
        Trigger(r"\b(serie|series|parallel\w*)\b", 1.0, "series / parallel system"),
        Trigger(r"\b(uafhaengige|independent)\b", 0.3, "independent variables"),
    ),
    recognise=(
        "Several independent lifetimes / waiting times; the question concerns the first (min) or last (max) one.",
        "Series system fails at the minimum lifetime, parallel system at the maximum.",
    ),
    method=(
        "Minimum: P(min > t) = product of P(X_i > t) (all must exceed t).",
        "Maximum: P(max <= t) = product of P(X_i <= t) (all must be below t).",
        "For exponentials the minimum is exponential with rate equal to the sum of the rates.",
        "Differentiate the cdf for the density; get the mean from the density or as the integral of P(M > t).",
    ),
    formulas=(
        Formula("Minimum", r"P(\min_i X_i > t) = \prod_i \left(1 - F_i(t)\right)", (PITMAN_4_6,), "X_i independent"),
        Formula("Maximum", r"P(\max_i X_i \le t) = \prod_i F_i(t)", (PITMAN_4_6,), "X_i independent"),
        Formula("Min of exponentials", r"\min_i X_i \sim \text{exponential}(\lambda_1 + \dots + \lambda_n)", (PITMAN_4_6,)),
        Formula("Which one is the minimum", r"P(X_i = \min) = \frac{\lambda_i}{\lambda_1 + \dots + \lambda_n}", (PITMAN_4_6,)),
        Formula("Mean from the tail", r"E(M) = \int_0^\infty P(M > t)\,dt", (PITMAN_4_6,), "M >= 0"),
    ),
    traps=(
        "Multiplying the cdfs for the minimum: for min multiply the survival functions 1 - F_i.",
        "Exponential rate vs mean: 'mean 2' is rate 1/2; the min adds rates, not means.",
        "The max of exponentials is not exponential: E(max(X, Y)) = 1/a + 1/b - 1/(a + b).",
        "The product rule requires independence.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_4_6,),
)
