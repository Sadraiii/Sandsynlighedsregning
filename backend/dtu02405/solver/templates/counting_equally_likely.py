"""Equally likely outcomes: P(A) = #A / #Omega, by counting (Pitman 1.1 and Appendix 1).

Computes automatically for fair six-sided dice (sum of the dice, all different,
all the same); other counting questions get the method and formulas only, with
complete=False.
"""
from __future__ import annotations

import itertools
import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from ..quantities import Quantity, normalise
from ._helpers import has_cue
from .repeated_binomial import REL_LATEX, integers, question_span, relation_of

PITMAN_1_1 = Ref("Pitman section 1.1, Equally likely outcomes")
PITMAN_APP_1 = Ref("Pitman Appendix 1, Counting (permutations and combinations)")

NOT_FAIR = [r"\bskaev", r"\bunfair\b", r"\bbiased\b", r"\bloaded\b", r"\bikke fair\b", r"\bfalsk",
            r"\d+\s*-?\s*sidet", r"\bsided\b", r"\btetraeder", r"\boktaeder", r"\bdodekaeder"]
DIFFERENT = [r"\b(alle|samtlige) .{0,25}\bforskellig", r"\bforskellige (vaerdier|tal|antal ojne|ojental)\b",
             r"\ball .{0,25}\bdifferent\b", r"\bno two .{0,20}\bsame\b"]
SAME = [r"\b(alle|samtlige) .{0,25}\b(samme|ens)\b", r"\ball .{0,25}\bsame\b"]
SUM_MEANING = {"eq": "asked event: the sum equals s", "ge": "asked event: the sum is at least s",
               "le": "asked event: the sum is at most s", "gt": "asked event: the sum is more than s",
               "lt": "asked event: the sum is less than s"}
MEANING_SUM = {v: k for k, v in SUM_MEANING.items()}
_DICE_N = re.compile(r"(?<![\d.,/])(\d+)\s+(?:\w+\s+)?(terning|dice\b|die\b)", re.IGNORECASE)
_THROWS = re.compile(r"(terning|\bdie\b).{0,60}?(?<![\d.,/])(\d+)\s+(gange|times)\b", re.IGNORECASE)


def _dice_count(text: str, ints: list[Quantity]) -> Quantity | None:
    found = []
    for rx, grp in ((_DICE_N, 1), (_THROWS, 2)):
        for m in rx.finditer(text):
            q = next((q for q in ints if q.start == m.start(grp)), None)
            if q is not None:
                found.append(q)
    uniq = {q.start: q for q in found}
    return next(iter(uniq.values())) if len(uniq) == 1 else None


def extract(text: str) -> Extraction:
    ex = Extraction(asked="P(A)", asked_meaning="probability of the asked event, by counting outcomes")
    norm = normalise(text)
    if not re.search(r"\bterning|\bdice\b|\bdie\b", norm):
        ex.notes.append("Automatic counting is only implemented for fair dice. Count the outcomes yourself: "
                        "describe Ω, check the outcomes are equally likely, count #A and #Ω.")
        return ex
    if has_cue(text, NOT_FAIR):
        ex.notes.append("The dice are not ordinary fair six-sided dice; the outcomes are not equally likely "
                        "with 6 faces each. Set up the outcome space from the text.")
        return ex
    ints = integers(text)
    nq = _dice_count(text, ints)
    if nq is None or not 1 <= nq.value <= 6:
        ex.notes.append("Could not read the number of dice / throws as a digit ('2 terninger', 'kastes 3 "
                        "gange'). A number written as a word ('to terninger') is not read automatically.")
        return ex
    qa, qb = question_span(text)
    qtext = text[qa:qb]
    n = int(nq.value)
    ex.givens = [Given("n", nq.value, "number of fair six-sided dice (or throws of one die)", nq.text)]
    kinds = []
    sm = re.search(r"\b(summen|sum)\b", qtext, re.IGNORECASE)
    if sm:
        cands = [q for q in ints if qa + sm.end() <= q.start < qb and q is not nq]
        if len(cands) == 1:
            s = cands[0]
            r = relation_of(text, qa + sm.end(), s)
            rel, quote = r if r else ("eq", s.text)
            if rel in SUM_MEANING:
                kinds.append(("sum", Given("s", s.value, SUM_MEANING[rel], quote)))
    if has_cue(qtext, DIFFERENT):
        kinds.append(("different", Given("event", None, "all dice show different numbers", qtext.strip(),
                                         Origin.METHOD_TEMPLATE)))
    if has_cue(qtext, SAME):
        kinds.append(("same", Given("event", None, "all dice show the same number", qtext.strip(),
                                    Origin.METHOD_TEMPLATE)))
    if len(kinds) != 1:
        ex.givens = []
        ex.notes.append("Could not read one asked event (the sum of the dice, 'alle forskellige' or 'alle ens') "
                        "from the question. Count the favourable outcomes yourself.")
        return ex
    kind, gv = kinds[0]
    ex.givens.append(gv)
    if kind == "sum":
        rel = MEANING_SUM[gv.meaning]
        ex.asked = rf"P(S {REL_LATEX[rel]} {int(gv.value)})"
        ex.asked_meaning = f"probability that the sum S of {n} dice: {gv.meaning.split(': ')[1]}"
    else:
        ex.asked = r"P(\text{" + ("all different" if kind == "different" else "all the same") + "})"
        ex.asked_meaning = "probability that " + gv.meaning
    ex.complete = True
    ex.notes.append("Assumes ordinary fair dice with 6 faces, so all 6^n ordered outcomes are equally likely.")
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    n = int(g["n"].value)
    omega = 6 ** n
    outcomes = list(itertools.product(range(1, 7), repeat=n))
    steps = [Step("Outcome space: ordered n-tuples of faces; with fair dice all are equally likely.",
                  r"\Omega = \{1, \dots, 6\}^n,\quad \#\Omega = 6^n", rf"\#\Omega = 6^{{{n}}} = {omega}",
                  sp.Integer(omega))]
    if "s" in g:
        s = int(g["s"].value)
        rel = MEANING_SUM[g["s"].meaning]
        test = {"eq": lambda t: t == s, "ge": lambda t: t >= s, "le": lambda t: t <= s,
                "gt": lambda t: t > s, "lt": lambda t: t < s}[rel]
        fav = [o for o in outcomes if test(sum(o))]
        event = rf"\{{S {REL_LATEX[rel]} {s}\}}"
        listing = (", ".join("(" + ",".join(map(str, o)) + ")" for o in fav) if len(fav) <= 12 else
                   rf"\text{{{len(fav)} outcomes}}")
        steps.append(Step("Count the favourable outcomes (listed when few).", rf"\#A,\ A = {event}",
                          rf"A = \{{{listing}\}},\ \#A = {len(fav)}", sp.Integer(len(fav))))
        nfav, sym = len(fav), rf"P(S {REL_LATEX[rel]} {s})"
    elif g["event"].meaning.startswith("all dice show different"):
        nfav = sp.ff(6, n)
        factors = r" \cdot ".join(str(6 - i) for i in range(n))
        steps.append(Step("Favourable: ordered choices of n different faces.", r"\#A = 6 \cdot 5 \cdots (6-n+1)",
                          rf"\#A = {factors} = {nfav}", sp.Integer(nfav)))
        sym = r"P(\text{all different})"
    else:
        nfav = 6
        steps.append(Step("Favourable: choose the common face.", r"\#A = 6", r"\#A = 6", sp.Integer(6)))
        sym = r"P(\text{all the same})"
    res = sp.Rational(int(nfav), omega)
    steps.append(Step("Equally likely outcomes: divide.", rf"{sym} = \frac{{\#A}}{{\#\Omega}}",
                      rf"{sym} = \frac{{{nfav}}}{{{omega}}} = {sp.latex(res)}", res))
    return steps


