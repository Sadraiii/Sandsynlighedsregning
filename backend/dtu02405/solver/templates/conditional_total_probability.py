"""P(B) = sum_i P(B | A_i) P(A_i): the law of total probability (Pitman 1.4).

Also holds the partition reader shared with ``conditional_bayes``: it reads the
weights P(A_i) and the conditional probabilities P(B | A_i) and pairs them, by
order when they alternate ("30% from A, of those 2% ...") or by matching labels
("fabrik A ... fra A"). With one weight missing, the remaining group is the
complement ("1% are ill ... 10% of the healthy ones").
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import sympy as sp

from ..model import Extraction, Formula, Given, MethodTemplate, Origin, Ref, Step, Trigger
from ..quantities import Quantity, normalise
from ._helpers import has_cue, probabilities
from .repeated_binomial import question_span, region

PITMAN_1_4 = Ref("Pitman section 1.4, Conditional probability and independence (rule of average conditional probabilities)")

COND_CUES = [r"\baf (dem|disse|de|denne|those)\b", r"\bblandt\b", r"\bamong\b", r"\bof (those|these|the)\b",
             r"\bfor de\b", r"\bgivet\b", r"\bgiven\b", r"\bhvis\b", r"\bif\b", r"\bnar\b",
             r"\bwhen\b", r"\bbetinget\b", r"\bheraf\b", r"\bhvoraf\b", r"\bof which\b"]
# The complementary group ("the others", "the healthy ones", "the rest").
COMPLEMENT_CUES = [r"\bikke\b", r"\bnot\b", r"\brask", r"\bhealthy\b", r"\bresten\b", r"\bthe rest\b",
                   r"\bandre\b", r"\bother", r"\buden\b", r"\bwithout\b", r"\bforkert positiv", r"\bfalse positive"]
OPPOSITE_OUTCOME = [r"\bnegativ", r"\bnegative\b", r"\bspecificitet", r"\bspecificity\b", r"\bkorrekt negativ"]
STRONG_POSTERIOR = [r"\bgivet\b", r"\bgiven\b", r"\bbetinget\b", r"\bconditional\b", r"\bvist sig\b",
                    r"\bturns out\b", r"\bhvis\b", r"\bif\b", r"\bnar\b"]
_STOP = set("""og eller der det den de en et er var at som for til fra med pa af i om har hvad hvor hvis
sandsynligheden sandsynlighed procent alle andre tilfaeldig tilfaeldigt valgt and the of from for with that
this are was what probability random chosen which who has have one their there those these dem disse heraf
hvoraf kommer comes produceres produced""".split())


@dataclass
class Partition:
    weights: list[Quantity]          # P(A_1), ..., quoted
    conds: list[Quantity]            # P(B | A_1), ..., paired with weights by index
    complement_last: bool            # True if the last group's weight is 1 - sum(weights)
    weight_regions: list[str]
    cond_regions: list[str]


def _tokens(fragment: str, drop: Quantity | None = None) -> tuple[set[str], set[str]]:
    """(labels, words): single capital letters / digits, and content words (normalised)."""
    if drop is not None:
        fragment = fragment.replace(drop.text, " ")
    labels = set(re.findall(r"\b([A-ZÆØÅ]|\d+)\b", fragment))
    words = {w for w in re.findall(r"[a-z]+", normalise(fragment)) if len(w) >= 3 and w not in _STOP}
    return labels, words


def _word_match(a: set[str], b: set[str]) -> bool:
    return any(x.startswith(y) or y.startswith(x) for x in a for y in b)


def _distinct(token_sets: list[tuple[set[str], set[str]]]) -> list[tuple[set[str], set[str]]]:
    out = []
    for i, (lab, wd) in enumerate(token_sets):
        olab = set().union(*(t[0] for j, t in enumerate(token_sets) if j != i))
        owd = set().union(*(t[1] for j, t in enumerate(token_sets) if j != i))
        out.append((lab - olab, {w for w in wd if not _word_match({w}, owd)}))
    return out


def match_group(fragment: str, part: Partition) -> int | None:
    """Index of the one group whose distinguishing labels/words occur in ``fragment``, else None."""
    lab, wd = _tokens(fragment)
    if part.complement_last:
        return len(part.conds) - 1 if has_cue(fragment, COMPLEMENT_CUES) else 0
    dist = _distinct([_tokens(r, w) for r, w in zip(part.weight_regions, part.weights)])
    hits = [i for i, (dl, _) in enumerate(dist) if dl & lab]
    if not hits:
        hits = [i for i, (_, dw) in enumerate(dist) if _word_match(dw, wd)]
    return hits[0] if len(hits) == 1 else None


def _candidates(probs: list[Quantity], regions: dict[int, str]) -> list[tuple[list[Quantity], list[Quantity]]]:
    """Possible (weights, conditionals) splits: by wording first, then by structure (shares adding to 1)."""
    conds = [p for p in probs if has_cue(regions[id(p)], COND_CUES)]
    out = [([p for p in probs if p not in conds], conds)]
    n = len(probs)
    if n >= 4 and n % 2 == 0:
        m = n // 2
        if sum(q.value for q in probs[:m]) == 1:
            out.append((probs[:m], probs[m:]))
        if sum(q.value for q in probs[0::2]) == 1:
            out.append((probs[0::2], probs[1::2]))
    if n == 3 and probs[0].value < 1:
        out.append((probs[:1], probs[1:]))
    return out


def _pair(text: str, weights: list[Quantity], conds: list[Quantity], regions: dict[int, str]
          ) -> tuple[Partition | None, str]:
    if len(conds) < 2 or not weights or len(weights) not in (len(conds), len(conds) - 1):
        return None, "count"
    total = sum(q.value for q in weights)
    complement_last = len(weights) == len(conds) - 1
    if (complement_last and total >= 1) or (not complement_last and total != 1):
        return None, (f"The group shares {', '.join(q.text for q in weights)} do not form a partition "
                      "(they must add up to 1, or leave room for one remaining group). Check the text.")
    wreg = [regions[id(w)] for w in weights]
    creg = [regions[id(c)] for c in conds]
    part = Partition(weights, conds, complement_last, wreg, creg)
    seq = sorted(weights + conds, key=lambda q: q.start)
    alternating = not complement_last and all((seq[i] in weights) == (i % 2 == 0) for i in range(len(seq)))
    if not alternating:
        order = [match_group(r, part) for r in creg]
        if None in order or sorted(order) != list(range(len(conds))):
            if complement_last:
                return None, ("Could not tell which conditional probability belongs to the named group and "
                              "which to the remaining group (e.g. 'syge' vs 'raske'). Read the pairs from the text.")
            return None, ("The group shares and the conditional probabilities are listed separately and the "
                          "labels did not tell which belongs to which. Pair them from the text.")
        part.conds = [conds[order.index(i)] for i in range(len(conds))]
        part.cond_regions = [creg[order.index(i)] for i in range(len(conds))]
    opp = [has_cue(r, OPPOSITE_OUTCOME) for r in part.cond_regions]
    if any(opp) and not all(opp):
        return None, ("One conditional probability seems to be for the opposite outcome (e.g. 'negativ' / "
                      "specificity); convert it with 1 - P before using the partition.")
    return part, ""


def read_partition(text: str, exclude: tuple[int, int] | None = None) -> tuple[Partition | None, list[str]]:
    probs = [p for p in probabilities(text) if not (exclude and exclude[0] <= p.start < exclude[1])]
    regions = {id(p): region(text, p, probs) for p in probs}
    notes: list[str] = []
    for weights, conds in _candidates(probs, regions):
        part, why = _pair(text, weights, conds, regions)
        if part is not None:
            return part, []
        if why != "count" and why not in notes:
            notes.append(why)
    listed = f"{', '.join(q.text for q in probs) or 'none'}"
    return None, notes or [f"Could not set up the partition from the probabilities {listed}: read each "
                           "group's share P(A_i) and the probability of the outcome within each group P(B|A_i)."]


def partition_givens(part: Partition) -> list[Given]:
    out = []
    for i, w in enumerate(part.weights, 1):
        out.append(Given(f"P(A_{i})", w.value, f"share of group {i}", w.text))
    for i, c in enumerate(part.conds, 1):
        out.append(Given(f"P(B|A_{i})", c.value, f"probability of B within group {i}", c.text))
    return out


def unpack(g: dict[str, Given]) -> tuple[list[sp.Expr], list[sp.Expr], bool]:
    conds = [sp.nsimplify(g[f"P(B|A_{i})"].value) for i in range(1, 100) if f"P(B|A_{i})" in g]
    weights = [sp.nsimplify(g[f"P(A_{i})"].value) for i in range(1, 100) if f"P(A_{i})" in g]
    comp = len(weights) == len(conds) - 1
    if comp:
        weights.append(sp.nsimplify(1 - sum(weights)))
    return weights, conds, comp


def total_steps(g: dict[str, Given]) -> tuple[list[Step], list[sp.Expr], list[sp.Expr], sp.Expr]:
    weights, conds, comp = unpack(g)
    m = len(conds)
    steps = [Step("Name the events: A_1, ..., A_m split the population into groups (a partition); B is the "
                  "outcome whose probability is given within each group.",
                  r"A_1 \cup \cdots \cup A_m = \Omega,\ A_i \cap A_j = \emptyset", origin=Origin.METHOD_TEMPLATE)]
    if comp:
        steps.append(Step("The last group is the rest of the population.",
                          rf"P(A_{m}) = 1 - \sum_{{i<{m}}} P(A_i)",
                          rf"P(A_{m}) = 1 - {' - '.join(sp.latex(w) for w in weights[:-1])} = {sp.latex(weights[-1])}",
                          weights[-1]))
    total = sp.nsimplify(sum(c * w for c, w in zip(conds, weights)))
    shown = " + ".join(rf"{sp.latex(c)} \cdot {sp.latex(w)}" for c, w in zip(conds, weights))
    steps.append(Step("Law of total probability: average the conditional probabilities, weighted by the group shares.",
                      r"P(B) = \sum_i P(B \mid A_i)\,P(A_i)", rf"P(B) = {shown} = {sp.latex(total)}", total))
    return steps, weights, conds, total


def extract(text: str) -> Extraction:
    ex = Extraction(asked="P(B)", asked_meaning="overall probability of the outcome B")
    qa, qb = question_span(text)
    if has_cue(text[qa:qb], [r"\bgivet\b", r"\bgiven\b", r"\bbetinget\b", r"\bconditional\b"]):
        ex.notes.append("The question asks for a probability 'given' the outcome: that is Bayes' rule "
                        "(the total probability is only the denominator).")
        return ex
    part, notes = read_partition(text, (qa, qb))
    if part is None:
        ex.notes += notes
        return ex
    ex.givens = partition_givens(part)
    if part.complement_last:
        ex.notes.append(f"The share of the last group, P(A_{len(part.conds)}), is not given; it is 1 minus the others.")
    ex.complete = True
    return ex


def solve(g: dict[str, Given]) -> list[Step]:
    return total_steps(g)[0]


TEMPLATE = MethodTemplate(
    id="conditional.total_probability",
    topic_code="1.4",
    name_en="Law of total probability",
    name_da="Loven om total sandsynlighed",
    triggers=(
        Trigger(r"\btotal(e)? sandsynlighed|\btotal probability|\baverage conditional", 3.0,
                "'total sandsynlighed' / 'total probability'"),
        Trigger(r"\b(fabrik|maskine|factory|machine|leverandor|supplier|urne|urn)\w*\b", 1.0,
                "several sources / groups (factories, machines, urns)"),
        Trigger(r"\b(af dem|af disse|blandt|of those|among)\b", 1.0, "probabilities stated within groups"),
        Trigger(r"\b(defekt|defective|fejlbehaftet)\w*\b", 0.5, "a defect rate per group"),
        Trigger(r"\btilfaeldig(t)? (valgt|udvalgt)\b|\brandomly (chosen|selected)\b", 0.3, "a random member of the whole population"),
    ),
    recognise=(
        "The population is split into groups (factories, machines, ill/healthy) with known shares P(A_i).",
        "For each group the probability of an outcome B is given ('of those ...'), P(B | A_i).",
        "The question asks for the probability of B for a randomly chosen member of the whole population.",
    ),
    method=(
        "Name the events: A_i = 'comes from group i', B = the outcome (e.g. defective).",
        "Translate the numbers: the group shares are P(A_i), the 'of those' numbers are P(B | A_i).",
        "Check that the groups form a partition (shares add to 1); a missing share is 1 minus the others.",
        "The target P(B) is linked to the input by P(B) = Σ P(B | A_i) P(A_i).",
        "Insert the numbers and add up.",
    ),
    formulas=(
        Formula("Law of total probability", r"P(B) = \sum_{i} P(B \mid A_i)\,P(A_i)", (PITMAN_1_4,),
                "A_1, ..., A_m a partition of the outcome space"),
        Formula("Two groups", r"P(B) = P(B \mid A)P(A) + P(B \mid A^c)P(A^c)", (PITMAN_1_4,)),
    ),
    traps=(
        "Averaging the conditional probabilities without weighting by the group shares.",
        "Forgetting the remaining group (e.g. the healthy people) when only one share is given.",
        "Using a specificity P(negative | healthy) as if it were P(positive | healthy).",
        "Answering P(B | A_i) for one group when the overall P(B) is asked.",
    ),
    extract=extract,
    solve=solve,
    refs=(PITMAN_1_4,),
)
