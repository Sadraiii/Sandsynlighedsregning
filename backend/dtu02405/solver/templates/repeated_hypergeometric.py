"""Sampling without replacement: the hypergeometric distribution (Pitman 2.5).

A population of N items holds G 'good' ones (the kind the question counts);
n are drawn without replacement; X = number of good ones in the sample.
"""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from ..quantities import Quantity, normalise
from ._helpers import has_cue
from .repeated_binomial import MEANING_REL, REL_LATEX, REL_MEANING, count_targets, integers, k_range

PITMAN_2_5 = Ref("Pitman section 2.5, Random sampling (sampling without replacement)")

DRAW_CUES = [r"\budtraek", r"\btraek", r"\bvaelg", r"\budvaelg", r"\btages\b", r"\budtages\b", r"\bdrawn?\b",
             r"\bchos", r"\bselect", r"\bsample", r"\bstikprove", r"\buden tilbagelaegning\b",
             r"\bwithout replacement\b", r"\bdeal"]
WITH_REPLACEMENT = [r"\bmed tilbagelaegning\b", r"\bwith replacement\b"]

# "4 røde og 6 hvide", "4 red and 6 white"
_TWO_KINDS = re.compile(r"(?<![\d.,/])(\d+)\s+(\w+)(?:\s+\w+)?\s*(?:,|\s)\s*(?:og|and)\s+(\d+)\s+(\w+)", re.IGNORECASE)
# "10 kugler, hvoraf 4 er røde", "20 people, of whom 8 are women"
_OF_WHICH = re.compile(r"(?<![\d.,/])(\d+)\s+\w+[^.?!]{0,40}?\b(?:hvoraf|heraf|af hvilke|of which|of whom)\s+"
                       r"(\d+)\s+(?:(?:er|are|is|var|were)\s+)?(\w+)", re.IGNORECASE)


def _same_word(a: str, b: str) -> bool:
    a, b = normalise(a), normalise(b)
    return len(a) >= 3 and len(b) >= 3 and a[:3] == b[:3]


def _at(ints: list[Quantity], pos: int) -> Quantity | None:
    return next((q for q in ints if q.start == pos), None)


def extract(text: str) -> Extraction:
    ex = Extraction(asked=r"P(X \in \text{asked set})",
                    asked_meaning="probability for the number of items of the asked kind in the sample")
    if has_cue(text, WITH_REPLACEMENT) and not has_cue(text, [r"\buden tilbagelaegning\b", r"\bwithout replacement\b"]):
        ex.notes.append("The text says 'with replacement' (med tilbagelægning): the draws are independent, "
                        "so this is binomial, not hypergeometric.")
        return ex
    if not has_cue(text, DRAW_CUES):
        ex.notes.append("Could not find a draw / selection in the text; check that a sample is taken.")
        return ex
    ints = integers(text)
    targets = count_targets(text, ints)
    if len(targets) != 1:
        ex.notes.append("Could not find exactly one count in the question with 'mindst/højst/præcis' "
                        "('at least/at most/exactly') before it. Read k and the asked event from the text.")
        return ex
    rel, kq, kquote = targets[0]
    after = re.match(r"\s*(\w+)", text[kq.end:])
    kind_word = after.group(1) if after else ""
    givens: list[Given] = []
    used: list[Quantity] = [kq]
    m2, m1 = _TWO_KINDS.search(text), _OF_WHICH.search(text)
    if m2 and _at(ints, m2.start(1)) and _at(ints, m2.start(3)) and _at(ints, m2.start(1)) is not kq:
        qa, qb = _at(ints, m2.start(1)), _at(ints, m2.start(3))
        hits = [(q, o) for q, w, o in ((qa, m2.group(2), qb), (qb, m2.group(4), qa)) if _same_word(w, kind_word)]
        if len(hits) != 1:
            ex.notes.append(f"Found two kinds ({m2.group(0)!r}) but could not tell which one the question counts "
                            f"('{kind_word}'). Read G (the counted kind) from the text.")
            return ex
        g, b = hits[0]
        givens = [Given("G", g.value, "number of items of the counted kind in the population", g.text),
                  Given("B", b.value, "number of items of the other kind in the population", b.text)]
        used += [g, b]
    elif m1 and _at(ints, m1.start(1)) and _at(ints, m1.start(2)):
        nq, gq = _at(ints, m1.start(1)), _at(ints, m1.start(2))
        if not _same_word(m1.group(3), kind_word):
            ex.notes.append(f"The population is described as {m1.group(0)!r}, but the question counts "
                            f"'{kind_word}'. Read how many of the counted kind there are.")
            return ex
        givens = [Given("N", nq.value, "population size", nq.text),
                  Given("G", gq.value, "number of items of the counted kind in the population", gq.text)]
        used += [nq, gq]
    else:
        ex.notes.append("Could not read the population (e.g. '4 røde og 6 hvide' or '10 kugler, hvoraf 4 er "
                        "røde'). Read the population size N and the number G of the counted kind.")
        return ex
    rest = [q for q in ints if all(q is not u for u in used)]
    if len(rest) != 1:
        ex.notes.append(f"Found {len(rest)} candidates for the sample size n ({', '.join(q.text for q in rest) or 'none'}); "
                        "read how many are drawn. A number written as a word is not read automatically.")
        return ex
    nq = rest[0]
    vals = {gv.symbol: int(gv.value) for gv in givens}
    N = vals.get("N", vals["G"] + vals.get("B", 0))
    n, k = int(nq.value), int(kq.value)
    if not (vals["G"] <= N and n <= N and k <= n):
        ex.notes.append(f"Read N = {N}, G = {vals['G']}, n = {n}, k = {k}, which is inconsistent "
                        "(need G ≤ N, n ≤ N, k ≤ n). Check the text.")
        return ex
    ex.givens = givens + [Given("n", nq.value, "number of items drawn without replacement", nq.text),
                          Given("k", kq.value, REL_MEANING[rel], kquote)]
    ex.asked = rf"P(X {REL_LATEX[rel]} {k})"
    ex.asked_meaning = (f"probability that the number of '{kind_word}' in the sample is "
                        f"{REL_MEANING[rel].split(': ')[1]}")
    ex.complete = True
    if not has_cue(text, [r"\buden tilbagelaegning\b", r"\bwithout replacement\b"]):
        ex.notes.append("The text does not say 'uden tilbagelægning'; drawing several at once counts as "
                        "without replacement. Check that this is the case.")
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    G, n, k = int(g["G"].value), int(g["n"].value), int(g["k"].value)
    N = int(g["N"].value) if "N" in g else G + int(g["B"].value)
    rel = MEANING_REL[g["k"].meaning]
    lo, hi = max(0, n - (N - G)), min(n, G)
    js = [j for j in k_range(rel, k, n) if lo <= j <= hi]
    sym = rf"P(X {REL_LATEX[rel]} {k})"

    def sub(j):
        return rf"\frac{{\binom{{{G}}}{{{j}}}\binom{{{N - G}}}{{{n - j}}}}}{{\binom{{{N}}}{{{n}}}}}"
    total = sp.nsimplify(sum(sp.binomial(G, j) * sp.binomial(N - G, n - j) for j in js) / sp.binomial(N, n))
    shown = " + ".join(sub(j) for j in js[:4]) + (r" + \cdots" if len(js) > 4 else "") if js else "0"
    steps = [
        Step("Name the variable: X = number of items of the counted kind among the n drawn. All subsets of "
             "size n are equally likely.", rf"X \sim \text{{hypergeometric}}(n={n}, N={N}, G={G})",
             origin=Origin.METHOD_TEMPLATE),
        Step("Count: choose j of the G counted items and n - j of the N - G others, out of all C(N, n) samples.",
             r"P(X = j) = \frac{\binom{G}{j}\binom{N-G}{n-j}}{\binom{N}{n}}", origin=Origin.METHOD_TEMPLATE),
    ]
    if "B" in g:
        steps.append(Step("Population size.", r"N = G + B", rf"N = {G} + {N - G} = {N}", sp.Integer(N)))
    steps.append(Step(f"Add over the possible values j in the asked event ({lo} ≤ j ≤ {hi} is possible).",
                      rf"{sym} = \sum_j P(X = j)", rf"{sym} = {shown}"))
    steps.append(Step("Compute.", sym, rf"{sym} = {sp.latex(total)}", total))
    return steps


