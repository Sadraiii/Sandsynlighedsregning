"""Templates for Pitman chapters 4-6: change of variable, cdf, min/max, gamma, joint densities,
covariance, conditional expectation, bivariate normal."""
from __future__ import annotations

import re

import pytest
import sympy as sp

from dtu02405.solver.model import MethodTemplate, to_jsonable
from dtu02405.solver.quantities import normalise
from dtu02405.solver.templates import (dist_cdf_method, dist_gamma_poisson_process, joint_bivariate_normal,
                                       joint_conditional_expectation, joint_covariance, joint_density_region,
                                       transform_change_of_variable, transform_min_max)
from dtu02405.solver.templates.transform_change_of_variable import X, Y, safe_expr

x, y, t = X, Y, sp.Symbol("t", positive=True)
Phi = joint_bivariate_normal.Phi

# template, complete question, expected result, insufficient question
CASES = [
    (transform_change_of_variable.TEMPLATE,
     "Lad X være eksponentialfordelt med intensitet 2. Bestem tætheden af Y = sqrt(X).",
     4 * y * sp.exp(-2 * y**2),
     "X er kontinuert fordelt. Find tætheden af Y = X 2."),
    (transform_change_of_variable.TEMPLATE,
     "X har tæthed f(x) = 2x for 0 < x < 1. Find tætheden af Y = 1/X.",
     2 / y**3,
     "X er uniformt fordelt på (-1,1). Find tætheden af Y = X^2."),
    (dist_cdf_method.TEMPLATE,
     "X har fordelingsfunktionen F(x) = x^2 for 0 ≤ x ≤ 1. Find P(0,5 < X ≤ 2).",
     sp.Rational(3, 4),
     "Fordelingsfunktionen F for X er vist i figuren. Find P(1 < X ≤ 2)."),
    (dist_cdf_method.TEMPLATE,
     "En levetid X er eksponentialfordelt med middelværdi 2 år. Find medianen.",
     2 * sp.log(2),
     "Find medianen af X."),
    (transform_min_max.TEMPLATE,
     "X og Y er uafhængige og eksponentialfordelte med intensiteter 2 og 3. Lad M = min(X, Y). Find P(M > 1/2).",
     sp.exp(-sp.Rational(5, 2)),
     "Et system fejler, når den første af to komponenter fejler. Hvad er sandsynligheden for at systemet holder?"),
    (transform_min_max.TEMPLATE,
     "X og Y er uafhængige og eksponentialfordelte med intensiteter 1 og 2. Find E(max(X, Y)).",
     sp.Rational(7, 6),
     "Find E(max(X, Y)) for to uafhængige levetider."),
    (dist_gamma_poisson_process.TEMPLATE,
     "Kunder ankommer til en butik som en Poissonproces med intensitet 2 pr. minut. Lad T være tidspunktet "
     "for den 3. ankomst. Find P(T > 1).",
     5 * sp.exp(-2),
     "Kunder ankommer som en Poissonproces. Hvornår kommer den tredje kunde?"),
    (joint_density_region.TEMPLATE,
     "X og Y har simultan tæthed f(x,y) = cxy for 0 < x < 1, 0 < y < 1. Find P(X < Y).",
     sp.Rational(1, 2),
     "X og Y har simultan tæthed f(x, y) = c x y 2 på trekanten i figuren. Find c."),
    (joint_density_region.TEMPLATE,
     "X og Y har simultan tæthed f(x,y) = 6x for 0 < x < y < 1. Find den marginale tæthed for X.",
     6 * x * (1 - x),
     "X og Y har simultan tæthed f(x,y) = 3xy for 0 < x < 1, 0 < y < 1. Find P(X < Y)."),
    (joint_covariance.TEMPLATE,
     "Om X og Y vides at Var(X) = 4, Var(Y) = 9 og Cov(X,Y) = 1. Find Var(2X - 3Y).",
     sp.Integer(85),
     "Var(X) = 4 og Var(Y) = 9. Find Var(X + Y)."),
    (joint_covariance.TEMPLATE,
     "E(X) = 1, E(Y) = 2, E(XY) = 3, Var(X) = 1 og Var(Y) = 4. Bestem Corr(X, Y).",
     sp.Rational(1, 2),
     "Bestem korrelationen mellem X og Y."),
    (joint_conditional_expectation.TEMPLATE,
     "X er uniformt fordelt på (0,2). Givet X er E(Y|X) = 3X og Var(Y|X) = X^2. Find Var(Y).",
     sp.Rational(13, 3),
     "Givet X = x er Y binomialfordelt med parametre x og 1/2, og X er uniformt fordelt på (0,2). Find E(Y)."),
    (joint_bivariate_normal.TEMPLATE,
     "(X, Y) er bivariat normalfordelt med X ~ N(1, 4), Y ~ N(2, 9) og korrelation 0,5. Find P(2X - Y ≤ 3).",
     Phi(3 / sp.sqrt(13)),
     "X ~ N(1, 4) og Y ~ N(2, 9) med korrelation 0,5. Find P(X > Y)."),
    (joint_bivariate_normal.TEMPLATE,
     "X og Y er bivariat normalfordelte; X har middelværdi 1 og varians 4. Y har middelværdi 2 og "
     "standardafvigelse 3. Korrelationen er -0,5. Find E(Y | X = 3).",
     sp.Rational(1, 2),
     "X og Y er normalfordelte. Find E(Y | X = 3)."),
]
IDS = [f"{c[0].id}-{i}" for i, c in enumerate(CASES)]
ALL_T: list[MethodTemplate] = sorted({c[0].id: c[0] for c in CASES}.values(), key=lambda m: m.id)


