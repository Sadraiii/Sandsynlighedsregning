"""Basic method templates of Pitman chapters 1-2: extraction, exact results and refusals.

All question texts are synthetic (own wording), not DTU exam text.
"""
from __future__ import annotations

import re

import pytest
import sympy as sp

from dtu02405.solver.model import MethodTemplate
from dtu02405.solver.quantities import normalise
from dtu02405.solver.templates import (conditional_bayes, conditional_total_probability, counting_equally_likely,
                                       events_complement_union, events_independent_product, repeated_binomial,
                                       repeated_hypergeometric, repeated_normal_approx_binomial)

R = sp.Rational
PHI = lambda z: (1 + sp.erf(z / sp.sqrt(2))) / 2  # noqa: E731

SOLVABLE = [
    (events_complement_union,
     "I en by læser 40% avis A og 30% læser avis B, mens 10% læser begge aviser. "
     "Hvad er sandsynligheden for at en tilfældig person læser hverken A eller B?", R(2, 5)),
    (events_complement_union,
     "Lad P(A) = 0,5, P(B) = 0,4 og P(A ∩ B) = 0,2. Find P(A ∪ B).", R(7, 10)),
    (conditional_total_probability,
     "Maskine A producerer 50% af varerne, maskine B 30% og maskine C 20%. Af varerne fra C er 5% defekte, "
     "fra A er 1% defekte og fra B er 2% defekte. Hvad er sandsynligheden for at en tilfældigt valgt vare er defekt?",
     R(21, 1000)),
    (conditional_total_probability,
     "30% af kunderne kommer fra by A, og af dem køber 20% en vare. Resten kommer fra by B, og af dem køber "
     "40% en vare. Hvad er sandsynligheden for at en kunde køber en vare?", R(17, 50)),
    (conditional_bayes,
     "En sygdom findes hos 1% af befolkningen. Testen er positiv hos 95% af de syge og forkert positiv hos 10% "
     "af de raske. Givet at testen er positiv, hvad er sandsynligheden for at personen er syg?", R(19, 217)),
    (conditional_bayes,
     "Maskine A producerer 50% af varerne, maskine B 30% og maskine C 20%. Af varerne fra C er 5% defekte, "
     "fra A er 1% defekte og fra B er 2% defekte. Givet at en vare er defekt, hvad er sandsynligheden for at "
     "den kommer fra maskine C?", R(10, 21)),
    (events_independent_product,
     "En komponent virker med sandsynlighed 0,9. Der bruges 3 uafhængige komponenter. "
     "Hvad er sandsynligheden for at mindst én komponent virker?", R(999, 1000)),
    (events_independent_product,
     "Tre uafhængige komponenter virker med sandsynlighederne 0,9, 0,8 og 0,7. "
     "Hvad er sandsynligheden for at alle virker?", R(63, 125)),
    (repeated_binomial,
     "En skæv mønt giver krone med sandsynlighed 0,3. Mønten kastes 10 gange uafhængigt. "
     "Hvad er sandsynligheden for mindst 2 krone?", 1 - R(7, 10)**10 - 10 * R(3, 10) * R(7, 10)**9),
    (repeated_binomial,
     "Et frø spirer med sandsynlighed 1/4. Der sås 5 frø uafhængigt. Hvad er sandsynligheden for præcis 2 spirer?",
     10 * R(1, 4)**2 * R(3, 4)**3),
    (repeated_hypergeometric,
     "En urne indeholder 4 røde og 6 hvide kugler. Der udtrækkes 3 kugler uden tilbagelægning. "
     "Hvad er sandsynligheden for at få præcis 2 røde kugler?", R(3, 10)),
    (repeated_hypergeometric,
     "En gruppe består af 12 personer, hvoraf 5 er kvinder. Der udvælges 4 personer uden tilbagelægning. "
     "Hvad er sandsynligheden for mindst 1 kvinder?", R(92, 99)),
    (counting_equally_likely,
     "Der kastes med 2 terninger. Hvad er sandsynligheden for at summen af øjnene er 7?", R(1, 6)),
    (counting_equally_likely,
     "En terning kastes 3 gange. Hvad er sandsynligheden for at alle tre kast viser forskellige øjental?", R(5, 9)),
    (repeated_normal_approx_binomial,
     "En mønt kastes 100 gange uafhængigt, og sandsynligheden for krone er 0,5 i hvert kast. "
     "Brug normalapproksimation til at finde sandsynligheden for mindst 60 krone?", 1 - PHI(R(19, 10))),
    (repeated_normal_approx_binomial,
     "En mønt kastes 100 gange, og sandsynligheden for krone er 1/2. Hvad er tilnærmelsesvis sandsynligheden "
     "for mellem 45 og 55 krone (begge inklusive)?", PHI(R(11, 10)) - PHI(R(-11, 10))),
]

