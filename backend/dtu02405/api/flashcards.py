"""API routes for learning mode: flashcards (spaced repetition, local only)."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..learning import flashcards as fc


class ReviewRequest(BaseModel):
    grade: int = Field(ge=0, le=3)


class NewCard(BaseModel):
    deck: str
    front: str = Field(min_length=1, max_length=5000)
    back: str = Field(min_length=1, max_length=5000)
    topic_code: str | None = None
    reference: str | None = Field(default=None, max_length=200)


def build_router(db: Callable[[], Iterator[sqlite3.Connection]]) -> APIRouter:
    """`db` is the FastAPI dependency that yields a connection (use Depends(db))."""
    router = APIRouter(tags=["flashcards"])

    def seeded(conn: sqlite3.Connection = Depends(db)) -> sqlite3.Connection:
        fc.ensure_seeded(conn)
        return conn

    @router.get("/flashcards")
    def list_cards(deck: str | None = None, topic: str | None = None, q: str | None = Query(None, max_length=200),
                   conn: sqlite3.Connection = Depends(seeded)) -> list[dict]:
        return fc.list_cards(conn, deck=deck or None, topic=topic or None, q=q)

    @router.get("/flashcards/due")
    def due(deck: str | None = None, topic: str | None = None, limit: int = Query(20, ge=1, le=200),
            conn: sqlite3.Connection = Depends(seeded)) -> dict:
        counts = fc.count_due(conn, deck=deck or None, topic=topic or None)
        cards = fc.due_cards(conn, deck=deck or None, topic=topic or None, limit=limit)
        return {"cards": cards, "due_count": counts["due"], "new_count": counts["new"]}

    @router.get("/flashcards/stats")
    def stats(conn: sqlite3.Connection = Depends(seeded)) -> dict:
        decks = fc.deck_stats(conn)
        total = {k: sum(d[k] for d in decks) for k in ("total", "due", "new", "learned")}
        return {"decks": decks, "total": total}

    @router.post("/flashcards/{card_id}/review")
    def review(card_id: int, req: ReviewRequest, conn: sqlite3.Connection = Depends(seeded)) -> dict:
        try:
            return fc.review(conn, card_id, req.grade)
        except KeyError:
            raise HTTPException(404, "flashcard not found") from None

    @router.post("/flashcards", status_code=201)
    def add(req: NewCard, conn: sqlite3.Connection = Depends(seeded)) -> dict:
        try:
            return fc.add_card(conn, req.deck, req.front, req.back, req.topic_code, req.reference)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.delete("/flashcards/{card_id}")
    def delete(card_id: int, conn: sqlite3.Connection = Depends(seeded)) -> dict:
        try:
            fc.delete_card(conn, card_id)
        except KeyError:
            raise HTTPException(404, "flashcard not found") from None
        except PermissionError as e:
            raise HTTPException(403, str(e)) from None
        return {"deleted": card_id}

    return router
