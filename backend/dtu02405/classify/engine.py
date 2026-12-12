"""Rule-based classifier: weighted regular expressions over normalised question text.

The classifier is deterministic: the same text and the same rules file always give
the same result. Every score carries the phrases that produced it, so a person
reviewing a classification can see why it was made.

Scoring
- Text is split into fields: the question stem, the shared problem text, the answer
  options and (when available) the matching part of the official worked solution.
  A pattern that matches counts once, multiplied by the weight of the strongest
  field it matched in (stem 1.0, problem 0.6, solution 0.6, options 0.25).
- Problem-type patterns score their problem type and add half their weight to the
  parent section, so a specific match also supports the broader topic.
- A worked solution that cites "Afsnit 4.2" or "Section 4.2" adds a strong vote
  for that Pitman section.
- Confidence for the primary section combines strength and margin:
  (1 - exp(-top / 4)) * top / (top + runner_up).
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from pathlib import Path

from ..textnorm import for_search

FIELD_WEIGHTS = {"stem": 1.0, "problem": 0.6, "solution": 0.6, "options": 0.25}
PROBLEM_TYPE_TO_SECTION = 0.5
SECTION_REF_WEIGHT = 5.0
SECONDARY_RATIO = 0.6
SECONDARY_MIN = 2.0
REVIEW_CONFIDENCE = 0.45
REVIEW_MARGIN = 1.0
TAG_MIN_SCORE = 1.5

_SECTION_REF = re.compile(r"\b(?:afsnit|section|sektion|sec\.|kapitel\s+\d+\s*,?\s*afsnit)\s*(\d\.\d)\b", re.I)


@dataclass(frozen=True)
class Pattern:
    regex: re.Pattern[str]
    weight: float
    source: str


@dataclass(frozen=True)
class Rules:
    version: str
    topics: dict[str, tuple[Pattern, ...]]
    tags: dict[str, tuple[Pattern, ...]]   # "kind:code" -> patterns
    sections: frozenset[str]               # known section codes, e.g. "4.2"


@dataclass
class Score:
    code: str
    score: float = 0.0
    evidence: list[str] = field(default_factory=list)

    def add(self, weight: float, phrase: str) -> None:
        self.score += weight
        if phrase not in self.evidence:
            self.evidence.append(phrase)


@dataclass
class Classification:
    section: str | None
    chapter: str | None
    problem_type: str | None
    confidence: float
    needs_review: bool
    review_reason: str | None
    secondary: list[str]
    sections: list[Score]                  # every section with a positive score, best first
    problem_types: list[Score]
    tags: list[tuple[str, float, list[str]]]  # ("distribution:exponential", confidence, evidence)
    version: str

    def to_dict(self) -> dict:
        return {
            "section": self.section,
            "chapter": self.chapter,
            "problem_type": self.problem_type,
            "confidence": round(self.confidence, 3),
            "needs_review": self.needs_review,
            "review_reason": self.review_reason,
            "secondary": self.secondary,
            "scores": [{"code": s.code, "score": round(s.score, 2), "evidence": s.evidence} for s in self.sections],
            "problem_types": [{"code": s.code, "score": round(s.score, 2), "evidence": s.evidence}
                              for s in self.problem_types],
            "tags": [{"tag": t, "confidence": round(c, 3), "evidence": e} for t, c, e in self.tags],
            "classifier_version": self.version,
        }


def normalise(text: str) -> str:
    """Lowercase single-line text with PDF artefacts repaired (same as search)."""
    return for_search(text or "").lower()


def _compile(entries: list[dict], where: str) -> tuple[Pattern, ...]:
    out = []
    for e in entries:
        try:
            rx = re.compile(e["re"], re.IGNORECASE)
        except re.error as exc:  # a broken rule must fail loudly, not silently match nothing
            raise ValueError(f"bad regex in {where}: {e['re']!r}: {exc}") from exc
        out.append(Pattern(rx, float(e.get("w", 1.0)), e["re"]))
    return tuple(out)


def parse_rules(data: dict, section_codes: set[str] | None = None) -> Rules:
    topics = {code: _compile(p, code) for code, p in data.get("topics", {}).items()}
    tags = {code: _compile(p, code) for code, p in data.get("tags", {}).items()}
    sections = set(section_codes or ())
    sections |= {c for c in topics if c.count(".") == 1}
    return Rules(str(data.get("version", "rules")), topics, tags, frozenset(sections))


@lru_cache(maxsize=1)
def default_rules() -> Rules:
    pkg = resources.files(__package__)
    data = json.loads(pkg.joinpath("rules.json").read_text(encoding="utf-8"))
    tax = json.loads(resources.files("dtu02405.seed").joinpath("taxonomy.json").read_text(encoding="utf-8"))
    codes = {t["code"] for t in tax["topics"] if t["level"] == "section"}
    return parse_rules(data, codes)


def load_rules(path: Path) -> Rules:
    return parse_rules(json.loads(Path(path).read_text(encoding="utf-8")))


def section_of(code: str) -> str:
    """'4.2.memoryless' -> '4.2'; '4.2' -> '4.2'."""
    parts = code.split(".")
    return ".".join(parts[:2])


def _match(patterns: tuple[Pattern, ...], fields: dict[str, str]) -> list[tuple[float, str]]:
    hits = []
    for p in patterns:
        best = 0.0
        phrase = ""
        for name, text in fields.items():
            if not text:
                continue
            m = p.regex.search(text)
            if m and FIELD_WEIGHTS[name] > best:
                best, phrase = FIELD_WEIGHTS[name], m.group(0)
        if best:
            hits.append((p.weight * best, phrase.strip()))
    return hits


def classify_text(problem_text: str = "", stem_text: str = "", options_text: str = "",
                  solution_text: str = "", rules: Rules | None = None) -> Classification:
    rules = rules or default_rules()
    fields = {
        "stem": normalise(stem_text),
        "problem": normalise(problem_text),
        "options": normalise(options_text),
        "solution": normalise(solution_text),
    }
    sections: dict[str, Score] = {}
    ptypes: dict[str, Score] = {}

    for code, patterns in rules.topics.items():
        hits = _match(patterns, fields)
        if not hits:
            continue
        sec = section_of(code)
        is_ptype = code != sec
        for w, phrase in hits:
            if is_ptype:
                ptypes.setdefault(code, Score(code)).add(w, phrase)
                sections.setdefault(sec, Score(sec)).add(w * PROBLEM_TYPE_TO_SECTION, phrase)
            else:
                sections.setdefault(sec, Score(sec)).add(w, phrase)

    for m in _SECTION_REF.finditer(fields["solution"]):
        sec = m.group(1)
        if sec in rules.sections or not rules.sections:
            s = sections.setdefault(sec, Score(sec))
            if f"solution cites {sec}" not in s.evidence:
                s.add(SECTION_REF_WEIGHT, f"solution cites {sec}")

    ranked = sorted((s for s in sections.values() if s.score > 0), key=lambda s: (-s.score, s.code))
    top = ranked[0] if ranked else None
    runner = ranked[1].score if len(ranked) > 1 else 0.0

    tags = []
    for tag, patterns in rules.tags.items():
        hits = _match(patterns, fields)
        score = sum(w for w, _ in hits)
        if score >= TAG_MIN_SCORE:
            tags.append((tag, 1 - math.exp(-score / 2), [p for _, p in hits]))
    tags.sort(key=lambda t: (-t[1], t[0]))

    if top is None:
        return Classification(None, None, None, 0.0, True, "no rule matched", [], [], [], tags, rules.version)

    confidence = (1 - math.exp(-top.score / 4)) * top.score / (top.score + runner)
    reasons = []
    if confidence < REVIEW_CONFIDENCE:
        reasons.append(f"low confidence {confidence:.2f}")
    if runner and top.score - runner < REVIEW_MARGIN:
        reasons.append(f"close call between {top.code} and {ranked[1].code}")
    secondary = [s.code for s in ranked[1:] if s.score >= max(SECONDARY_MIN, SECONDARY_RATIO * top.score)]
    pt = sorted((p for p in ptypes.values() if section_of(p.code) == top.code and p.score > 0),
                key=lambda p: (-p.score, p.code))
    return Classification(
        section=top.code,
        chapter=top.code.split(".")[0],
        problem_type=pt[0].code if pt else None,
        confidence=confidence,
        needs_review=bool(reasons),
        review_reason="; ".join(reasons) or None,
        secondary=secondary,
        sections=ranked,
        problem_types=sorted(ptypes.values(), key=lambda p: (-p.score, p.code)),
        tags=tags,
        version=rules.version,
    )
