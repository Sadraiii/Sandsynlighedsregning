"""Bayes' rule: P(A_i | B) = P(B | A_i) P(A_i) / sum_j P(B | A_j) P(A_j) (Pitman 1.5)."""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from ..quantities import normalise
from ._helpers import has_cue
from .conditional_total_probability import (OPPOSITE_OUTCOME, PITMAN_1_4, match_group, partition_givens,
                                            read_partition, total_steps)
from .repeated_binomial import question_span

PITMAN_1_5 = Ref("Pitman section 1.5, Bayes' rule")

POSTERIOR_CUES = r"\b(givet at|givet|given that|given|betinget af|conditional on|hvis det (viser sig|oplyses)|" \
                 r"hvis|if|nar|when|det viser sig at|it turns out that)\b"


def _split_question(text: str, qa: int, qb: int) -> tuple[str, str] | None:
    """(conditioning clause, asked part) of the question sentence, using the original text."""
    q = text[qa:qb]
    words = list(re.finditer(r"\S+", q))
    for i, w in enumerate(words):
        tail = normalise(" ".join(x.group(0) for x in words[i:i + 4]))
        if re.match(POSTERIOR_CUES, tail):
            start = w.start()
            comma = q.find(",", start)
            end = comma if comma != -1 else len(q)
            if start > 0 and q[:start].rstrip().endswith(","):
                end = len(q)
            return q[start:end], q[:start] + q[end:]
    return None


def extract(text: str) -> Extraction:
    ex = Extraction(asked=r"P(A_i \mid B)", asked_meaning="probability of group A_i given the observed outcome B")
    qa, qb = question_span(text)
    split = _split_question(text, qa, qb)
    if split is None:
        ex.notes.append("Could not find the observed outcome in the question ('givet at ...' / 'given that ...'). "
                        "Read which outcome B is observed and which group A_i is asked for.")
        return ex
    cond_clause, asked_part = split
    part, notes = read_partition(text, (qa, qb))
    if part is None:
        ex.notes += notes
        return ex
    if has_cue(cond_clause, OPPOSITE_OUTCOME + [r"\bikke\b", r"\bnot\b"]) and \
            not all(has_cue(r, OPPOSITE_OUTCOME) for r in part.cond_regions):
        ex.notes.append("The observed outcome seems to be the opposite of the one the conditional probabilities "
                        "describe (e.g. a negative test); use 1 - P(B | A_i) for each group.")
        return ex
    i = match_group(asked_part, part)
    if i is None:
        ex.notes.append("Could not tell which group the question asks about; read the asked group A_i "
                        "from the question.")
        return ex
    ex.givens = partition_givens(part)
    quote = asked_part.strip() if asked_part.strip() in text else text[qa:qb].strip()
    ex.givens.append(Given("i", sp.Integer(i + 1), "index of the asked group", quote, Origin.METHOD_TEMPLATE))
    ex.asked = rf"P(A_{i + 1} \mid B)"
    ex.asked_meaning = f"probability of group {i + 1} given the outcome B"
    if part.complement_last:
        ex.notes.append(f"The share of the last group, P(A_{len(part.conds)}), is not given; it is 1 minus the others.")
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    i = int(g["i"].value)
    steps, weights, conds, total = total_steps(g)
    num = sp.nsimplify(conds[i - 1] * weights[i - 1])
    res = sp.nsimplify(num / total)
    steps[-1].description = "Denominator, by the law of total probability."
    steps.append(Step("Numerator: the multiplication rule for the asked group.",
                      rf"P(A_{i} \cap B) = P(B \mid A_{i})\,P(A_{i})",
                      rf"P(A_{i} \cap B) = {sp.latex(conds[i - 1])} \cdot {sp.latex(weights[i - 1])} = {sp.latex(num)}",
                      num))
    steps.append(Step("Bayes' rule: divide.", rf"P(A_{i} \mid B) = \frac{{P(B \mid A_{i})P(A_{i})}}{{P(B)}}",
                      rf"P(A_{i} \mid B) = \frac{{{sp.latex(num)}}}{{{sp.latex(total)}}} = {sp.latex(res)}", res))
    return steps


TEMPLATE = MethodTemplate(
    id="conditional.bayes",
    topic_code="1.5",
    name_en="Bayes' rule (posterior probability)",
    name_da="Bayes' formel (posterior sandsynlighed)",
    triggers=(
        Trigger(r"\bbayes", 3.0, "'Bayes'"),
        Trigger(r"\b(givet at|given that)\b.{0,80}\b(positiv|defekt|defective|positive)\w*", 2.0,
                "conditions on the observed outcome ('givet at testen er positiv')"),
        Trigger(r"\b(forkert positiv|falsk positiv|false positive|sensitivitet|sensitivity|specificitet|specificity)\b",
                2.0, "test accuracy wording (false positive, sensitivity)"),
        Trigger(r"\b(testen|test|screening)\b", 0.5, "a diagnostic test"),
        Trigger(r"\b(kommer fra|came from|comes from|stammer fra)\b", 1.0, "asks where an item came from"),
        Trigger(r"\b(givet|given|betinget)\b", 0.5, "'given' wording"),
    ),
    recognise=(
        "The population is split into groups with known shares, and an outcome B has a known probability in each group.",
        "B is observed (positive test, defective item), and the question asks for the probability of a group given B.",
        "The direction is reversed: the text gives P(B | A_i), the question asks P(A_i | B).",
    ),
    method=(
        "Name the events: A_i = the groups, B = the observed outcome.",
        "Translate the numbers: shares are P(A_i), 'of those' numbers are P(B | A_i); a missing share is 1 minus the rest.",
        "The target is P(A_i | B) = P(A_i ∩ B) / P(B).",
        "Numerator by the multiplication rule, denominator by the law of total probability.",
        "Insert the numbers and divide.",
    ),
    formulas=(
        Formula("Bayes' rule", r"P(A_i \mid B) = \frac{P(B \mid A_i)\,P(A_i)}{\sum_j P(B \mid A_j)\,P(A_j)}",
                (PITMAN_1_5,), "A_1, ..., A_m a partition, P(B) > 0"),
        Formula("Law of total probability", r"P(B) = \sum_j P(B \mid A_j)\,P(A_j)", (PITMAN_1_4,)),
    ),
    traps=(
        "Answering P(B | A_i) (e.g. the sensitivity) when P(A_i | B) is asked.",
        "Ignoring the base rate: with a rare condition most positives can be false positives.",
        "Leaving out the remaining group (e.g. healthy people who test positive) from the denominator.",
        "Using a specificity P(negative | healthy) as P(positive | healthy); the false positive rate is 1 minus it.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_1_5, PITMAN_1_4),
)
