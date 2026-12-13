"""E(X), Var(X), P(X in A) from a given probability table (Pitman 3.1-3.3)."""
from __future__ import annotations

import bisect
import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from .dist_poisson import (NUM, SNUM, Doc, Hit, asked_given, check_leftover, event_latex, event_of, event_givens,
                           nmap, resolve_asked, to_value)

PITMAN_3_1 = Ref("Pitman section 3.1, Introduction (distribution of a random variable)")
PITMAN_3_2 = Ref("Pitman section 3.2, Expectation")
PITMAN_3_3 = Ref("Pitman section 3.3, Standard deviation and normal approximation")

PAIR = rf"p\s?\(\s?[a-z]\s?=\s?({SNUM})\s?\)\s?=\s?({NUM})"
X_ROW = r"^\s?(?:x|k|x_i|x_k|xi|vaerdi\w*|value\w*|udfald|outcome\w*)\s?[:|=&]?\s?"
P_ROW = (r"^\s?(?:p\s?\(\s?[a-z]\s?=\s?(?:x|k|x_i|xi|x_k)\s?\)|p\s?\(\s?(?:x|k)\s?\)|f\s?\(\s?(?:x|k)\s?\)|"
         r"p_?(?:x|k|i)\b|p\b|sandsynlighed\w*|probabilit\w*|ssh)\s?[:|=&]?\s?")
E_X2 = [r"\be\s?[\(\[]\s?x\s?\^\s?2\s?[\)\]]"]


def _row(line: str, label: str) -> tuple[list[str], int] | None:
    """Tokens after the row label (as written) and the label length in the original line, or None."""
    n, idx = nmap(line)
    m = re.match(label, n)
    if not m:
        return None
    start = idx[m.end()] if m.end() < len(idx) else len(line)
    rest = line[start:]
    toks = [t.strip().rstrip(",") for t in re.split(r"[\s|&;]+", rest) if t.strip().rstrip(",")]
    return (toks, start) if len(toks) >= 2 else None


def _table(doc: Doc) -> tuple[list[tuple[Hit, Hit]], list[tuple[int, int]], list[str]]:
    """[(x hit, p hit)], normalised spans of the table, notes."""
    notes: list[str] = []
    pairs: list[tuple[Hit, Hit]] = []
    spans: list[tuple[int, int]] = []
    for m in re.finditer(PAIR, doc.n):
        q = doc.quote(*m.span()).strip()
        pairs.append((Hit((to_value(m.group(1)),), q, m.span()), Hit((to_value(m.group(2)),), q, m.span())))
        spans.append(m.span())
    rows: list[tuple[str, list[str], int, int]] = []
    pos = 0
    for line in doc.text.splitlines(keepends=True):
        for kind, label in (("x", X_ROW), ("p", P_ROW)):
            r = _row(line.rstrip("\n"), label)
            if r:
                rows.append((kind, r[0], pos, pos + len(line.rstrip("\n"))))
                break
        pos += len(line)
    xs = [r for r in rows if r[0] == "x"]
    ps = [r for r in rows if r[0] == "p"]
    if xs or ps:
        if pairs or len(xs) != 1 or len(ps) != 1:
            notes.append("Found table rows that could not be paired (need one row of values x and one row of "
                         "probabilities). Read the table from the text.")
            return [], spans, notes
        (_, xt, xa, xb), (_, pt, pa, pb) = xs[0], ps[0]
        if len(xt) != len(pt):
            notes.append(f"The value row has {len(xt)} entries and the probability row {len(pt)}; read the table.")
            return [], spans, notes
        bad = [t for t in xt + pt if not re.fullmatch(SNUM, Doc(t).n)]
        if bad:
            notes.append(f"Table entries that are not plain numbers ({', '.join(bad)}): an unknown constant "
                         "must first be found from 'the probabilities sum to 1'.")
            return [], spans, notes
        for a, b in ((xa, xb), (pa, pb)):
            i = bisect.bisect_left(doc.idx, a)
            j = bisect.bisect_left(doc.idx, b)
            spans.append((i, j))
        for x, p in zip(xt, pt):
            pairs.append((Hit((to_value(Doc(x).n),), x, (0, 0)), Hit((to_value(Doc(p).n),), p, (0, 0))))
    return pairs, spans, notes


