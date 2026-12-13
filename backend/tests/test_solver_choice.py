"""Template choice across all registered templates (no archive needed)."""
from __future__ import annotations

import pytest

from dtu02405.solver.engine import solve

CASES = {
    "conditional.multiplication_rule": "Sandsynligheden for at toget kommer til tiden er 1/3. For de tog, der kommer "
    "til tiden, er der en sandsynlighed på 1/5 for at finde en siddeplads. Hvad er sandsynligheden for, at toget "
    "kommer til tiden og pendleren får en siddeplads?",
    "conditional.bayes": "En test er positiv hos 95% af de syge og hos 2% af de raske. 1% af befolkningen er syge. "
    "Givet at testen er positiv, hvad er sandsynligheden for at personen er syg?",
    "dist.exponential": "Levetiden T af en komponent er eksponentialfordelt med intensitet 2. Find P(T > 1).",
    "dist.normal_standardise": "X er normalfordelt med middelværdi 1 og varians 4. Find P(X > 3).",
    "dist.poisson": "Antallet af fejl er Poissonfordelt med middelværdi 3. Find sandsynligheden for præcis 2 fejl.",
    "joint.covariance": "Var(X)=2, Var(Y)=3 og Cov(X,Y)=1. Find Var(X+2Y).",
    "transform.min_max": "X og Y er uafhængige og eksponentialfordelte med intensiteter 2 og 3. "
    "Find P(min(X,Y) > 1).",
}


@pytest.mark.parametrize("want", CASES)
def test_choice_and_result(conn, want: str) -> None:
    r = solve(conn, CASES[want])
    assert r["template"]["id"] == want
    assert r["sections"]["F"]["result"] is not None, r["sections"]["B"]["notes"]
    assert r["sections"]["F"]["agreement"] == "no_official"


def test_problem_type_map_uses_real_codes() -> None:
    import json
    from importlib import resources

    from dtu02405.solver.classify import PROBLEM_TYPES
    from dtu02405.solver.templates import BY_ID

    codes = {t["code"] for t in json.loads(
        resources.files("dtu02405.seed").joinpath("taxonomy.json").read_text(encoding="utf-8"))["topics"]}
    assert set(PROBLEM_TYPES) <= set(BY_ID)
    for tid, cs in PROBLEM_TYPES.items():
        assert set(cs) <= codes, (tid, set(cs) - codes)
