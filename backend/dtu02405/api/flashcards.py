"""API routes for learning mode: flashcards. Filled in by the flashcards work."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator

from fastapi import APIRouter


def build_router(db: Callable[[], Iterator[sqlite3.Connection]]) -> APIRouter:
    """`db` is the FastAPI dependency that yields a connection (use Depends(db))."""
    router = APIRouter(tags=["flashcards"])
    return router