def extract(text: str) -> Extraction:
    doc = Doc(text)
    ex = Extraction(asked=r"E(X) / \mathrm{Var}(X) / P(X \in A)",
                    asked_meaning="a quantity computed from the distribution table of X")
    pairs, tspans, notes = _table(doc)
    ex.notes += notes
    if notes:
        return ex
    if len(pairs) < 2:
        ex.notes.append("Could not find a distribution table: write it as rows 'x: 0 1 2' and "
                        "'P(X=x): 0,2 0,5 0,3', or as P(X = 0) = 0,2, P(X = 1) = 0,5, ...")
        return ex
    xs = [x.values[0] for x, _ in pairs]
    ps = [p.values[0] for _, p in pairs]
    if len(set(xs)) != len(xs):
        ex.notes.append("A value of X appears twice in the table; read the table.")
        return ex
    if any(not 0 <= p <= 1 for p in ps) or sum(ps) != 1:
        ex.notes.append(f"The probabilities read ({', '.join(map(str, ps))}) do not sum to 1 (sum {sum(ps)}); "
                        "a value may be missing or unknown. Read the table from the text.")
        return ex
    qs = doc.question_span()
    e2 = doc.any(E_X2, qs, tspans)
    if e2:
        mom = ("E2", Hit((), doc.quote(*e2.span()).strip(), e2.span()))
        tmp = Extraction()
        ev2, mom2 = resolve_asked(doc, tmp, qs, tspans + [e2.span()], discrete=True)
        if ev2 is not None or mom2 is not None:
            ex.notes.append("The question asks for more than one quantity; read the target from the text.")
            return ex
        ev = None
    else:
        ev, mom = resolve_asked(doc, ex, qs, tspans, discrete=True)
        if ev is None and mom is None:
            return ex
    used = tspans + (list(ev.spans) if ev else [mom[1].span])
    if not check_leftover(doc, ex, qs, used):
        return ex
    for i, (x, p) in enumerate(pairs, 1):
        ex.givens.append(Given(f"x{i}", x.values[0], f"value number {i} of X", x.quote))
        ex.givens.append(Given(f"p{i}", p.values[0], f"P(X = x{i})", p.quote))
    if mom:
        if mom[0] == "E2":
            ex.givens.append(Given("asked", None, "asked quantity: E(X^2)", mom[1].quote, Origin.METHOD_TEMPLATE))
            ex.asked, ex.asked_meaning = "E(X^2)", "expectation of X squared"
        else:
            ex.givens.append(asked_given(*mom))
            ex.asked = {"E": "E(X)", "Var": r"\mathrm{Var}(X)", "SD": r"\mathrm{SD}(X)"}[mom[0]]
            ex.asked_meaning = f"{mom[0]} of X from its table"
    else:
        ex.givens += event_givens(ev)
        ex.asked = f"P({event_latex('X', ev.lo, ev.lo_inc, ev.hi, ev.hi_inc)})"
        ex.asked_meaning = f"probability of the asked event '{ev.quote}'"
    ex.complete = True
    return ex


def _in(x, lo, lo_inc, hi, hi_inc) -> bool:
    if lo is not None and (x < lo or (x == lo and not lo_inc)):
        return False
    if hi is not None and (x > hi or (x == hi and not hi_inc)):
        return False
    return True