TEMPLATE = MethodTemplate(
    id="repeated.hypergeometric",
    topic_code="2.5",
    name_en="Sampling without replacement (hypergeometric)",
    name_da="Udtræk uden tilbagelægning (hypergeometrisk fordeling)",
    triggers=(
        Trigger(r"\buden tilbagelaegning\b|\bwithout replacement\b", 3.0, "'uden tilbagelægning' / 'without replacement'"),
        Trigger(r"\bhypergeometrisk|\bhypergeometric", 3.0, "'hypergeometrisk'"),
        Trigger(r"\b(hvoraf|af hvilke|of which|of whom)\s+\d+\b", 1.0, "a population with a sub-group ('hvoraf 4')"),
        Trigger(r"\b(udtraek\w*|traekkes|udvaelges|vaelges|drawn|chosen at random)\b", 1.0, "items drawn"),
        Trigger(r"\b(kugler|kort|balls|cards|urne|urn|lotteri|lottery)\b", 0.5, "balls / cards / urns"),
    ),
    recognise=(
        "A fixed population of N items, G of them of one kind, and a sample of n drawn without putting items back.",
        "The question asks for the number of items of that kind in the sample (exactly / at least / at most k).",
    ),
    method=(
        "Name the variable: X = number of the counted kind in the sample.",
        "Read N (population), G (counted kind), n (sample size) and the asked event from the text.",
        "All C(N, n) samples are equally likely, so P(X = j) = C(G, j) C(N−G, n−j) / C(N, n).",
        "Write the asked event as a set of j and add; only j with max(0, n−(N−G)) ≤ j ≤ min(n, G) are possible.",
        "Insert the numbers and compute.",
    ),
    formulas=(
        Formula("Hypergeometric probabilities",
                r"P(X = k) = \frac{\binom{G}{k}\binom{N-G}{n-k}}{\binom{N}{n}}", (PITMAN_2_5,),
                "n draws without replacement from N items, G of the counted kind"),
    ),
    traps=(
        "Using the binomial formula: the draws are not independent when items are not put back.",
        "Forgetting the second factor C(N−G, n−k) for the items of the other kind.",
        "Using the population size of one kind as N instead of the total.",
        "'At least k' includes k itself.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_2_5,),
)
