"""API routes for learning mode: practice with real archived exam questions."""
from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..learning.attempts import record_attempt
from ..learning.hints import MAX_LEVEL, build_hints, solution_pages
from ..learning.practice import DIFFICULTIES, list_practice_questions, next_question
from ..learning.questions import LoadedQuestion, load_question
from ..learning.scoring import DONT_KNOW


class AnswerRequest(BaseModel):
    question_id: int
    chosen_option: int = Field(ge=1, le=6)
    hints_used: int = Field(default=0, ge=0, le=MAX_LEVEL)
    time_ms: int | None = Field(default=None, ge=0)


UNSCORED_NOTE = ("Unscored: there is no agreed official answer for this question (none imported, or the "
                 "official sources disagree). The app does not invent one.")


def _split_topic(topic: str | None, chapter: str | None, section: str | None) -> tuple[str | None, str | None]:
    """`topic=4` means chapter 4, `topic=4.2` means section 4.2 (deep links from other pages)."""
    if topic:
        if "." in topic:
            section = section or topic
        else:
            chapter = chapter or topic
    return chapter or None, section or None


def build_router(db: Callable[[], Iterator[sqlite3.Connection]]) -> APIRouter:
    """`db` is the FastAPI dependency that yields a connection (use Depends(db))."""
    router = APIRouter(tags=["practice"])

    def _check_difficulty(d: str | None) -> None:
        if d and d not in DIFFICULTIES:
            raise HTTPException(422, f"difficulty must be one of {', '.join(DIFFICULTIES)}")

    def _load(conn: sqlite3.Connection, question_id: int) -> LoadedQuestion:
        q = load_question(conn, question_id)
        if q is None:
            raise HTTPException(404, "question not found")
        return q

    @router.get("/practice/questions")
    def practice_questions(
        topic: str | None = None, chapter: str | None = None, section: str | None = None,
        difficulty: str | None = None, exam_id: int | None = None, language: str | None = None,
        only_unanswered: bool = False, only_wrong: bool = False, include_unparsed: bool = False,
        limit: int = Query(default=50, ge=1, le=1000), offset: int = Query(default=0, ge=0),
        conn: sqlite3.Connection = Depends(db),
    ) -> dict:
        _check_difficulty(difficulty)
        chapter, section = _split_topic(topic, chapter, section)
        return list_practice_questions(conn, chapter, section, difficulty, exam_id, language or None,
                                       only_unanswered, only_wrong, limit, offset, include_unparsed)

    @router.get("/practice/next")
    def practice_next(
        topic: str | None = None, chapter: str | None = None, section: str | None = None,
        difficulty: str | None = None, exam_id: int | None = None, language: str | None = None,
        only_unanswered: bool = False, only_wrong: bool = False, include_unparsed: bool = False,
        exclude: list[int] = Query(default=[]),
        conn: sqlite3.Connection = Depends(db),
    ) -> dict:
        _check_difficulty(difficulty)
        chapter, section = _split_topic(topic, chapter, section)
        q, total = next_question(conn, chapter, section, difficulty, exam_id, language or None,
                                 only_unanswered, only_wrong, include_unparsed, exclude)
        if q is None:
            return {"question": None, "matching": 0, "max_hint_level": 0}
        levels = [h["level"] for h in build_hints(conn, q)]
        return {"question": q.to_dict(reveal=False), "matching": total, "max_hint_level": max(levels)}

    @router.get("/practice/questions/{question_id}/hints")
    def practice_hints(question_id: int, level: int = Query(default=1, ge=1, le=MAX_LEVEL),
                       conn: sqlite3.Connection = Depends(db)) -> dict:
        q = _load(conn, question_id)
        hints = build_hints(conn, q)
        return {"question_id": question_id, "level": level,
                "max_level": max(h["level"] for h in hints),
                "hints": [h for h in hints if h["level"] <= level]}

    @router.post("/practice/answer")
    def practice_answer(req: AnswerRequest, conn: sqlite3.Connection = Depends(db)) -> dict:
        q = _load(conn, req.question_id)
        with conn:
            attempt = record_attempt(conn, question_id=q.id, mode="practice", chosen_option=req.chosen_option,
                                     correct_option=q.correct_option, hints_used=req.hints_used,
                                     time_ms=req.time_ms)
        if q.correct_option is None:
            status, note = "unscored", UNSCORED_NOTE
        elif req.chosen_option == DONT_KNOW:
            status, note = "dont_know", "Ved ikke: 0 points."
        elif attempt["is_correct"]:
            status, note = "correct", "Correct: +5 points."
        else:
            status, note = "wrong", f"Wrong: -1 point. The official answer is option {q.correct_option}."
        return {"attempt": attempt, "status": status, "note": note,
                "question": q.to_dict(reveal=True), "hints": build_hints(conn, q),
                "solution_pages": solution_pages(conn, q)}

    return router