TEMPLATE = MethodTemplate(
    id="counting.equally_likely",
    topic_code="1.1",
    name_en="Equally likely outcomes (counting)",
    name_da="Lige sandsynlige udfald (optælling)",
    triggers=(
        Trigger(r"\blige sandsynlig|\bequally likely\b", 2.5, "'lige sandsynlige' / 'equally likely'"),
        Trigger(r"\b(antal (mader|muligheder|udfald|kombinationer)|number of (ways|outcomes))\b", 2.0,
                "counts outcomes ('antal måder')"),
        Trigger(r"\b(permutation|kombination|combination|binomialkoefficient|fakultet|factorial)\w*", 1.5,
                "permutations / combinations"),
        Trigger(r"\bsummen\b.{0,40}\b(ojne|ojnene|terning)|\bsum of the (dice|two dice)\b", 2.0, "sum of dice"),
        Trigger(r"\b(terning\w*|dice|die)\b", 0.5, "dice"),
        Trigger(r"\b(tilfaeldig raekkefolge|random order|stilles op|line up|sidder|seated)\b", 1.0,
                "random order / arrangements"),
    ),
    recognise=(
        "The experiment has finitely many outcomes that are all equally likely (fair dice, a random order, a random subset).",
        "The question asks for the probability of an event that can be counted.",
    ),
    method=(
        "Describe the outcome space Ω precisely (ordered or unordered, with or without repetition).",
        "Check that all outcomes in Ω are equally likely; ordered tuples usually are.",
        "Define the event A that is asked for and count #A in the same way as #Ω.",
        "Use n^k (ordered, with repetition), n!/(n−k)! (ordered, without), C(n, k) (unordered, without).",
        "P(A) = #A / #Ω; insert the counts and simplify.",
    ),
    formulas=(
        Formula("Equally likely outcomes", r"P(A) = \frac{\#A}{\#\Omega}", (PITMAN_1_1,), "all outcomes equally likely"),
        Formula("Ordered choices without repetition", r"(n)_k = \frac{n!}{(n-k)!}", (PITMAN_APP_1,)),
        Formula("Unordered choices (combinations)", r"\binom{n}{k} = \frac{n!}{k!\,(n-k)!}", (PITMAN_APP_1,)),
    ),
    traps=(
        "Counting unordered sums as outcomes: sums of two dice are not equally likely (7 is more likely than 2).",
        "Counting A ordered and Ω unordered (or the reverse): use the same kind of outcome for both.",
        "Forgetting that (1,2) and (2,1) are different outcomes for two distinguishable dice.",
        "Double counting when a 'favourable' outcome fits several cases.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_1_1, PITMAN_APP_1),
)