def _solve(tpl: MethodTemplate, text: str, valued: bool = True):
    ex = tpl.extract(text)
    assert ex.complete, ex.notes
    for gv in ex.givens:
        assert gv.quote and gv.quote in text, gv.quote
    steps = tpl.solve({gv.symbol: gv for gv in ex.givens})
    assert steps and (steps[-1].value is not None or not valued)
    to_jsonable(steps)
    to_jsonable(ex)
    return ex, steps


@pytest.mark.parametrize("tpl,text,expected,_bad", CASES, ids=IDS)
def test_complete_question_solves(tpl, text, expected, _bad):
    _, steps = _solve(tpl, text)
    assert sp.simplify(steps[-1].value - expected) == 0


@pytest.mark.parametrize("tpl,_text,_expected,bad", CASES, ids=IDS)
def test_insufficient_text_is_incomplete(tpl, _text, _expected, bad):
    ex = tpl.extract(bad)
    assert not ex.complete
    assert ex.notes
    for gv in ex.givens:
        assert gv.quote in bad


@pytest.mark.parametrize("tpl", ALL_T, ids=[t.id for t in ALL_T])
def test_triggers_compile_and_fire(tpl):
    for trig in tpl.triggers:
        re.compile(trig.pattern)
    texts = [c[1] for c in CASES if c[0] is tpl]
    for text in texts:
        assert any(re.search(tr.pattern, normalise(text)) for tr in tpl.triggers), text
    assert tpl.recognise and tpl.method and tpl.formulas and tpl.traps
    for ref in tpl.refs:
        assert ref.label.startswith("Pitman section")


# ---- cross-checks with independent SymPy computations

def test_change_of_variable_integrates_to_one():
    _, steps = _solve(transform_change_of_variable.TEMPLATE,
                      "Lad X være uniformt fordelt på (0,1). Find tætheden for Y = -log(X).")
    assert sp.integrate(steps[-1].value, (y, 0, sp.oo)) == 1


def test_min_max_against_direct_integration():
    _, steps = _solve(transform_min_max.TEMPLATE,
                      "Lad X1, ..., X5 være uafhængige og uniformt fordelt på (0,1). Find P(max(X1,...,X5) ≤ 0.5).")
    assert steps[-1].value == sp.Rational(1, 2) ** 5
    _, steps = _solve(transform_min_max.TEMPLATE,
                      "Tre uafhængige komponenter har eksponentialfordelte levetider med middelværdi 2. "
                      "Find E(min(X1,X2,X3)).")
    assert steps[-1].value == sp.Rational(2, 3)


