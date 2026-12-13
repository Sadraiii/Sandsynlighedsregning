"""Distribution and moment templates (Pitman chapters 2-5): extraction from synthetic Danish/English
questions, exact SymPy results cross-checked with sympy.stats, and incomplete extraction on ambiguity."""
from __future__ import annotations

import re

import pytest
import sympy as sp
from sympy import stats

from dtu02405.solver.model import MethodTemplate, Origin
from dtu02405.solver.quantities import normalise
from dtu02405.solver.templates import (dist_clt_sum, dist_exponential, dist_geometric, dist_normal_standardise,
                                       dist_poisson, dist_uniform, moments_discrete_table, moments_linearity)

TEMPLATES: list[MethodTemplate] = [m.TEMPLATE for m in (
    dist_poisson, dist_geometric, dist_exponential, dist_normal_standardise, dist_uniform, moments_linearity,
    dist_clt_sum, moments_discrete_table)]

R = sp.Rational
Z = stats.Normal("Z", 0, 1)


def Phi(z):
    return stats.cdf(Z)(z)


def _solve(t: MethodTemplate, text: str):
    ex = t.extract(text)
    assert ex.complete, ex.notes
    for g in ex.givens:
        assert g.quote and g.quote in text, (g.symbol, g.quote)
    steps = t.solve({g.symbol: g for g in ex.givens})
    assert steps and steps[-1].value is not None
    assert all(s.origin in (Origin.METHOD_TEMPLATE, Origin.VERIFIED_DERIVATION) for s in steps)
    return ex, steps, steps[-1].value


def _eq(a, b):
    assert sp.simplify(sp.sympify(a) - sp.sympify(b)) == 0 or abs(float(a) - float(b)) < 1e-12, (a, b)


# ---------------------------------------------------------------- all templates

@pytest.mark.parametrize("t", TEMPLATES, ids=lambda t: t.id)
def test_template_shape(t):
    for tr in t.triggers:
        re.compile(tr.pattern)
    assert t.recognise and t.method and t.formulas and t.traps and t.refs
    assert all(r.kind == "pitman" and r.label.startswith("Pitman section") for r in t.refs)


def test_ids():
    assert [t.id for t in TEMPLATES] == ["dist.poisson", "dist.geometric", "dist.exponential",
                                         "dist.normal_standardise", "dist.uniform", "moments.linearity",
                                         "dist.clt_sum", "moments.discrete_table"]


def _fires(t, text):
    n = normalise(text)
    return sum(tr.weight for tr in t.triggers if re.search(tr.pattern, n))


# ---------------------------------------------------------------- Poisson

POISSON_DA = ("Antallet af fejl på en produktionslinje på en dag er Poissonfordelt med middelværdi 3. "
              "Hvad er sandsynligheden for at der på en dag er mindst 2 fejl?")


def test_poisson_at_least():
    ex, steps, v = _solve(dist_poisson.TEMPLATE, POISSON_DA)
    X = stats.Poisson("X", 3)
    _eq(v, 1 - 4 * sp.exp(-3))
    _eq(v, stats.P(X >= 2))
    assert _fires(dist_poisson.TEMPLATE, POISSON_DA) >= 3


def test_poisson_notation_and_approximation():
    _, _, v = _solve(dist_poisson.TEMPLATE, "Lad X være Poisson(2,5). Find P(X ≤ 1).")
    _eq(v, sp.Rational(7, 2) * sp.exp(-R(5, 2)))
    _, _, v = _solve(dist_poisson.TEMPLATE, "X er binomialfordelt med n = 1000 og p = 0,002. "
                                            "Brug Poisson-approksimationen til at finde P(X = 0).")
    _eq(v, sp.exp(-2))


def test_poisson_ambiguous():
    # rate per hour but the question is about 3 hours: must not compute with mu = 4
    ex = dist_poisson.TEMPLATE.extract("Antal kunder pr. time er Poissonfordelt med parameter 4. Hvad er "
                                       "sandsynligheden for præcis 2 kunder i løbet af 3 timer?")
    assert not ex.complete and ex.notes
    assert not dist_poisson.TEMPLATE.extract("Antallet er Poissonfordelt. Hvad er P(X = 2)?").complete


