"""Find numbers in pasted exam text, exactly, with their position.

Only values that literally appear in the text are returned, so a template can
quote its source for every given. Handles 1/5, 0.25, 0,25 (Danish decimal
comma), 30%, 30 procent, and the pdf artefact where a stacked fraction 1/5
extracts as "1 5" only when the caller asks for it (``stacked=True``), because
that reading is ambiguous.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

import sympy as sp

from ..textnorm import fix_pdf_artifacts


def normalise(text: str) -> str:
    """Lower case, Danish letters folded (æ->ae, ø->o, å->a), other diacritics stripped, single spaces."""
    text = fix_pdf_artifacts(text).lower()
    text = text.replace("æ", "ae").replace("ø", "o").replace("å", "a")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.replace("−", "-").replace("–", "-")
    return re.sub(r"\s+", " ", text).strip()


@dataclass(frozen=True)
class Quantity:
    value: sp.Rational
    text: str          # exactly as it appears in the searched text
    start: int
    end: int
    kind: str          # fraction / decimal / percent / integer / stacked

    @property
    def is_probability(self) -> bool:
        return 0 <= self.value <= 1


_NUM = r"\d+(?:[.,]\d+)?"
_PATTERNS = [
    ("percent", re.compile(rf"(?<![\w.,])({_NUM})\s*(?:%|procent\b|percent\b|pct\b)")),
    ("fraction", re.compile(r"(?<![\w.,/])(\d+)\s*/\s*(\d+)(?![\w/]|[.,]\d)")),
    ("decimal", re.compile(r"(?<![\w.,/])(\d+[.,]\d+)(?![\w/]|[.,]\d)")),
    ("integer", re.compile(r"(?<![\w.,/])(\d+)(?![\w/%]|[.,]\d|\s*/\s*\d|\s*(?:%|procent\b|percent\b))")),
]


def _rational(s: str) -> sp.Rational:
    return sp.Rational(s.replace(",", "."))


def find_quantities(text: str, stacked: bool = False) -> list[Quantity]:
    """All numbers in ``text`` in reading order. Overlaps resolve by pattern priority."""
    found: list[Quantity] = []
    taken: list[tuple[int, int]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= s or a >= e for s, e in taken)

    for kind, rx in _PATTERNS:
        for m in rx.finditer(text):
            if not free(m.start(), m.end()):
                continue
            if kind == "percent":
                v = _rational(m.group(1)) / 100
            elif kind == "fraction":
                if int(m.group(2)) == 0:
                    continue
                v = sp.Rational(int(m.group(1)), int(m.group(2)))
            else:
                v = _rational(m.group(1))
            found.append(Quantity(v, m.group(0), m.start(), m.end(), kind))
            taken.append((m.start(), m.end()))
    if stacked:
        for m in re.finditer(r"(?<![\w.,/])(\d{1,2}) (\d{1,3})(?![\w/])", text):
            if free(m.start(), m.end()) and int(m.group(1)) < int(m.group(2)):
                found.append(Quantity(sp.Rational(int(m.group(1)), int(m.group(2))), m.group(0),
                                      m.start(), m.end(), "stacked"))
    return sorted(found, key=lambda q: q.start)


def parse_value(text: str) -> sp.Expr | None:
    """Parse an answer option such as '8/15', '0,25', '30%', 'e^{-2}', '1 - Φ(1)' into SymPy, else None."""
    s = fix_pdf_artifacts(text).strip().replace("−", "-").replace(",", ".").replace("·", "*")
    s = s.replace("Φ", "Phi").replace("√", "sqrt").replace("^", "**").replace("{", "(").replace("}", ")")
    if s.endswith("%"):
        s = f"({s[:-1]})/100"
    if not re.fullmatch(r"[\d\s.+\-*/()a-zA-Z]*", s) or not s:
        return None
    try:
        from sympy.parsing.sympy_parser import (convert_xor, implicit_multiplication_application,
                                                parse_expr, standard_transformations)
        phi = sp.Lambda(sp.Symbol("x"), (1 + sp.erf(sp.Symbol("x") / sp.sqrt(2))) / 2)
        expr = parse_expr(s, local_dict={"Phi": phi, "e": sp.E, "pi": sp.pi, "log": sp.log,
                                         "ln": sp.log, "sqrt": sp.sqrt, "exp": sp.exp},
                          transformations=standard_transformations
                          + (implicit_multiplication_application, convert_xor), evaluate=True)
    except Exception:  # noqa: BLE001 - any parse failure means "not a number"
        return None
    return expr if not expr.free_symbols else None
