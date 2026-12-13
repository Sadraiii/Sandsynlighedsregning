"""Every distribution's stated mean and variance is re-derived with SymPy from its own density.

The spec lives in each entry's ``sympy`` block (never served to the UI). Densities with a
symbolic finite support are checked at the listed parameter values; the rest symbolically.
"""
from __future__ import annotations

import pytest
import sympy as sp

from dtu02405.reference import load_bundled

ASSUMPTIONS = {
    "positive": {"positive": True},
    "real": {"real": True},
    "probability": {"positive": True},
    "probability_open": {"positive": True},
    "positive_integer": {"positive": True, "integer": True},
}

DISTRIBUTIONS = [e for e in load_bundled() if e["kind"] == "distribution"]
UNIVARIATE = [e for e in DISTRIBUTIONS if e["sympy"]["type"] in ("discrete", "continuous")]


def _setup(spec: dict):
    syms = {name: sp.Symbol(name, **ASSUMPTIONS[kind]) for name, kind in spec["symbols"].items()}
    x = sp.Symbol(spec["x"], real=True)
    ns = {**syms, spec["x"]: x, "binomial": sp.binomial, "gamma": sp.gamma, "factorial": sp.factorial}
    parse = lambda s: sp.sympify(s, locals=ns)  # noqa: E731
    return syms, x, parse


def _moments(spec: dict, density, x, lo, hi):
    if spec["type"] == "discrete":
        op = lambda g: sp.summation(g * density, (x, lo, hi))  # noqa: E731
    else:
        op = lambda g: sp.integrate(g * density, (x, lo, hi))  # noqa: E731
    m0, m1, m2 = (sp.simplify(op(x**k)) for k in range(3))
    return m0, m1, sp.simplify(m2 - m1**2)


def _close(a, b) -> bool:
    diff = sp.simplify(sp.expand(sp.simplify(a - b)))
    if diff == 0:
        return True
    return diff.is_number and abs(complex(sp.N(diff, 30))) < 1e-20


def test_every_distribution_has_a_sympy_spec():
    assert {e["slug"] for e in DISTRIBUTIONS} >= {
        "bernoulli", "binomial", "hypergeometric", "poisson", "geometric", "uniform", "exponential",
        "gamma", "normal", "bivariate-normal", "chi-square"}
    assert all("sympy" in e for e in DISTRIBUTIONS)


@pytest.mark.parametrize("entry", UNIVARIATE, ids=lambda e: e["slug"])
def test_total_mass_mean_variance(entry):
    spec = entry["sympy"]
    syms, x, parse = _setup(spec)
    density = parse(spec["density"])
    lo, hi = (parse(str(b)) for b in spec["support"])
    mean, var = parse(spec["mean"]), parse(spec["variance"])
    cases = spec.get("check_at") or [{}]
    for values in cases:
        sub = {syms[k]: sp.Rational(str(v)) for k, v in values.items()}
        d, a, b = density.subs(sub), lo.subs(sub), hi.subs(sub)
        if spec["type"] == "continuous" and entry["slug"] == "uniform":
            # symbolic a < b: substitute b = a + w with w > 0 so SymPy knows the order
            w = sp.Symbol("w", positive=True)
            d, b = d.subs(syms["b"], syms["a"] + w), syms["a"] + w
            sub = {syms["b"]: syms["a"] + w}
        # a probability p in (0, 1): write p = 1/(1+w), w > 0, so SymPy knows |1-p| < 1
        for name, kind in spec["symbols"].items():
            if kind.startswith("probability") and name not in values:
                w = sp.Symbol(f"w_{name}", positive=True)
                d = d.subs(syms[name], 1 / (1 + w))
                sub = {**sub, syms[name]: 1 / (1 + w)}
        m0, m1, v = _moments(spec, d, x, a, b)
        assert _close(m0, 1), f"{entry['slug']} {values}: total mass {m0}"
        assert _close(m1, mean.subs(sub)), f"{entry['slug']} {values}: mean {m1} != {mean.subs(sub)}"
        assert _close(v, var.subs(sub)), f"{entry['slug']} {values}: variance {v} != {var.subs(sub)}"


@pytest.mark.parametrize("entry", [e for e in UNIVARIATE if "cdf" in e["sympy"]], ids=lambda e: e["slug"])
def test_cdf_matches_density(entry):
    spec = entry["sympy"]
    _, x, parse = _setup(spec)
    s = sp.Symbol("s", positive=True)
    cdf = sp.integrate(parse(spec["density"]).subs(x, s), (s, parse(str(spec["support"][0])), x))
    assert sp.simplify(cdf - parse(spec["cdf"])) == 0


def test_chi_square_is_gamma_half():
    """Pitman 5.3: chi-square(n) = gamma(n/2, 1/2)."""
    entries = {e["slug"]: e for e in DISTRIBUTIONS}
    n = sp.Symbol("n", positive=True, integer=True)
    t = sp.Symbol("t", positive=True)
    gs, gx, pg = _setup(entries["gamma"]["sympy"])
    gamma_density = pg(entries["gamma"]["sympy"]["density"]).subs({gs["r"]: n / 2, gs["lam"]: sp.Rational(1, 2), gx: t})
    cs, cx, pc = _setup(entries["chi-square"]["sympy"])
    chi = pc(entries["chi-square"]["sympy"]["density"]).subs({cs["n"]: n, cx: t})
    assert sp.simplify(gamma_density - chi) == 0


def test_bivariate_normal_moments_and_density():
    """Construction X = Z1, Y = ρZ1 + √(1-ρ²)Z2 has the stated moments and joint density (Pitman 6.5)."""
    z1, z2, x, y = sp.symbols("z1 z2 x y", real=True)
    rho = sp.Symbol("rho", real=True)
    phi = lambda z: sp.exp(-z**2 / 2) / sp.sqrt(2 * sp.pi)  # noqa: E731
    k = sp.sqrt(1 - rho**2)
    X, Y = z1, rho * z1 + k * z2

    def E(g):
        inner = sp.integrate(g * phi(z1) * phi(z2), (z1, -sp.oo, sp.oo))
        return sp.simplify(sp.integrate(inner, (z2, -sp.oo, sp.oo)))

    assert E(X) == 0 and E(Y) == 0
    assert sp.simplify(E(X**2) - 1) == 0 and sp.simplify(E(Y**2) - 1) == 0
    assert sp.simplify(E(X * Y) - rho) == 0
    # change of variables (z1, z2) -> (x, y): z1 = x, z2 = (y - ρx)/k, Jacobian 1/k
    transformed = phi(x) * phi((y - rho * x) / k) / k
    stated = sp.exp(-(x**2 - 2 * rho * x * y + y**2) / (2 * (1 - rho**2))) / (2 * sp.pi * k)
    assert sp.simplify(transformed - stated) == 0
    # conditional Y | X = x: Normal(ρx, 1-ρ²)
    cond = sp.simplify(stated / phi(x))
    expected = sp.exp(-(y - rho * x)**2 / (2 * (1 - rho**2))) / (sp.sqrt(2 * sp.pi) * k)
    assert sp.simplify(cond - expected) == 0
