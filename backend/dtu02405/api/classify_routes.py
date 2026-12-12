"""Classification and exam-statistics endpoints."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from ..classify import stats, store


class ManualClassification(BaseModel):
    section: str
    problem_type: str | None = None


def make_router(db_dependency: Callable) -> APIRouter:
    router = APIRouter()

    @router.get("/classify/stats")
    def classify_stats(level: str = Query(default="section", pattern="^(section|chapter)$"),
                       include_review: bool = True, include_practice: bool = False,
                       conn: sqlite3.Connection = Depends(db_dependency)) -> dict:
        return stats.topic_frequency(conn, level=level, include_review=include_review,
                                     include_practice=include_practice)

    @router.get("/classify/review-queue")
    def classify_review_queue(limit: int = Query(default=100, ge=1, le=1000),
                              conn: sqlite3.Connection = Depends(db_dependency)) -> list[dict]:
        return stats.review_queue(conn, limit)

    @router.get("/classify/tags")
    def classify_tags(conn: sqlite3.Connection = Depends(db_dependency)) -> list[dict]:
        return stats.tag_table(conn)

    @router.post("/classify/run")
    def classify_run(conn: sqlite3.Connection = Depends(db_dependency)) -> dict:
        return store.classify_all(conn).to_dict()

    @router.get("/questions/{question_id}/classification")
    def get_classification(question_id: int, conn: sqlite3.Connection = Depends(db_dependency)) -> dict:
        result = stats.question_classification(conn, question_id)
        if result is None:
            raise HTTPException(404, "question not found")
        return result

    @router.post("/questions/{question_id}/classification")
    def set_classification(question_id: int, body: ManualClassification,
                           conn: sqlite3.Connection = Depends(db_dependency)) -> dict:
        if conn.execute("SELECT 1 FROM question WHERE id = ?", (question_id,)).fetchone() is None:
            raise HTTPException(404, "question not found")
        try:
            store.set_manual(conn, question_id, body.section, body.problem_type)
        except KeyError as exc:
            raise HTTPException(422, f"unknown topic code: {exc.args[0]}") from exc
        return stats.question_classification(conn, question_id)

    return router
