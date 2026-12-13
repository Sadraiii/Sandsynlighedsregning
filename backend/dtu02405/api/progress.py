"""API routes for learning mode: progress and weakness tracking (see learning/stats.py)."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator

from fastapi import APIRouter, Depends, HTTPException, Query

from ..learning import stats


def build_router(db: Callable[[], Iterator[sqlite3.Connection]]) -> APIRouter:
    """`db` is the FastAPI dependency that yields a connection (use Depends(db))."""
    router = APIRouter(tags=["progress"])

    @router.get("/progress/summary")
    def progress_summary(conn: sqlite3.Connection = Depends(db)) -> dict:
        return stats.summary(conn)

    @router.get("/progress/topics")
    def progress_topics(conn: sqlite3.Connection = Depends(db)) -> dict:
        return stats.topics_view(conn)

    @router.get("/progress/recommendations")
    def progress_recommendations(limit: int = Query(default=5, ge=1, le=20),
                                 conn: sqlite3.Connection = Depends(db)) -> list[dict]:
        return stats.recommend(conn, limit=limit)

    @router.get("/progress/missed")
    def progress_missed(limit: int = Query(default=20, ge=1, le=100),
                        conn: sqlite3.Connection = Depends(db)) -> list[dict]:
        return stats.missed(conn, limit=limit)

    @router.delete("/progress")
    def progress_reset(confirm: bool = False, include_exam_sessions: bool = False,
                       conn: sqlite3.Connection = Depends(db)) -> dict:
        if not confirm:
            raise HTTPException(400, "add confirm=true to delete all progress")
        return stats.reset(conn, include_exam_sessions=include_exam_sessions)

    return router