def test_gamma_against_density():
    _, steps = _solve(dist_gamma_poisson_process.TEMPLATE,
                      "Kunder ankommer til en butik som en Poissonproces med intensitet 2 pr. minut. Lad T være "
                      "tidspunktet for den 3. ankomst. Find P(T > 1).")
    lam, r = 2, 3
    dens = lam**r * t ** (r - 1) * sp.exp(-lam * t) / sp.factorial(r - 1)
    assert sp.simplify(sp.integrate(dens, (t, 1, sp.oo)) - steps[-1].value) == 0
    _, steps = _solve(dist_gamma_poisson_process.TEMPLATE,
                      "Opkald kommer som en Poisson proces med rate 4 per time. Find E(T_5), hvor T_5 er "
                      "tidspunktet for 5. opkald.")
    assert steps[-1].value == sp.Rational(5, 4)


def test_joint_density_against_direct_integration():
    _, steps = _solve(joint_density_region.TEMPLATE,
                      "X og Y har simultan tæthed f(x,y) = 6x for 0 < x < y < 1. Find P(X + Y < 1).")
    direct = sp.integrate(6 * x, (y, x, 1 - x), (x, 0, sp.Rational(1, 2)))
    assert steps[-1].value == direct == sp.Rational(1, 4)
    _, steps = _solve(joint_density_region.TEMPLATE,
                      "Den simultane tæthed er f(x,y) = 2e^(-x-2y) for x > 0, y > 0. Er X og Y uafhængige?", False)
    assert "yes" in steps[-1].substituted
    _, steps = _solve(joint_density_region.TEMPLATE,
                      "X og Y har simultan tæthed f(x,y) = 8xy for 0 < x < y < 1. Er X og Y uafhængige?", False)
    assert "no" in steps[-1].substituted


def test_covariance_variants():
    _, steps = _solve(joint_covariance.TEMPLATE,
                      "X og Y er uafhængige med Var(X) = 2 og Var(Y) = 3. Find SD(X - 2Y).")
    assert steps[-1].value == sp.sqrt(14)
    _, steps = _solve(joint_covariance.TEMPLATE, "Var(X) = 2, Var(Y) = 3, Cov(X,Y) = 1. Find Cov(X + Y, X - Y).")
    assert steps[-1].value == -1
    _, steps = _solve(joint_covariance.TEMPLATE,
                      "Var(X) = 4, Var(Y) = 9 og korrelationen mellem X og Y er 0,5. Find Var(X + Y).")
    assert steps[-1].value == 19


def test_conditional_expectation_moments_and_poisson():
    _, steps = _solve(joint_conditional_expectation.TEMPLATE,
                      "Om X vides E(X) = 2 og Var(X) = 1. Desuden er E(Y | X) = 2X + 1 og Var(Y | X) = 3. Find Var(Y).")
    assert steps[-1].value == 7
    _, steps = _solve(joint_conditional_expectation.TEMPLATE,
                      "N er Poissonfordelt med parameter 4. Det oplyses at E(Y|N) = N/2 og Var(Y|N) = N/4. Find Var(Y).")
    assert steps[-1].value == 2  # E(N/4) + Var(N/2) = 1 + 1


def test_bivariate_independent_sum():
    _, steps = _solve(joint_bivariate_normal.TEMPLATE,
                      "X og Y er uafhængige og normalfordelte med middelværdi 0 og varians 1. Find P(X + Y > 2).")
    assert sp.N(steps[-1].value - (1 - Phi(sp.sqrt(2)))) == 0


def test_safe_expr_refuses_ambiguous_forms():
    v = {"x": x}
    assert safe_expr("1 - e^(-2x)", v) == 1 - sp.exp(-2 * x)
    assert safe_expr("x²", v) == x**2
    for bad in ("e^-2x", "1/2x", "x 2", "2 x", "foo(x)"):
        assert safe_expr(bad, v) is None, bad
