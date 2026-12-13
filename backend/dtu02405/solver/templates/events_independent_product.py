"""Independent events: P(all) = product, P(at least one) = 1 - product of complements (Pitman 1.4, 1.6).

Two readings are extracted:
* one probability p and a number of trials n: P(all n) = p^n, P(none) = (1-p)^n,
  P(at least one) = 1 - (1-p)^n;
* several probabilities p_1, ..., p_m of different independent events (no count).
"""
from __future__ import annotations

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from ._helpers import has_cue, probabilities
from .repeated_binomial import count_targets, integers, polarity, question_span, sentence_span

PITMAN_1_4 = Ref("Pitman section 1.4, Conditional probability and independence")
PITMAN_1_6 = Ref("Pitman section 1.6, Sequences of events (independent trials)")

AT_LEAST_ONE = [r"\bmindst (en|et|een|1)\b", r"\bi det mindste (en|et)\b", r"\bat least (one|1)\b",
                r"\bone or more\b", r"\ben eller flere\b"]
ALL_CUES = [r"\balle\b", r"\bsamtlige\b", r"\bbegge\b", r"\ball\b", r"\bboth\b", r"\bevery\b", r"\bhver eneste\b"]
NONE_CUES = [r"\bingen\b", r"\bnone\b", r"\bneither\b", r"\bhverken\b", r"\bno one\b", r"\bnot a single\b"]
KIND_MEANING = {"any": "at least one of the events happens", "all": "all of the events happen",
                "none": "none of the events happens"}


def _asked_kind(q: str) -> str | None:
    kinds = [k for k, cues in (("any", AT_LEAST_ONE), ("all", ALL_CUES), ("none", NONE_CUES)) if has_cue(q, cues)]
    return kinds[0] if len(kinds) == 1 else None


def extract(text: str) -> Extraction:
    ex = Extraction(asked=r"P(\text{asked combination})",
                    asked_meaning="probability for a combination of independent events")
    qa, qb = question_span(text)
    qtext = text[qa:qb]
    kind = _asked_kind(qtext)
    if kind is None:
        ex.notes.append("Could not tell whether the question asks for 'at least one' (mindst én), 'all' "
                        "(alle/begge) or 'none' (ingen/hverken). Read it from the question.")
    probs = probabilities(text)
    targets = count_targets(text, integers(text))
    target_ids = {id(q) for _, q, _ in targets}
    ints = [q for q in integers(text) if id(q) not in target_ids]
    if any(not (rel == "ge" and q.value == 1) for rel, q, _ in targets):
        ex.notes.append("The question asks for a count other than 'at least one' (e.g. 'mindst 2'); "
                        "that is a binomial question.")
    if not has_cue(text, [r"\buafhaengig", r"\bindependent"]):
        ex.notes.append("The text does not say the events are independent (uafhængige); the product rule "
                        "needs independence. Check the text before using it.")
    if not probs:
        ex.notes.append("Found no probability in the text; read the probability of each event.")
    qneg = polarity(qtext)
    if any(polarity(text[slice(*sentence_span(text, p.start))]) != qneg for p in probs):
        ex.notes.append("A given probability and the question seem to be about opposite events (e.g. "
                        "'virker' vs 'fejler'); decide which event is meant and use p or 1 - p.")
    if ex.notes:
        return ex
    if len(probs) == 1 and len(ints) == 1 and ints[0].value >= 2:
        p, nq = probs[0], ints[0]
        ex.givens = [Given("p", p.value, "probability of the event in each independent trial", p.text),
                     Given("n", nq.value, "number of independent trials / events", nq.text)]
    elif len(probs) >= 2 and not ints:
        ex.givens = [Given(f"p_{i}", q.value, f"probability of independent event {i}", q.text)
                     for i, q in enumerate(probs, 1)]
    else:
        ex.notes.append(f"Found {len(probs)} probabilities and {len(ints)} counts "
                        f"({', '.join(q.text for q in probs + ints) or 'none'}); expected either one "
                        "probability with a number of trials, or one probability per event. A count "
                        "written as a word ('to', 'tre') is not read automatically.")
        return ex
    ex.givens.append(Given("asked", None, KIND_MEANING[kind], qtext.strip(), Origin.METHOD_TEMPLATE))
    ex.asked = {"any": r"P(\text{at least one})", "all": r"P(\text{all})", "none": r"P(\text{none})"}[kind]
    ex.asked_meaning = "probability that " + KIND_MEANING[kind]
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    kind = {v: k for k, v in KIND_MEANING.items()}[g["asked"].meaning]
    if "p" in g:
        p, n = sp.nsimplify(g["p"].value), int(g["n"].value)
        ps = [p] * n
        prod_all = rf"\left({sp.latex(p)}\right)^{{{n}}}"
        prod_none = rf"\left(1 - {sp.latex(p)}\right)^{{{n}}}"
        sym_all, sym_none = r"p^n", r"(1-p)^n"
    else:
        ps = [sp.nsimplify(g[k].value) for k in sorted((k for k in g if k.startswith("p_")),
                                                       key=lambda s: int(s[2:]))]
        prod_all = r" \cdot ".join(sp.latex(p) for p in ps)
        prod_none = r" \cdot ".join(rf"\left(1 - {sp.latex(p)}\right)" for p in ps)
        sym_all, sym_none = r"\prod_i p_i", r"\prod_i (1 - p_i)"
    all_v = sp.nsimplify(sp.prod(ps))
    none_v = sp.nsimplify(sp.prod([1 - p for p in ps]))
    steps = [Step("Name the events A_1, ..., A_n; they are independent, so probabilities of intersections "
                  "multiply (also for their complements).",
                  r"P(A_1 \cap \cdots \cap A_n) = P(A_1) \cdots P(A_n)", origin=Origin.METHOD_TEMPLATE)]
    if kind == "all":
        steps.append(Step("All events happen: multiply.", rf"P(\text{{all}}) = {sym_all}",
                          rf"P(\text{{all}}) = {prod_all} = {sp.latex(all_v)}", all_v))
        return steps
    steps.append(Step("None happens: multiply the complements.", rf"P(\text{{none}}) = {sym_none}",
                      rf"P(\text{{none}}) = {prod_none} = {sp.latex(none_v)}", none_v))
    if kind == "any":
        res = sp.nsimplify(1 - none_v)
        steps.append(Step("At least one is the complement of none.",
                          r"P(\text{at least one}) = 1 - P(\text{none})",
                          rf"P(\text{{at least one}}) = 1 - {sp.latex(none_v)} = {sp.latex(res)}", res))
    return steps


