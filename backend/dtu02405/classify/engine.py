"""Rule-based classifier: weighted regular expressions over normalised question text.

The classifier is deterministic: the same text and the same rules file always give
the same result. Every score carries the phrases that produced it, so a person
reviewing a classification can see why it was made.

Scoring
- Text is split into fields: the question stem, the shared problem text, the answer
  options and (when available) the matching part of the official worked solution.
  A pattern that matches counts once, multiplied by the weight of the strongest
  field it matched in (stem 1.0, problem 0.6, solution 0.6, options 0.25).
  A pattern with "scope": "all" is matched once against problem and stem joined,
  at full weight; it describes the whole set-up (for example "uniform" in the
  problem and "meet" in the stem) and usually combines lookaheads.
- Problem-type patterns score their problem type and add half their weight to the
  parent section, so a specific match also supports the broader topic.
- A worked solution that cites "Afsnit 4.2" or "Section 4.2" adds a strong vote
  for that Pitman section; a cited exercise ("opgave 4.3.4") or textbook page
  ("side 286", mapped with pitman_pages.json) adds a smaller vote.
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

FIELD_WEIGHTS = {"stem": 1.0, "problem": 0.6, "solution": 0.6, "options": 0.25, "all": 1.0}
PROBLEM_TYPE_TO_SECTION = 0.5
SECTION_REF_WEIGHT = 5.0
EXERCISE_REF_WEIGHT = 3.5
PAGE_REF_WEIGHT = 3.0
SECONDARY_RATIO = 0.6
SECONDARY_MIN = 2.0
REVIEW_CONFIDENCE = 0.35  # calibrated on 330 solution-labelled real questions: ~85% precision unflagged
REVIEW_MARGIN = 1.0
TAG_MIN_SCORE = 1.5
# Tags describe the whole question, so the shared problem text counts in full.
TAG_FIELD_WEIGHTS = {"stem": 1.0, "problem": 1.0, "solution": 0.6, "options": 0.5, "all": 1.0}

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")  # PDF bracket glyphs come out as control bytes
_COMMA_AT = re.compile(r",\s+(at|der|som|hvor)\b")
_SECTION_REF = re.compile(r"\b(?:afsnit|section|sektion|sec\.|kapitel\s+\d+\s*,?\s*afsnit)\s*(\d\.\d)\b", re.I)
_EXERCISE_REF = re.compile(r"\b(?:opgave|opgaverne|exercise|exercises|eksempel)\s*(\d)\.(\d)\.\d{1,2}\b", re.I)
_PAGE_REF = re.compile(r"\b(?:side|siderne|sid|page|pages|pp?\.)\s*(\d{1,3})\b(?:\s*(?:-|–|og|and)\s*(\d{1,3}))?", re.I)


@lru_cache(maxsize=1)
def _page_starts() -> tuple[list[tuple[int, str]], int]:
    data = json.loads(resources.files(__package__).joinpath("pitman_pages.json").read_text(encoding="utf-8"))
    return sorted((p, s) for s, p in data["starts"].items()), int(data["end"])


def section_for_page(page: int) -> str | None:
    """Pitman section containing a page, or None outside chapters 1-6."""
    starts, end = _page_starts()
    if page < 1 or page >= end:
        return None
    best = None
    for first, sec in starts:
        if first <= page:
            best = sec
    return best


def solution_refs(text: str) -> list[tuple[str, str, str]]:
    """Section references in worked-solution text: (section, kind, matched text), in order."""
    out: list[tuple[int, str, str, str]] = []
    for m in _SECTION_REF.finditer(text):
        out.append((m.start(), m.group(1), "section", m.group(0)))
    for m in _EXERCISE_REF.finditer(text):
        out.append((m.start(), f"{m.group(1)}.{m.group(2)}", "exercise", m.group(0)))
    for m in _PAGE_REF.finditer(text):
        sec = section_for_page(int(m.group(1)))
        if sec:
            out.append((m.start(), sec, "page", m.group(0)))
    return [(s, k, t) for _, s, k, t in sorted(out)]


@dataclass(frozen=True)
class Pattern:
    regex: re.Pattern[str]
    weight: float
    source: str
    scope: str | None = None   # None: per field; "all": problem + stem joined
    label: str = "set-up rule"  # evidence text when the match itself is empty (lookahead rules)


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
    text = _CONTROL.sub(" ", text or "")
    # Danish puts a comma before "at" ("givet, at"); drop it so rules see one phrase.
    return _COMMA_AT.sub(r" \1", for_search(text).lower())


def _compile(entries: list[dict], where: str) -> tuple[Pattern, ...]:
    out = []
    for e in entries:
        try:
            rx = re.compile(e["re"], re.IGNORECASE)
        except re.error as exc:  # a broken rule must fail loudly, not silently match nothing
            raise ValueError(f"bad regex in {where}: {e['re']!r}: {exc}") from exc
        scope = e.get("scope")
        if scope not in (None, "all"):
            raise ValueError(f"bad scope in {where}: {scope!r}")
        out.append(Pattern(rx, float(e.get("w", 1.0)), e["re"], scope, e.get("label") or f"set-up rule for {where}"))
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


def _match(patterns: tuple[Pattern, ...], fields: dict[str, str],
           weights: dict[str, float] = FIELD_WEIGHTS) -> list[tuple[float, str]]:
    hits = []
    for p in patterns:
        best = 0.0
        phrase = ""
        for name, text in fields.items():
            if not text or (name == "all") != (p.scope == "all"):
                continue
            m = p.regex.search(text)
            if m and weights[name] > best:
                best, phrase = weights[name], m.group(0) or p.label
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
    fields["all"] = f"{fields['problem']} {fields['stem']}".strip()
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

    ref_weight = {"section": SECTION_REF_WEIGHT, "exercise": EXERCISE_REF_WEIGHT, "page": PAGE_REF_WEIGHT}
    for sec, kind, phrase in solution_refs(fields["solution"]):
        if rules.sections and sec not in rules.sections:
            continue
        s = sections.setdefault(sec, Score(sec))
        label = f"solution cites {phrase.strip()} ({sec})"
        if label not in s.evidence:
            s.add(ref_weight[kind], label)

    ranked = sorted((s for s in sections.values() if s.score > 0), key=lambda s: (-s.score, s.code))
    top = ranked[0] if ranked else None
    runner = ranked[1].score if len(ranked) > 1 else 0.0

    tags = []
    for tag, patterns in rules.tags.items():
        hits = _match(patterns, fields, TAG_FIELD_WEIGHTS)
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
