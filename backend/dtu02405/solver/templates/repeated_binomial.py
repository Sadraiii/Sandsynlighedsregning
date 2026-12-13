"""P(X = k), P(X >= k), ... for X ~ binomial(n, p) (Pitman 2.1).

Also holds small text helpers shared by the basic templates of chapters 1-2
(question sentence, integer counts, 'at least k' targets, clause regions, polarity).
"""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from ..quantities import Quantity, find_quantities, normalise
from ._helpers import has_cue, probabilities, sentences

PITMAN_2_1 = Ref("Pitman section 2.1, The binomial distribution")

# ---------------------------------------------------------------- shared helpers

QUESTION_CUES = [
    r"\bhvad er\b", r"\bhvad\b", r"\bfind\b", r"\bberegn", r"\bbestem", r"\bangiv", r"\bhvor mange\b",
    r"\bwhat\b", r"\bcompute\b", r"\bcalculate\b", r"\bdetermine\b", r"\bhow many\b",
    r"\bsandsynligheden for\b", r"\bprobability (that|of)\b",
]
# Words that flip the event (asked about failure while the given is about success, or vice versa).
NEGATIVE_CUES = [r"\bikke\b", r"\bnot\b", r"\bfejl", r"\bsvigt", r"\bdefekt", r"\bfail", r"\bbroken\b",
                 r"\bdefective\b", r"\bnegativ"]
_LABEL_WORDS = {"sporgsmal", "opgave", "question", "problem", "spm", "side", "page", "delopgave"}
_CLAUSE_SEP = re.compile(r",|;|:|\b(?:og|and|mens|while|whereas|but|men)\b", re.IGNORECASE)

RELATIONS: list[tuple[str, str]] = [  # checked in order on the normalised text just before the number
    ("le", r"(hojst|hoejst|hoyst|at most|no more than|not more than|ikke flere end|ikke mere end)$"),
    ("ge", r"(mindst|i det mindste|at least|no fewer than|not fewer than|not less than)$"),
    ("gt", r"(mere end|flere end|more than)$"),
    ("lt", r"(faerre end|mindre end|fewer than|less than)$"),
    ("eq", r"(praecis|praecist|netop|eksakt|exactly|precisely)$"),
]
REL_LATEX = {"eq": "=", "ge": r"\ge", "le": r"\le", "gt": ">", "lt": "<"}
REL_MEANING = {"eq": "asked event: exactly k (X = k)", "ge": "asked event: at least k (X >= k)",
               "le": "asked event: at most k (X <= k)", "gt": "asked event: more than k (X > k)",
               "lt": "asked event: fewer than k (X < k)", "between": "asked event: a <= X <= b (inclusive)"}
MEANING_REL = {v: k for k, v in REL_MEANING.items()}


def question_span(text: str) -> tuple[int, int]:
    """The sentence that asks the question: last one with '?', else last with a question cue, else last."""
    spans = sentences(text) or [(0, len(text))]
    for a, b in reversed(spans):
        if "?" in text[a:b]:
            return a, b
    for a, b in reversed(spans):
        if has_cue(text[a:b], QUESTION_CUES):
            return a, b
    return spans[-1]


def sentence_span(text: str, pos: int) -> tuple[int, int]:
    for a, b in sentences(text):
        if a <= pos < b:
            return a, b
    return 0, len(text)


def integers(text: str) -> list[Quantity]:
    """Integer counts in the text, without labels like 'Spørgsmål 3' / 'Opgave 2'."""
    out = []
    for q in find_quantities(text):
        if q.kind != "integer":
            continue
        before = normalise(text[max(0, q.start - 20):q.start]).split()
        if before and before[-1].strip("(.:") in _LABEL_WORDS:
            continue
        out.append(q)
    return out


def cue_quote(text: str, start: int, q: Quantity, cue_norm: str) -> str:
    """Exact substring of ``text`` covering the cue words before ``q`` and ``q`` itself."""
    nwords = len(cue_norm.split())
    words = list(re.finditer(r"\S+", text[start:q.start]))
    a = start + words[-nwords].start() if len(words) >= nwords else q.start
    return text[a:q.end]


def relation_of(text: str, start: int, q: Quantity) -> tuple[str, str] | None:
    """('ge', quote) if the words right before ``q`` (from ``start``) say 'at least' etc."""
    prefix = normalise(text[start:q.start])
    for rel, pat in RELATIONS:
        m = re.search(pat, prefix)
        if m:
            return rel, cue_quote(text, start, q, m.group(1))
    return None