# ---------------------------------------------------------------- geometric

def test_geometric_trials():
    text = ("En terning kastes indtil den første sekser. Lad T være antallet af kast til og med den første "
            "sekser. Sandsynligheden for en sekser er 1/6. Hvad er P(T = 3)?")
    _, _, v = _solve(dist_geometric.TEMPLATE, text)
    _eq(v, stats.P(sp.Eq(stats.Geometric("T", R(1, 6)), 3)))
    _, _, v = _solve(dist_geometric.TEMPLATE, "Et forsøg lykkes med sandsynlighed 0,2. Hvad er sandsynligheden "
                                              "for at den første succes kommer i det 4. forsøg?")
    _eq(v, R(4, 5) ** 3 * R(1, 5))


def test_geometric_failures_mean():
    _, _, v = _solve(dist_geometric.TEMPLATE, "Lad X være antallet af fejl før første succes, hvor p = 1/4. "
                                              "Find middelværdien af X.")
    assert v == 3


def test_geometric_tail_and_variance():
    text = "Lad T være antallet af forsøg indtil første succes, hvor p = 1/3. Find P(T > 2)."
    _, _, v = _solve(dist_geometric.TEMPLATE, text)
    _eq(v, stats.P(stats.Geometric("T", R(1, 3)) > 2))
    _, _, v = _solve(dist_geometric.TEMPLATE, "T er geometrisk fordelt med parameter 1/3. Find variansen af T.")
    assert v == 6


def test_geometric_ambiguous_support():
    ex = dist_geometric.TEMPLATE.extract("T er geometrisk fordelt med parameter 1/3. Find P(T > 2).")
    assert not ex.complete and "1, 2" in ex.notes[-1]


# ---------------------------------------------------------------- exponential

def test_exponential_mean_is_not_rate():
    text = "Ventetiden T er eksponentialfordelt med middelværdi 2. Hvad er P(T > 3)?"
    ex, _, v = _solve(dist_exponential.TEMPLATE, text)
    _eq(v, sp.exp(-R(3, 2)))
    _eq(v, stats.P(stats.Exponential("T", R(1, 2)) > 3))
    assert _fires(dist_exponential.TEMPLATE, text) >= 3


def test_exponential_rate_interval_and_variance():
    _, _, v = _solve(dist_exponential.TEMPLATE, "Levetiden af en pære er eksponentialfordelt med intensitet 0,5. "
                                                "Find sandsynligheden for at levetiden er mellem 1 og 2.")
    T = stats.Exponential("T", R(1, 2))
    _eq(v, stats.P(sp.And(T > 1, T < 2)))
    _, _, v = _solve(dist_exponential.TEMPLATE, "T er eksponentialfordelt med intensitet 3. Hvad er variansen af T?")
    assert v == R(1, 9)


def test_exponential_memoryless():
    text = ("Ventetiden er eksponentialfordelt med intensitet 1/4. Peter har allerede ventet 5 minutter. "
            "Hvad er sandsynligheden for at han skal vente mindst 3 minutter mere?")
    ex, _, v = _solve(dist_exponential.TEMPLATE, text)
    _eq(v, sp.exp(-R(3, 4)))
    _, _, v = _solve(dist_exponential.TEMPLATE, "T er eksponentialfordelt med rate 2. Find P(T > 5 | T > 2).")
    _eq(v, sp.exp(-6))


def test_exponential_ambiguous():
    assert not dist_exponential.TEMPLATE.extract("T er eksponentialfordelt med parameter 2. Find P(T > 1).").complete
    assert not dist_exponential.TEMPLATE.extract(
        "Der kommer i gennemsnit 3 kunder per time; ventetiden er eksponentialfordelt. Find P(T > 1)?").complete


# ---------------------------------------------------------------- normal

def test_normal_variance_parameter():
    text = "Lad X være normalfordelt med middelværdi 1 og varians 4. Hvad er P(X > 3)?"
    ex, steps, v = _solve(dist_normal_standardise.TEMPLATE, text)
    _eq(v, 1 - Phi(1))
    _eq(v, stats.P(stats.Normal("X", 1, 2) > 3))
    assert any(r"\Phi\left(1\right)" in (s.substituted or "") for s in steps)
    assert v.has(sp.erf)  # kept exact


