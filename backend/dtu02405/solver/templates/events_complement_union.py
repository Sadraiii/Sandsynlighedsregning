"""P(A or B) by inclusion-exclusion, and 'neither' / 'at least one' via the complement (Pitman 1.3)."""
from __future__ import annotations

import re

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from ..quantities import Quantity
from ._helpers import has_cue, probabilities
from .repeated_binomial import question_span, region

PITMAN_1_3 = Ref("Pitman section 1.3, Rules of probability (complement, inclusion-exclusion)")

JOINT_CUES = [r"\bbegge\b", r"\bbade\b", r"\bboth\b", r"\bsamtidig", r"\bat the same time\b",
              r"\bsimultaneous", r"\bp\(\s*a\s*(∩|\\cap|n|og|and|,)?\s*b\s*\)"]
UNION_CUES = [r"\bmindst (en|et|een|1) af\b", r"\bat least one of\b", r"\beller\b", r"\bor\b",
              r"\beither\b", r"∪", r"\\cup\b", r"\bforeningsmaengde", r"\bunion\b"]
NEITHER_CUES = [r"\bhverken\b", r"\bneither\b", r"\bingen af\b", r"\bnone of\b", r"\bikke nogen af\b"]

# Explicit notation P(A) = 0,3, P(A ∩ B) = 0,1, ... in the text.
_NUMBER = r"(\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?\s*%?)"
_EXPLICIT = [
    ("P(A ∩ B)", re.compile(r"P\(\s*A\s*(?:∩|\\cap|n|og|and|,)?\s*B\s*\)\s*=\s*" + _NUMBER)),
    ("P(A)", re.compile(r"P\(\s*A\s*\)\s*=\s*" + _NUMBER)),
    ("P(B)", re.compile(r"P\(\s*B\s*\)\s*=\s*" + _NUMBER)),
]


def _explicit(text: str, probs: list[Quantity]) -> dict[str, Quantity] | None:
    out: dict[str, Quantity] = {}
    for sym, rx in _EXPLICIT:
        ms = list(rx.finditer(text))
        if len(ms) != 1:
            return None
        q = [p for p in probs if p.start == ms[0].start(1)]
        if not q:
            return None
        out[sym] = q[0]
    return out


def extract(text: str) -> Extraction:
    ex = Extraction(asked=r"P(A \cup B)", asked_meaning="probability that at least one of A, B happens")
    qa, qb = question_span(text)
    qtext = text[qa:qb]
    neither = has_cue(qtext, NEITHER_CUES)
    union = has_cue(qtext, UNION_CUES)
    if neither:
        ex.asked, ex.asked_meaning = r"P(A^c \cap B^c)", "probability that neither A nor B happens"
    elif not union:
        ex.notes.append("Could not see whether the question asks for 'A or B / at least one of them' or "
                        "'neither'. Read the asked event from the question.")
    probs = probabilities(text)
    found = _explicit(text, probs)
    if found is None:
        joint = [p for p in probs if has_cue(region(text, p, probs), JOINT_CUES)]
        if len(probs) == 3 and len(joint) == 1:
            a, b = [p for p in probs if p is not joint[0]]
            found = {"P(A)": a, "P(B)": b, "P(A ∩ B)": joint[0]}
        else:
            ex.notes.append(f"Found {len(probs)} probabilities ({', '.join(q.text for q in probs) or 'none'}) "
                            f"of which {len(joint)} is stated for 'both' (begge/både). Need P(A), P(B) and "
                            "P(A ∩ B); read them from the text.")
    if ex.notes:
        return ex
    pa, pb, pab = found["P(A)"], found["P(B)"], found["P(A ∩ B)"]
    if pab.value > min(pa.value, pb.value) or pa.value + pb.value - pab.value > 1:
        ex.notes.append(f"The numbers read as P(A) = {pa.text}, P(B) = {pb.text}, P(A ∩ B) = {pab.text} are "
                        "not consistent (P(A ∩ B) must be at most P(A) and P(B)); check which is which.")
        return ex
    ex.givens = [Given("P(A)", pa.value, "probability of the first event A", pa.text),
                 Given("P(B)", pb.value, "probability of the second event B", pb.text),
                 Given("P(A ∩ B)", pab.value, "probability that both A and B happen", pab.text)]
    if neither:
        ex.givens.append(Given("asked", None, "neither", qtext.strip(), Origin.METHOD_TEMPLATE))
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    pa, pb, pab = (sp.nsimplify(g[k].value) for k in ("P(A)", "P(B)", "P(A ∩ B)"))
    union = sp.nsimplify(pa + pb - pab)
    steps = [
        Step("Name the events A and B; 'both' is A ∩ B, 'at least one of them' is A ∪ B.",
             r"A,\ B,\ A \cap B,\ A \cup B", origin=Origin.METHOD_TEMPLATE),
        Step("Inclusion-exclusion: subtract the overlap, which P(A) + P(B) counts twice.",
             r"P(A \cup B) = P(A) + P(B) - P(A \cap B)",
             rf"P(A \cup B) = {sp.latex(pa)} + {sp.latex(pb)} - {sp.latex(pab)} = {sp.latex(union)}", union),
    ]
    if "asked" in g:
        res = sp.nsimplify(1 - union)
        steps.append(Step("Neither is the complement of 'at least one'.",
                          r"P(A^c \cap B^c) = 1 - P(A \cup B)",
                          rf"P(A^c \cap B^c) = 1 - {sp.latex(union)} = {sp.latex(res)}", res))
    return steps