def count_targets(text: str, ints: list[Quantity]) -> list[tuple[str, Quantity, str]]:
    """Integers in the question sentence preceded by 'mindst/højst/præcis/...': (relation, quantity, quote)."""
    a, b = question_span(text)
    out = []
    for q in ints:
        if a <= q.start < b:
            r = relation_of(text, a, q)
            if r:
                out.append((r[0], q, r[1]))
    return out


def region(text: str, q: Quantity, quantities: list[Quantity]) -> str:
    """The clause that 'owns' ``q``: its sentence, cut at clause separators between it and its neighbours."""
    sa, sb = sentence_span(text, q.start)
    inside = [p for p in quantities if sa <= p.start < sb]
    prev = [p for p in inside if p.end <= q.start]
    nxt = [p for p in inside if p.start >= q.end]
    left, right = sa, sb
    if prev:
        p = prev[-1]
        m = _CLAUSE_SEP.search(text, p.end, q.start)
        left = m.start() if m else p.end
    if nxt:
        n = nxt[0]
        seps = list(_CLAUSE_SEP.finditer(text, q.end, n.start))
        right = seps[-1].start() if seps else n.start
    return text[left:right]


def polarity(fragment: str) -> bool:
    """True if the fragment talks about a negative/failure event."""
    return has_cue(fragment, NEGATIVE_CUES)


def binom_pmf(n, p, j):
    return sp.binomial(n, j) * p**j * (1 - p)**(n - j)


def k_range(rel: str, k: int, n: int, k2: int | None = None) -> list[int]:
    return {"eq": [k], "ge": list(range(k, n + 1)), "le": list(range(0, k + 1)),
            "gt": list(range(k + 1, n + 1)), "lt": list(range(0, k)),
            "between": list(range(k, (k2 if k2 is not None else k) + 1))}[rel]


# ---------------------------------------------------------------- template

TRIALS_CUES = r"(gange|kast|forsog|times|trials|tosses|rolls|throws|uafhaengige|independent)"


def extract(text: str) -> Extraction:
    ex = Extraction(asked=r"P(X \in \text{asked set})",
                    asked_meaning="probability for the number of successes X in n independent trials")
    probs = probabilities(text)
    ints = integers(text)
    targets = count_targets(text, ints)
    if len(probs) != 1:
        ex.notes.append(f"Found {len(probs)} probabilities ({', '.join(q.text for q in probs) or 'none'}); "
                        "a binomial question needs exactly one success probability p. Read p from the text.")
    if len(targets) != 1:
        ex.notes.append("Could not find exactly one count in the question with 'mindst/højst/præcis' "
                        "('at least/at most/exactly') before it. Read k and the asked event from the text "
                        "(a count written as a word, like 'én', is not read automatically).")
    rest = [q for q in ints if not targets or q is not targets[0][1]]
    if len(rest) != 1:
        ex.notes.append(f"Found {len(rest)} candidate numbers of trials n "
                        f"({', '.join(q.text for q in rest) or 'none'}); read n from the text.")
    if ex.notes:
        return ex
    p, (rel, kq, kquote), nq = probs[0], targets[0], rest[0]
    n, k = int(nq.value), int(kq.value)
    if k > n or n < 1:
        ex.notes.append(f"Read k = {k} and n = {n}, but k must be at most n; check the text.")
        return ex
    if polarity(text[slice(*sentence_span(text, p.start))]) != polarity(text[slice(*question_span(text))]):
        ex.notes.append("The given probability and the question seem to talk about opposite events "
                        "(e.g. 'defekt' vs 'virker'). Decide which event is the 'success' and use p or 1 - p.")
        return ex
    ex.givens = [
        Given("n", nq.value, "number of independent trials", nq.text),
        Given("p", p.value, "success probability in each trial", p.text),
        Given("k", kq.value, REL_MEANING[rel], kquote),
    ]
    ex.asked = rf"P(X {REL_LATEX[rel]} {k})"
    ex.asked_meaning = f"probability that the number of successes is {REL_MEANING[rel].split(': ')[1]}"
    ex.complete = True
    ex.notes.append("Check that the trials are independent with the same p (otherwise this is not binomial).")
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    n, p, k = int(g["n"].value), sp.nsimplify(g["p"].value), int(g["k"].value)
    rel = MEANING_REL[g["k"].meaning]
    js = k_range(rel, k, n)
    comp = [j for j in range(n + 1) if j not in js]
    use_comp = len(comp) < len(js)
    sym = rf"P(X {REL_LATEX[rel]} {k})"
    terms = comp if use_comp else js

    def sub(j):
        return rf"\binom{{{n}}}{{{j}}} \left({sp.latex(p)}\right)^{{{j}}} \left({sp.latex(1 - p)}\right)^{{{n - j}}}"
    shown = " + ".join(sub(j) for j in terms[:4]) + (r" + \cdots" if len(terms) > 4 else "")
    total = sp.nsimplify(sum(binom_pmf(n, p, j) for j in terms))
    result = sp.nsimplify(1 - total) if use_comp else total
    steps = [
        Step("Name the variable: X = number of successes in n independent trials, each with success "
             "probability p, so X ~ binomial(n, p).", rf"X \sim \text{{binomial}}({n}, {sp.latex(p)})",
             origin=Origin.METHOD_TEMPLATE),
        Step("Binomial probabilities.", r"P(X = j) = \binom{n}{j} p^j (1-p)^{n-j}", origin=Origin.METHOD_TEMPLATE),
    ]
    if use_comp:
        steps.append(Step("Fewer terms via the complement.",
                          rf"{sym} = 1 - \sum_{{j \notin A}} P(X = j)", rf"{sym} = 1 - \left({shown}\right)"))
    else:
        steps.append(Step("Add the probabilities of the values in the asked event.",
                          rf"{sym} = \sum_{{j}} P(X = j)", rf"{sym} = {shown}"))
    steps.append(Step("Compute.", sym, rf"{sym} = {sp.latex(result)}", result))
    return steps