def test_normal_notation_interval_and_sd():
    _, steps, v = _solve(dist_normal_standardise.TEMPLATE, "X ~ N(1,4). Find P(0 < X < 3).")
    _eq(v, Phi(1) - Phi(-R(1, 2)))
    _, _, v = _solve(dist_normal_standardise.TEMPLATE, "Højden er normalfordelt med middelværdi 175 og spredning "
                                                       "10. Hvad er sandsynligheden for at højden er over 190?")
    _eq(v, 1 - Phi(R(3, 2)))


def test_normal_ambiguous():
    assert not dist_normal_standardise.TEMPLATE.extract("X er normalfordelt. Hvad er P(X > 3)?").complete
    ex = dist_normal_standardise.TEMPLATE.extract("X ~ N(0,5,2). Find P(X < 1).")
    assert not ex.complete and any("decimal comma" in n for n in ex.notes)


# ---------------------------------------------------------------- uniform

def test_uniform():
    _, _, v = _solve(dist_uniform.TEMPLATE, "X er ligefordelt på intervallet [0, 10]. Hvad er P(X > 7)?")
    _eq(v, stats.P(stats.Uniform("X", 0, 10) > 7))
    _, _, v = _solve(dist_uniform.TEMPLATE, "X er uniformt fordelt mellem 2 og 6. Find variansen af X.")
    assert v == R(4, 3)
    _, _, v = _solve(dist_uniform.TEMPLATE, "X ~ U(0,4). Find P(1 < X < 3).")
    assert v == R(1, 2)


def test_uniform_ambiguous():
    assert not dist_uniform.TEMPLATE.extract("X er ligefordelt på [0,5,2]. Find P(X < 1).").complete
    assert not dist_uniform.TEMPLATE.extract("X er ligefordelt. Find P(X < 1).").complete


# ---------------------------------------------------------------- linearity

def test_linearity_var_scaling():
    text = "Lad X have E(X) = 2 og Var(X) = 3. Find Var(3X - 2)."
    _, _, v = _solve(moments_linearity.TEMPLATE, text)
    assert v == 27
    assert _fires(moments_linearity.TEMPLATE, text) >= 2


def test_linearity_independent_sum_and_mean():
    _, _, v = _solve(moments_linearity.TEMPLATE, "X og Y er uafhængige med E(X) = 1, Var(X) = 2, E(Y) = 3 og "
                                                 "Var(Y) = 4. Hvad er Var(2X - Y)?")
    assert v == 12
    _, _, v = _solve(moments_linearity.TEMPLATE, "E(X) = 1 og E(Y) = -2. Find E(3X + 2Y - 1).")
    assert v == -2
    _, _, v = _solve(moments_linearity.TEMPLATE, "X har middelværdi 2 og varians 5. Hvad er E(X^2)?")
    assert v == 9
    _, _, v = _solve(moments_linearity.TEMPLATE, "X har middelværdi 2 og spredning 3. Hvad er spredningen af 2X + 1?")
    assert v == 6


def test_linearity_needs_independence():
    ex = moments_linearity.TEMPLATE.extract("Lad E(X) = 1, Var(X) = 2, E(Y) = 3 og Var(Y) = 4. Hvad er Var(X + Y)?")
    assert not ex.complete and "independen" in ex.notes[-1]


# ---------------------------------------------------------------- CLT / sums

def test_sum_of_normals_iid():
    text = ("Vægten af en pakke er normalfordelt med middelværdi 2 og varians 0,25. En kasse indeholder 16 "
            "uafhængige pakker. Hvad er sandsynligheden for at den samlede vægt er over 33?")
    ex, _, v = _solve(dist_clt_sum.TEMPLATE, text)
    _eq(v, 1 - Phi(R(1, 2)))
    _eq(v, stats.P(stats.Normal("S", 32, 2) > 33))


