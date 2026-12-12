"""Accuracy and behaviour of the shipped rules on the bundled, hand-labelled cases.

tests/data/classifier_cases.json holds 140 exam-style questions written for this
project (no DTU text), labelled by the Pitman section that teaches the method.
They were used while tuning the rules, so these thresholds guard against
regressions; they are not an estimate of accuracy on real exams (see
docs/research/classifier_validation.md for that).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from dtu02405.classify.engine import classify_text, default_rules, section_for_page, solution_refs
from dtu02405.db import load_taxonomy

CASES = json.loads((Path(__file__).parent / "data" / "classifier_cases.json").read_text(encoding="utf-8"))


def _run(case):
    return classify_text(case["problem_text"], case["stem_text"], " ".join(case["options"]))


def test_rules_only_use_taxonomy_codes():
    tax = load_taxonomy()
    codes = {t["code"] for t in tax["topics"]}
    tags = {f"{g['kind']}:{g['code']}" for g in tax["tags"]}
    rules = default_rules()
    assert set(rules.topics) <= codes
    assert set(rules.tags) <= tags
    sections = {t["code"] for t in tax["topics"] if t["level"] == "section"}
    assert sections <= {c for c in rules.topics if c.count(".") == 1}, "every section needs rules"


def test_accuracy_on_bundled_cases():
    results = [(_run(c), c) for c in CASES]
    exact = sum(r.section == c["section"] for r, c in results) / len(CASES)
    accepted = sum(r.section == c["section"] or r.section in c["acceptable"] for r, c in results) / len(CASES)
    assert exact >= 0.85, exact
    assert accepted >= 0.92, accepted
    for lang in ("da", "en"):
        sub = [(r, c) for r, c in results if c["lang"] == lang]
        assert sum(r.section == c["section"] or r.section in c["acceptable"] for r, c in sub) / len(sub) >= 0.85


def test_wrong_answers_are_flagged_for_review():
    wrong = [r for r, c in ((_run(c), c) for c in CASES)
             if not (r.section == c["section"] or r.section in c["acceptable"])]
    assert sum(not r.needs_review for r in wrong) <= 2


def test_deterministic_and_explained():
    case = CASES[0]
    a, b = _run(case).to_dict(), _run(case).to_dict()
    assert a == b
    assert a["scores"] and all(s["evidence"] for s in a["scores"])


def test_nothing_matched_needs_review():
    r = classify_text("", "Hvilket af følgende udsagn er korrekt?")
    assert r.section is None and r.needs_review and r.review_reason == "no rule matched"


@pytest.mark.parametrize("text,section", [
    ("Ventetiden er eksponentialfordelt med rate 2. Find P (T > 3 | T > 1).", "4.2"),
    ("Lad X og Y være todimensionalt normalfordelte med korrelation 0,5. Find E(Y | X = 1).", "6.5"),
    ("Man udtager 3 kugler uden tilbagelægning fra en urne med 5 røde og 7 hvide.", "2.5"),
    ("X and Y have joint density f(x, y) = 2 for 0 < x < y < 1. Find the conditional density of X given Y = y.",
     "6.3"),
])
def test_typical_questions(text, section):
    assert classify_text("", text).section == section


def test_exponential_tag_carries_rate_parameterisation():
    r = classify_text("Levetiden er eksponentialfordelt med middelværdi 5 år.", "Find P(T > 2).")
    assert "distribution:exponential" in [t for t, _, _ in r.tags]
    note = next(g["note"] for g in load_taxonomy()["tags"] if g["code"] == "exponential")
    assert "rate" in note and "1/λ" in note


def test_solution_citations_map_to_sections():
    assert section_for_page(286) == "4.2"
    assert section_for_page(41) == "1.4"
    assert section_for_page(484) is None  # distribution summaries
    refs = solution_refs("se side 286 og opgave 4.3.4 samt afsnit 6.2")
    assert [(s, k) for s, k, _ in refs] == [("4.2", "page"), ("4.3", "exercise"), ("6.2", "section")]
    r = classify_text("", "Find tætheden.", solution_text="Vi benytter formlen for variabelskift side 304.")
    assert r.section == "4.4"