TEMPLATE = MethodTemplate(
    id="events.complement_union",
    topic_code="1.3",
    name_en="Complement and inclusion-exclusion (A or B, neither)",
    name_da="Komplement og inklusion-eksklusion (A eller B, ingen af dem)",
    triggers=(
        Trigger(r"\b(begge|bade|both)\b", 1.0, "a probability stated for 'both'"),
        Trigger(r"\bmindst (en|et|een) af\b|\bat least one of\b", 1.5, "asks for 'at least one of them'"),
        Trigger(r"\b(hverken|neither|ingen af|none of)\b", 1.5, "asks for 'neither / none of them'"),
        Trigger(r"\bp\(\s*a\s*(∩|\\cap)\s*b\s*\)|∪|\\cup|\bforeningsmaengde|\bunion\b", 2.0,
                "union / intersection notation"),
        Trigger(r"\b(komplement|complement|modsatte haendelse)\b", 1.5, "complement"),
        Trigger(r"\b(eller|or)\b", 0.3, "'eller' / 'or'"),
    ),
    recognise=(
        "Two events A and B with P(A), P(B) and the probability that both happen, P(A ∩ B).",
        "The question asks for 'A or B' (at least one of them) or for 'neither' of them.",
    ),
    method=(
        "Name the events A and B and write the given numbers as P(A), P(B), P(A ∩ B).",
        "Define the target: 'at least one' is A ∪ B; 'neither' is (A ∪ B)^c.",
        "Inclusion-exclusion links them: P(A ∪ B) = P(A) + P(B) − P(A ∩ B).",
        "For 'neither', use the complement rule: P(neither) = 1 − P(A ∪ B).",
        "Insert the numbers and compute.",
    ),
    formulas=(
        Formula("Inclusion-exclusion", r"P(A \cup B) = P(A) + P(B) - P(A \cap B)", (PITMAN_1_3,)),
        Formula("Complement rule", r"P(A^c) = 1 - P(A)", (PITMAN_1_3,)),
        Formula("De Morgan", r"(A \cup B)^c = A^c \cap B^c", (PITMAN_1_3,)),
    ),
    traps=(
        "Adding P(A) + P(B) without subtracting P(A ∩ B): the overlap is counted twice.",
        "Multiplying P(A)P(B) for 'both' when the events are not stated independent: use the given P(A ∩ B).",
        "Reading 'only A' (A without B, P(A) − P(A ∩ B)) as P(A).",
        "Forgetting the final complement when the question asks for 'neither'.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_1_3,),
)