def test_clt_average():
    text = ("Levetiden af en komponent har middelværdi 10 og spredning 4. Vi har 64 uafhængige komponenter. "
            "Hvad er sandsynligheden for at gennemsnittet er mindre end 9?")
    ex, steps, v = _solve(dist_clt_sum.TEMPLATE, text)
    _eq(v, Phi(-2))
    assert any("CLT" in n for n in ex.notes)
    assert any(r"1 - \Phi\left(2\right)" in (s.substituted or "") for s in steps)


def test_named_normals():
    _, _, v = _solve(dist_clt_sum.TEMPLATE, "X ~ N(1, 4) og Y ~ N(2, 5) er uafhængige. Find P(X + Y > 6).")
    _eq(v, stats.P(stats.Normal("X", 1, 2) + stats.Normal("Y", 2, sp.sqrt(5)) > 6))


def test_clt_ambiguous():
    assert not dist_clt_sum.TEMPLATE.extract("X ~ N(1, 4) og Y ~ N(2, 5). Find P(X - Y < 0).").complete
    ex = dist_clt_sum.TEMPLATE.extract("Et kast med en terning har middelværdi 3,5 og varians 35/12. Der kastes "
                                       "100 uafhængige kast. Hvad er sandsynligheden for at summen er mindst 300?")
    assert not ex.complete and "continuity" in ex.notes[-1]


# ---------------------------------------------------------------- discrete table

def test_table_rows_variance():
    text = ("Den stokastiske variabel X har fordelingen\nx: 0 1 2 3\nP(X=x): 0,1 0,2 0,3 0,4\n"
            "Hvad er variansen af X?")
    _, _, v = _solve(moments_discrete_table.TEMPLATE, text)
    X = stats.FiniteRV("X", {0: R(1, 10), 1: R(2, 10), 2: R(3, 10), 3: R(4, 10)})
    assert v == stats.variance(X) == 1


def test_table_pairs_event_and_second_moment():
    base = "Lad P(X = 0) = 1/4, P(X = 1) = 1/2 og P(X = 2) = 1/4. "
    _, _, v = _solve(moments_discrete_table.TEMPLATE, base + "Find P(X >= 1).")
    assert v == R(3, 4)
    _, _, v = _solve(moments_discrete_table.TEMPLATE, base + "Find E(X^2).")
    assert v == R(3, 2)
    _, _, v = _solve(moments_discrete_table.TEMPLATE, base + "Hvad er middelværdien af X?")
    assert v == 1


def test_table_ambiguous():
    assert not moments_discrete_table.TEMPLATE.extract("Fordelingen er\nx 0 1 2\np 0,2 c 0,5\nFind E(X).").complete
    assert not moments_discrete_table.TEMPLATE.extract(
        "Lad P(X = 0) = 1/4, P(X = 1) = 1/2 og P(X = 3) = 1/8. Find E(X).").complete


# ---------------------------------------------------------------- robustness

CROSS_TEXTS = [POISSON_DA,
               "Ventetiden T er eksponentialfordelt med middelværdi 2. Hvad er P(T > 3)?",
               "X ~ N(1,4). Find P(0 < X < 3).", "X er ligefordelt på intervallet [0, 10]. Hvad er P(X > 7)?",
               "Lad X have E(X) = 2 og Var(X) = 3. Find Var(3X - 2).",
               "Den stokastiske variabel X har fordelingen\nx: 0 1 2 3\nP(X=x): 0,1 0,2 0,3 0,4\nHvad er E(X)?",
               "Spørgsmål 3. En mønt kastes 10 gange. Hvad er sandsynligheden for mindst 2 plat? 1 □ 0,5 2 □ 1/4",
               "", "?", "P(X > ) = ,", "N(μ, σ²) og P(a < X < b)"]


@pytest.mark.parametrize("t", TEMPLATES, ids=lambda t: t.id)
def test_extract_never_crashes_and_quotes_are_verbatim(t):
    for text in CROSS_TEXTS:
        ex = t.extract(text)
        for g in ex.givens:
            assert g.quote in text
        if ex.complete:
            assert t.solve({g.symbol: g for g in ex.givens})[-1].value is not None