TEMPLATE = MethodTemplate(
    id="events.independent_product",
    topic_code="1.4",
    name_en="Independent events (product rule, at least one)",
    name_da="Uafhængige hændelser (produktreglen, mindst én)",
    triggers=(
        Trigger(r"\buafhaengig|\bindependent", 2.0, "'uafhængige' / 'independent'"),
        Trigger(r"\b(mindst|i det mindste) (en|et|een)\b|\bat least one\b", 1.5, "asks for 'at least one'"),
        Trigger(r"\b(alle|samtlige|all)\b.{0,40}\b(virker|fungerer|work|succeed|lykkes)\b", 1.0,
                "asks for 'all work'"),
        Trigger(r"\b(komponent|component|system|serie|series|parallel)", 1.0, "components / systems"),
        Trigger(r"\b(ingen|none|neither|hverken)\b", 0.5, "asks for 'none'"),
    ),
    recognise=(
        "Several events (or repeated trials) are stated to be independent, each with a known probability.",
        "The question asks for all of them, none of them, or at least one of them.",
    ),
    method=(
        "Name the events A_1, ..., A_n and write down P(A_i) for each.",
        "Independence means P(A_1 ∩ ... ∩ A_n) = P(A_1)···P(A_n); the complements are independent too.",
        "Define the target: 'all' is the intersection, 'none' is the intersection of the complements.",
        "For 'at least one', use the complement: P(at least one) = 1 − P(none) = 1 − ∏(1 − p_i).",
        "Insert the numbers and compute.",
    ),
    formulas=(
        Formula("Product rule for independent events", r"P(A_1 \cap \cdots \cap A_n) = \prod_{i=1}^n P(A_i)",
                (PITMAN_1_4,), "A_1, ..., A_n mutually independent"),
        Formula("At least one", r"P(A_1 \cup \cdots \cup A_n) = 1 - \prod_{i=1}^n \bigl(1 - P(A_i)\bigr)",
                (PITMAN_1_6,), "A_1, ..., A_n mutually independent"),
        Formula("n trials, same p", r"P(\text{at least one success in } n) = 1 - (1-p)^n", (PITMAN_1_6,)),
    ),
    traps=(
        "Adding the probabilities for 'at least one' (p_1 + p_2 + ...) counts overlaps twice and can exceed 1.",
        "Writing 1 − p^n instead of 1 − (1 − p)^n for 'at least one'.",
        "Using the product rule for events that are not independent (e.g. drawing without replacement).",
        "Mixing up the event and its complement: if the text gives the chance a part works and asks for failure, use 1 − p.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_1_4, PITMAN_1_6),
)