INCOMPLETE = [
    (events_complement_union, "40% læser avis A og 30% læser avis B. Hvad er sandsynligheden for at en person "
                              "læser mindst en af aviserne?"),
    (conditional_total_probability, "Testen er positiv i 95% af tilfældene og 10% af tilfældene, og 1% er syge. "
                                    "Hvad er sandsynligheden for positiv?"),
    (conditional_bayes, "En sygdom findes hos 1% af befolkningen. Testen er positiv hos 95% af de syge og forkert "
                        "positiv hos 10% af de raske. Givet at testen er negativ, hvad er sandsynligheden for at "
                        "personen er syg?"),
    (events_independent_product, "En komponent virker med sandsynlighed 0,9. "
                                 "Hvad er sandsynligheden for at mindst én virker?"),
    (repeated_binomial, "En mønt kastes nogle gange med sandsynlighed 0,3 for krone. "
                        "Hvad er sandsynligheden for mindst 2 krone?"),
    (repeated_hypergeometric, "En urne indeholder 4 røde og 6 hvide kugler. Der udtrækkes 3 kugler uden "
                              "tilbagelægning. Hvad er sandsynligheden for præcis 2 blå?"),
    (counting_equally_likely, "Der kastes med to terninger. Hvad er sandsynligheden for at summen er 7?"),
    (repeated_normal_approx_binomial, "En mønt kastes 100 gange, og sandsynligheden for krone er 1/2. Hvad er "
                                      "tilnærmelsesvis sandsynligheden for mellem 45 og 55 krone?"),
]

MODULES = sorted({m for m, *_ in SOLVABLE} | {m for m, _ in INCOMPLETE}, key=lambda m: m.__name__)


@pytest.mark.parametrize("module,text,expected", SOLVABLE, ids=lambda x: getattr(x, "__name__", None))
def test_extract_and_solve(module, text, expected):
    t: MethodTemplate = module.TEMPLATE
    ex = t.extract(text)
    assert ex.complete, ex.notes
    for g in ex.givens:
        assert g.quote and g.quote in text, g
    steps = t.solve({g.symbol: g for g in ex.givens})
    assert steps and steps[-1].value is not None
    assert sp.simplify(steps[-1].value - expected) == 0
    assert abs(float(steps[-1].value) - float(expected)) < 1e-12


@pytest.mark.parametrize("module,text", INCOMPLETE, ids=lambda x: getattr(x, "__name__", None))
def test_incomplete_refuses(module, text):
    ex = module.TEMPLATE.extract(text)
    assert not ex.complete
    assert ex.notes
    for g in ex.givens:
        assert g.quote in text


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__)
def test_template_metadata(module):
    t: MethodTemplate = module.TEMPLATE
    assert t.solve is not None and t.recognise and t.method and t.formulas and t.traps and t.refs
    for tr in t.triggers:
        re.compile(tr.pattern)
    assert all(r.kind == "pitman" for r in t.refs)


@pytest.mark.parametrize("module,text,expected", SOLVABLE, ids=lambda x: getattr(x, "__name__", None))
def test_own_triggers_fire(module, text, expected):
    n = normalise(text)
    assert any(re.search(tr.pattern, n) for tr in module.TEMPLATE.triggers)


def test_unique_ids():
    ids = [m.TEMPLATE.id for m in MODULES]
    assert len(ids) == len(set(ids)) == 8
