from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from importlib import resources

from fastapi.testclient import TestClient

from dtu02405.api.app import create_app
from dtu02405.learning import flashcards as fc

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def test_seed_file_is_valid() -> None:
    cards = fc.load_seed()
    tax = json.loads(resources.files("dtu02405.seed").joinpath("taxonomy.json").read_text(encoding="utf-8"))
    codes = {t["code"] for t in tax["topics"]}
    assert len(cards) >= 100
    assert len({c["slug"] for c in cards}) == len(cards)
    for c in cards:
        assert c["deck"] in fc.DECKS, c["slug"]
        assert c["topic_code"] in codes, c["slug"]
        assert c["front"].strip() and c["back"].strip(), c["slug"]
    assert {c["deck"] for c in cards} == set(fc.DECKS)


def test_seeding_is_idempotent_and_keeps_review_state(conn) -> None:
    n = fc.ensure_seeded(conn)
    assert n > 0
    card = fc.list_cards(conn)[0]
    fc.review(conn, card["id"], 2, now=NOW)
    fc.ensure_seeded(conn, force=True)
    assert conn.execute("SELECT COUNT(*) FROM flashcard").fetchone()[0] == n
    again = fc.get_card(conn, card["id"], now=NOW)
    assert again is not None and again["review"] is not None and again["review"]["reps"] == 1


def test_schedule_grows_intervals_and_resets_on_again() -> None:
    s1 = fc.schedule(None, 2, NOW)
    assert s1.due_at == NOW + timedelta(days=1)
    s2 = fc.schedule(s1.state, 2, NOW)
    assert s2.state.interval_days >= 3
    s3 = fc.schedule(s2.state, 2, NOW)
    assert s3.state.interval_days > s2.state.interval_days
    lapse = fc.schedule(s3.state, 0, NOW)
    assert lapse.state.reps == 0 and lapse.state.lapses == 1 and lapse.due_at < NOW + timedelta(hours=1)
    assert fc.schedule(None, 3, NOW).state.interval_days > fc.schedule(None, 1, NOW).state.interval_days


def test_topic_filter_matches_chapter_prefix(conn) -> None:
    fc.ensure_seeded(conn)
    ch4 = fc.list_cards(conn, topic="4")
    assert ch4 and all(c["topic_code"] == "4" or c["topic_code"].startswith("4.") for c in ch4)
    rec = fc.list_cards(conn, deck="recognition", topic="4.2")
    assert rec and all(c["deck"] == "recognition" for c in rec)


def test_api_round_trip(settings) -> None:
    client = TestClient(create_app(settings))
    stats = client.get("/flashcards/stats").json()
    assert stats["total"]["total"] >= 100 and stats["total"]["new"] == stats["total"]["total"]
    due = client.get("/flashcards/due", params={"deck": "distribution", "limit": 5}).json()
    assert len(due["cards"]) == 5
    cid = due["cards"][0]["id"]
    r = client.post(f"/flashcards/{cid}/review", json={"grade": 2})
    assert r.status_code == 200 and r.json()["review"]["reps"] == 1
    assert client.post(f"/flashcards/{cid}/review", json={"grade": 7}).status_code == 422
    assert client.delete(f"/flashcards/{cid}").status_code == 403  # seed cards stay
    new = client.post("/flashcards", json={"deck": "formula", "front": "E[aX+b]", "back": "aE[X]+b",
                                           "topic_code": "3.2"})
    assert new.status_code == 201 and new.json()["source"] == "user"
    assert client.post("/flashcards", json={"deck": "nope", "front": "x", "back": "y"}).status_code == 400
    assert any(c["front"] == "E[aX+b]" for c in client.get("/flashcards", params={"q": "aX+b"}).json())
    assert client.delete(f"/flashcards/{new.json()['id']}").status_code == 200
