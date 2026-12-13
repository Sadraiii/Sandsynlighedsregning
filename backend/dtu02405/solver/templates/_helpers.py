"""Shared helpers for templates: sentence splitting and cue checks on pasted text."""
from __future__ import annotations

import re

from ..quantities import Quantity, find_quantities, normalise


def sentences(text: str) -> list[tuple[int, int]]:
    """Spans of sentences (split on . ? ! ; and newlines, not on decimal points)."""
    spans, start = [], 0
    for m in re.finditer(r"[.?!;](?=\s|$)|\n", text):
        if m.end() - start > 1:
            spans.append((start, m.end()))
        start = m.end()
    if start < len(text):
        spans.append((start, len(text)))
    return spans


def sentence_of(text: str, q: Quantity) -> str:
    for a, b in sentences(text):
        if a <= q.start < b:
            return text[a:b]
    return text


def has_cue(fragment: str, patterns: list[str]) -> bool:
    n = normalise(fragment)
    return any(re.search(p, n) for p in patterns)


def probabilities(text: str) -> list[Quantity]:
    return [q for q in find_quantities(text) if q.is_probability and q.kind != "integer"]
