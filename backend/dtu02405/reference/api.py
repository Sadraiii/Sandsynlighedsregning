"""HTTP routes for the formula and distribution reference."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from .store import KINDS, get_entry, list_entries, search_entries


def make_router(db: Callable[[], Iterator[sqlite3.Connection]]) -> APIRouter:
    router = APIRouter(prefix="/reference", tags=["reference"])

    def _kind(kind: str | None) -> str | None:
        if kind is not None and kind not in KINDS:
            raise HTTPException(400, f"kind must be one of {', '.join(KINDS)}")
        return kind

    @router.get("")
    def reference(kind: str | None = None, full: bool = False,
                  conn: sqlite3.Connection = Depends(db)) -> list[dict[str, Any]]:
        """All entries in display order. full=true returns complete bodies (the UI caches them)."""
        return list_entries(conn, _kind(kind), full=full)

    @router.get("/search")
    def reference_search(q: str = Query(..., min_length=1), kind: str | None = None,
                         limit: int = Query(20, ge=1, le=100),
                         conn: sqlite3.Connection = Depends(db)) -> list[dict[str, Any]]:
        return search_entries(conn, q, _kind(kind), limit)

    @router.get("/{slug}")
    def reference_entry(slug: str, conn: sqlite3.Connection = Depends(db)) -> dict[str, Any]:
        entry = get_entry(conn, slug)
        if entry is None:
            raise HTTPException(404, "no such reference entry")
        return entry

    return router