def solve(g: dict[str, Given]) -> list[Step]:
    L = sp.latex
    n = max(int(k[1:]) for k in g if re.fullmatch(r"x\d+", k))
    xs = [g[f"x{i}"].value for i in range(1, n + 1)]
    ps = [g[f"p{i}"].value for i in range(1, n + 1)]
    steps = [Step("The table gives the distribution of X: values x_i with probabilities P(X = x_i), sum 1.",
                  r"\sum_i P(X = x_i) = 1", origin=Origin.METHOD_TEMPLATE)]
    mean = sp.nsimplify(sum(x * p for x, p in zip(xs, ps)))
    ex2 = sp.nsimplify(sum(x**2 * p for x, p in zip(xs, ps)))

    def terms(f):
        return " + ".join(f(x, p) for x, p in zip(xs, ps))
    asked = g["asked"].meaning.split(": ")[1] if "asked" in g else None
    if asked is None:
        lo, lo_inc, hi, hi_inc = event_of(g)
        sym = f"P({event_latex('X', lo, lo_inc, hi, hi_inc)})"
        sel = [(x, p) for x, p in zip(xs, ps) if _in(x, lo, lo_inc, hi, hi_inc)]
        res = sp.nsimplify(sum((p for _, p in sel), sp.Integer(0)))
        steps.append(Step("Add the probabilities of the table values inside the event.",
                          rf"{sym} = \sum_{{x_i \in A}} P(X = x_i)",
                          rf"{sym} = " + (" + ".join(L(p) for _, p in sel) or "0")))
        steps.append(Step("Compute.", sym, rf"{sym} = {L(res)}", res))
        return steps
    steps.append(Step("Expectation: sum of value times probability.", r"E(X) = \sum_i x_i P(X = x_i)",
                      rf"E(X) = {terms(lambda x, p: rf'{L(x)} \cdot {L(p)}')} = {L(mean)}", mean))
    if asked.startswith("the expectation"):
        return steps
    steps.append(Step("Second moment.", r"E(X^2) = \sum_i x_i^2 P(X = x_i)",
                      rf"E(X^2) = {terms(lambda x, p: rf'{L(x)}^2 \cdot {L(p)}')} = {L(ex2)}", ex2))
    if asked == "E(X^2)":
        return steps
    var = sp.nsimplify(ex2 - mean**2)
    steps.append(Step("Computing formula for the variance.", r"\mathrm{Var}(X) = E(X^2) - (E X)^2",
                      rf"\mathrm{{Var}}(X) = {L(ex2)} - \left({L(mean)}\right)^2 = {L(var)}", var))
    if asked.startswith("the standard deviation"):
        sd = sp.sqrt(var)
        steps.append(Step("Standard deviation.", r"\mathrm{SD}(X) = \sqrt{\mathrm{Var}(X)}",
                          rf"\mathrm{{SD}}(X) = \sqrt{{{L(var)}}} = {L(sd)}", sd))
    return steps


TEMPLATE = MethodTemplate(
    id="moments.discrete_table",
    topic_code="3.2",
    name_en="Discrete distribution table: E(X), Var(X), P(X in A)",
    name_da="Diskret fordelingstabel: E(X), Var(X), P(X i A)",
    triggers=(
        Trigger(r"\bp\s?\(\s?x\s?=\s?-?\d+\s?\)\s?=\s?\d.{0,40}\bp\s?\(\s?x\s?=\s?-?\d+\s?\)\s?=", 2.5,
                "a list P(X = x) = ..."),
        Trigger(r"\b(tabel|table|fordelingstabel|sandsynlighedsfunktion|probability mass|pmf)\b", 1.5,
                "a table / probability function"),
        Trigger(r"\bp\s?\(\s?x\s?=\s?x\s?\)", 1.5, "a row 'P(X = x)'"),
        Trigger(r"\b(middelvaerdi|varians|spredning|mean|variance|e\s?\(\s?x\s?\))", 0.3, "asks for a moment"),
    ),
    recognise=(
        "The distribution of a discrete X is given as a table (values and probabilities) or a list P(X = x) = ...",
        "Asks for E(X), Var(X), SD(X) or the probability of an event.",
    ),
    method=(
        "Check that the probabilities sum to 1 (find an unknown constant first if there is one).",
        "E(X) = sum x P(X = x).",
        "Var(X) = E(X^2) - (E X)^2 with E(X^2) = sum x^2 P(X = x).",
        "P(X in A) = sum of P(X = x) for the values x in A.",
    ),
    formulas=(
        Formula("Expectation", r"E(X) = \sum_x x\,P(X = x)", (PITMAN_3_2,)),
        Formula("Variance (computing formula)", r"\mathrm{Var}(X) = E(X^2) - (E X)^2", (PITMAN_3_3,)),
        Formula("Probability of an event", r"P(X \in A) = \sum_{x \in A} P(X = x)", (PITMAN_3_1,)),
    ),
    traps=(
        "Var(X) = E(X^2) - (E X)^2, not E(X^2) - E(X).",
        "E(X^2) is not (E X)^2.",
        "Strict vs non-strict inequality matters for a discrete X: P(X < 2) excludes 2.",
        "SD is the square root of Var.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_3_1, PITMAN_3_2, PITMAN_3_3),
)
