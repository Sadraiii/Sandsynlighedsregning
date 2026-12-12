"""API routes for learning mode: the exam simulator (see learning/exam_sim.py)."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..learning import exam_sim as sim


class StartRequest(BaseModel):
    source: str
    language: str | None = None
    duration_minutes: int = Field(default=240, ge=1, le=720)
    seed: int | None = None
    chapters: list[str] | None = None


class AnswerRequest(BaseModel):
    chosen_option: int | None = Field(default=None, ge=1, le=6)
    flagged: bool = False


def build_router(db: Callable[[], Iterator[sqlite3.Connection]]) -> APIRouter:
    """`db` is the FastAPI dependency that yields a connection (use Depends(db))."""
    router = APIRouter(prefix="/exam-sim", tags=["exam_sim"])

    def guard(fn: Callable[[], dict | list]) -> dict | list:
        try:
            return fn()
        except sim.SessionNotFound as e:
            raise HTTPException(404, str(e)) from None
        except (sim.SessionClosed, sim.SessionRunning) as e:
            raise HTTPException(409, str(e)) from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @router.get("/sources")
    def sources(conn: sqlite3.Connection = Depends(db)) -> dict:
        return sim.list_sources(conn)

    @router.post("/sessions")
    def start(req: StartRequest, conn: sqlite3.Connection = Depends(db)) -> dict:
        return guard(lambda: sim.start_session(conn, req.source, req.language, duration_s=req.duration_minutes * 60,
                                               seed=req.seed, chapters=req.chapters))  # type: ignore[return-value]

    @router.get("/sessions")
    def sessions(conn: sqlite3.Connection = Depends(db)) -> list[dict]:
        return sim.list_sessions(conn)

    @router.get("/sessions/{session_id}")
    def session(session_id: int, conn: sqlite3.Connection = Depends(db)) -> dict:
        return guard(lambda: sim.get_session(conn, session_id))  # type: ignore[return-value]

    @router.put("/sessions/{session_id}/answers/{position}")
    def put_answer(session_id: int, position: int, req: AnswerRequest,
                   conn: sqlite3.Connection = Depends(db)) -> dict:
        return guard(lambda: sim.answer(conn, session_id, position, req.chosen_option,
                                        req.flagged))  # type: ignore[return-value]

    @router.post("/sessions/{session_id}/finish")
    def finish(session_id: int, conn: sqlite3.Connection = Depends(db)) -> dict:
        return guard(lambda: sim.finish(conn, session_id))  # type: ignore[return-value]

    @router.get("/sessions/{session_id}/results")
    def results(session_id: int, conn: sqlite3.Connection = Depends(db)) -> dict:
        return guard(lambda: sim.results(conn, session_id))  # type: ignore[return-value]

    return router
