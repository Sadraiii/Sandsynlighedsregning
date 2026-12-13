"""Problem Solver data model: the contract between templates, engine, API and UI.

Every piece of content the solver shows carries an ``Origin`` so the UI can label
it. Nothing is ever presented as official unless it was read from an imported
official DTU document, and nothing is computed from a number that is not quoted
verbatim from the pasted question.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any

import sympy as sp


class Origin(StrEnum):
    OFFICIAL_SOLUTION = "official_solution"      # verbatim from an imported DTU worked solution
    OFFICIAL_ANSWER = "official_answer"          # an imported DTU answer key / stated answer
    COURSE_SOURCE = "course_source"              # a formula/fact with a Pitman page or lecture reference
    VERIFIED_DERIVATION = "verified_derivation"  # computed by SymPy from numbers quoted from the question
    METHOD_TEMPLATE = "method_template"          # curated, deterministic method text shipped with the app
    GENERATED = "generated"                      # local LLM text; off by default, never replaces the above


@dataclass(frozen=True)
class Ref:
    """Where a statement comes from. ``pitman`` refs are book pages; ``document`` refs are imported files."""
    label: str                      # "Pitman p. 36 (multiplication rule)" / "losn17_12_20.pdf p. 2"
    kind: str = "pitman"            # pitman / document / lecture
    pitman_page: int | None = None
    document_id: int | None = None
    page: int | None = None


@dataclass(frozen=True)
class Formula:
    name: str                       # "Multiplication rule"
    latex: str                      # r"P(A \cap B) = P(B \mid A)\,P(A)"
    refs: tuple[Ref, ...] = ()
    condition: str | None = None    # "valid when P(A) > 0"


@dataclass(frozen=True)
class Trigger:
    """A cue that suggests a template. ``pattern`` is a regex matched against
    ``normalise(text)`` (lower case, diacritics stripped, single spaces), so write
    Danish patterns without accents: "pa" for "på", "aelig"-free "ae" for "æ", "o" for "ø"."""
    pattern: str
    weight: float
    label: str                      # shown in section A: "'given that ...' wording (conditional)"


@dataclass
class Given:
    symbol: str                     # "P(A)", "lambda", "n"
    value: sp.Expr | None           # exact SymPy value (Rational etc.), None if only symbolic
    meaning: str                    # "probability the train is on time"
    quote: str                      # exact substring of the pasted text this value was read from
    origin: Origin = Origin.VERIFIED_DERIVATION


@dataclass
class Extraction:
    """Section B: what the question gives and what it asks for."""
    givens: list[Given] = field(default_factory=list)
    asked: str | None = None        # LaTeX of the target, e.g. r"P(A \cap B)"
    asked_meaning: str | None = None
    complete: bool = False          # True only when every symbol the solve step needs was found
    notes: list[str] = field(default_factory=list)  # "could not find P(A); read it from the text"


@dataclass
class Step:
    """Section E: one derivation step. ``latex`` is symbolic, ``substituted`` has numbers inserted."""
    description: str
    latex: str
    substituted: str | None = None
    value: sp.Expr | None = None
    origin: Origin = Origin.VERIFIED_DERIVATION


Solve = Callable[[dict[str, Given]], list[Step]]
Extract = Callable[[str], Extraction]


@dataclass(frozen=True)
class MethodTemplate:
    """A deterministic method for one problem type.

    ``extract`` reads givens from the pasted text (only numbers that literally
    appear in it). ``solve`` turns complete givens into SymPy steps; the last
    step's ``value`` is the result. Both must be pure functions with no I/O.
    """
    id: str                          # "conditional.multiplication_rule"
    topic_code: str                  # taxonomy code, e.g. "1.4"
    name_en: str
    name_da: str
    triggers: tuple[Trigger, ...]
    recognise: tuple[str, ...]       # A: how to recognise this type
    method: tuple[str, ...]          # C: why this method / the plan, in order
    formulas: tuple[Formula, ...]    # D
    traps: tuple[str, ...]           # F: common mistakes
    extract: Extract
    solve: Solve | None = None
    refs: tuple[Ref, ...] = ()       # Pitman section pages for the whole topic


def to_jsonable(obj: Any) -> Any:
    """Dataclasses / SymPy values to plain JSON (SymPy as {"latex", "text", "float"})."""
    if isinstance(obj, sp.Basic):
        try:
            f = float(obj.evalf())
        except (TypeError, ValueError):
            f = None
        return {"latex": sp.latex(obj), "text": str(obj), "float": f}
    if hasattr(obj, "__dataclass_fields__"):
        return {k: to_jsonable(getattr(obj, k)) for k in obj.__dataclass_fields__
                if k not in ("extract", "solve")}
    if isinstance(obj, dict):
        return {k: to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    return obj


__all__ = ["Origin", "Ref", "Formula", "Trigger", "Given", "Extraction", "Step", "MethodTemplate",
           "to_jsonable", "asdict"]
