"""P(A and B) = P(B | A) P(A): the multiplication rule (Pitman 1.4).

Reference example: exam 17/12/2020, the commuter question, P(B|A)·P(A) = 1/15.
"""
from __future__ import annotations

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from ._helpers import has_cue, probabilities, sentence_of

PITMAN_1_4 = Ref("Pitman section 1.4, Conditional probability and independence")

# Wording that marks a probability as conditional ("of those that ...", "given ...").
CONDITIONAL_CUES = [
    r"\bgivet\b", r"\bgiven\b", r"\bhvis\b", r"\bif\b", r"\bnar\b", r"\bwhen\b",
    r"\bblandt\b", r"\bamong\b", r"\baf de(m|n)?\b", r"\bof (those|the ones)\b", r"\bfor de\b",
    r"\bbetinget\b", r"\bconditional\b",
]
# Wording that asks for both events together.
JOINT_CUES = [r"\bbade\b", r"\bboth\b", r"\bog\b.*\bog\b", r"\bsamtidig\b", r"\band\b"]


def extract(text: str) -> Extraction:
    probs = probabilities(text)
    cond = [q for q in probs if has_cue(sentence_of(text, q), CONDITIONAL_CUES)]
    plain = [q for q in probs if q not in cond]
    ex = Extraction(asked=r"P(A \cap B)", asked_meaning="probability that both A and B happen")
    if len(cond) == 1 and len(plain) == 1:
        a, b = plain[0], cond[0]
        ex.givens = [
            Given("P(A)", a.value, "probability of the first event A", a.text),
            Given("P(B|A)", b.value, "probability of B among the cases where A happens", b.text),
        ]
        ex.complete = True
    else:
        ex.notes.append(
            f"Found {len(probs)} probabilities ({', '.join(q.text for q in probs) or 'none'}); "
            "could not tell which one is P(A) and which is P(B|A). Identify them from the wording: "
            "the conditional one is stated 'of those / given / when ...'.")
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    pa, pba = g["P(A)"].value, g["P(B|A)"].value
    result = sp.nsimplify(pba * pa)
    return [
        Step("Name the events: A is the condition, B the event stated 'of those / given A'.",
             r"A,\ B", origin=Origin.METHOD_TEMPLATE),
        Step("Apply the multiplication rule.", r"P(A \cap B) = P(B \mid A)\,P(A)",
             rf"P(A \cap B) = {sp.latex(pba)} \cdot {sp.latex(pa)}"),
        Step("Multiply.", r"P(A \cap B)", rf"P(A \cap B) = {sp.latex(result)}", result),
    ]


TEMPLATE = MethodTemplate(
    id="conditional.multiplication_rule",
    topic_code="1.4",
    name_en="Multiplication rule (probability of A and B)",
    name_da="Multiplikationsreglen (sandsynlighed for A og B)",
    triggers=(
        Trigger(r"\b(af de|blandt|of those|among|for de)\b", 1.5, "a probability stated for a sub-group ('of those ...')"),
        Trigger(r"\b(givet|given|betinget|conditional)\b", 1.0, "'given' / conditional wording"),
        Trigger(r"\b(bade|both)\b", 1.0, "asks for both events ('både', 'both')"),
        Trigger(r"\bog\b.{0,60}\bog\b|\band\b", 0.3, "two events joined by 'og' / 'and'"),
    ),
    recognise=(
        "Two events happen in sequence or as a sub-group: first A, then B among the cases where A happened.",
        "One probability is given unconditionally, P(A), the other only 'of those', P(B|A).",
        "The question asks for the chance that both happen.",
    ),
    method=(
        "Name the events with symbols (A = the first condition, B = the event inside it).",
        "Translate each number in the text: which one is P(A), which one is P(B|A)?",
        "The target is P(A ∩ B), which the multiplication rule gives directly.",
        "Insert the numbers and multiply.",
    ),
    formulas=(
        Formula("Multiplication rule", r"P(A \cap B) = P(B \mid A)\,P(A)", (PITMAN_1_4,), "P(A) > 0"),
        Formula("Definition of conditional probability", r"P(B \mid A) = \frac{P(A \cap B)}{P(A)}", (PITMAN_1_4,)),
    ),
    traps=(
        "Using P(B) instead of P(B|A): the 'of those' number only applies within A.",
        "Swapping P(B|A) and P(A|B): read which group the percentage is taken of.",
        "Adding instead of multiplying: 'and' in sequence means multiply.",
        "If the question asks for P(B) overall, you need the law of total probability instead.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_1_4,),
)