TEMPLATE = MethodTemplate(
    id="repeated.binomial",
    topic_code="2.1",
    name_en="Binomial distribution (k successes in n trials)",
    name_da="Binomialfordelingen (k succeser i n forsøg)",
    triggers=(
        Trigger(r"\bbinomial", 3.0, "'binomialfordelt' / 'binomial'"),
        Trigger(r"\b(uafhaengige|independent)\b.{0,40}\b(forsog|kast|gange|trials|tosses|times)\b", 2.0,
                "n independent trials"),
        Trigger(r"\b(mindst|hojst|praecis|netop|at least|at most|exactly)\s+\d+\b", 1.5,
                "asks for a count: 'mindst/højst/præcis k'"),
        Trigger(rf"\b\d+\s+{TRIALS_CUES}\b", 1.0, "a number of trials ('10 kast', '20 gange')"),
        Trigger(r"\bmed tilbagelaegning\b|\bwith replacement\b", 1.0, "with replacement"),
        Trigger(r"\b(mont|terning|coin|die|dice|plat|krone)\b", 0.5, "coins or dice"),
    ),
    recognise=(
        "The same experiment is repeated n times independently, with the same success probability p each time.",
        "The question asks for the number of successes: exactly k, at least k or at most k.",
    ),
    method=(
        "Name the variable: X = number of successes; say what a 'success' is.",
        "Read n (number of trials) and p (success probability per trial) from the text.",
        "Write the asked event as a set of values of X (e.g. X ≥ 3 is {3, ..., n}).",
        "Use P(X = j) = C(n, j) p^j (1-p)^(n-j) and add over the set; use the complement if it has fewer terms.",
        "Insert the numbers and compute.",
    ),
    formulas=(
        Formula("Binomial probabilities", r"P(X = k) = \binom{n}{k} p^k (1-p)^{n-k}", (PITMAN_2_1,),
                "n independent trials, same p, k = 0, ..., n"),
        Formula("Complement", r"P(X \ge k) = 1 - \sum_{j=0}^{k-1} P(X = j)", (PITMAN_2_1,)),
    ),
    traps=(
        "Forgetting the binomial coefficient C(n, k): the k successes can be in any of the trials.",
        "'At least k' includes k itself; 'more than k' does not.",
        "Using the binomial when sampling without replacement from a small population (that is hypergeometric).",
        "Using p for the wrong event: if p is the chance of failure and successes are asked, use 1 - p.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_2_1,),
)
