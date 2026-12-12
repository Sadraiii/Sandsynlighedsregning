"""Reference loader and HTTP routes."""
from __future__ import annotations

from fastapi.testclient import TestClient

from dtu02405.api.app import create_app
from dtu02405.reference import ensure_loaded, load_bundled, search_entries


def test_bundle_is_valid_and_cites_pitman():
    entries = load_bundled()
    assert len(entries) >= 40
    for e in entries:
        assert e["pitman"] and all(p["section"] for p in e["pitman"]), e["slug"]
        assert e["example"]["steps"], e["slug"]


def test_exponential_uses_rate_and_flags_02402():
    exp = next(e for e in load_bundled() if e["slug"] == "exponential")
    assert exp["mean"] == r"\frac{1}{\lambda}"
    assert r"\lambda e^{-\lambda t}" in exp["formulas"][0]["latex"]
    assert any("β" in c["text"] or "beta" in c["text"] for c in exp["other_conventions"])
    for slug in ("gamma", "geometric"):
        e = next(x for x in load_bundled() if x["slug"] == slug)
        assert e["other_conventions"][0]["severity"] == "warning"


def test_reload_only_when_bundle_changes(conn):
    ensure_loaded(conn)
    assert ensure_loaded(conn, force=True) >= 40
    assert ensure_loaded(conn) == 0


def test_prefix_and_danish_search(conn):
    ensure_loaded(conn)
    assert search_entries(conn, "expo")[0]["slug"] == "exponential"
    assert search_entries(conn, "eksponentialfordeling")[0]["slug"] == "exponential"
    assert search_entries(conn, "bayes")[0]["slug"] == "bayes-rule"
    assert "hypergeometric" in [h["slug"] for h in search_entries(conn, "uden tilbagelægning")[:3]]


def test_routes(settings):
    client = TestClient(create_app(settings))
    full = client.get("/reference", params={"full": "true"}).json()
    assert {e["slug"] for e in full} >= {"normal", "bivariate-normal", "chi-square", "clt"}
    assert all("sympy" not in e for e in full)
    one = client.get("/reference/gamma").json()
    assert one["related_entries"] and one["pitman"][0]["section"] == "4.2"
    assert client.get("/reference/nope").status_code == 404
    assert client.get("/reference", params={"kind": "bad"}).status_code == 400
    hits = client.get("/reference/search", params={"q": "poisson", "kind": "distribution"}).json()
    assert hits[0]["slug"] == "poisson"
