"""Search endpoints: hybrid search, similar questions, index and model status."""
from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable, Iterator
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from ..config import Settings
from ..search import vectors
from ..search.embedding import Embedder, HashingEmbedder, find_model_dir, load_embedder
from ..search.fts import Filters, query_terms, search_pages, search_questions
from ..search.hybrid import SearchFilters, hybrid_search, similar_questions, similar_to_text


class SimilarTextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=10000)
    limit: int = Field(default=10, ge=1, le=50)
    language: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    topics: list[str] = []


class SearchService:
    """Owns the embedder (loaded on first use, about a second for the real model)."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._embedder: Embedder | None = None
        self._lock = threading.Lock()

    @property
    def embedder(self) -> Embedder:
        with self._lock:
            if self._embedder is None:
                self._embedder = load_embedder(self.settings.data_dir)
            return self._embedder

    def model_info(self) -> dict:
        emb = self.embedder
        return {"model_id": emb.model_id, "dim": emb.dim, "semantic_model": not isinstance(emb, HashingEmbedder),
                "model_dir": str(find_model_dir(self.settings.data_dir) or "") or None}

    def build(self, conn: sqlite3.Connection) -> dict:
        return vectors.build_index(conn, self.embedder).as_dict()

    def status(self, conn: sqlite3.Connection) -> dict:
        return {**self.model_info(), "index": vectors.status(conn, self.embedder.model_id)}


def register(app: FastAPI, settings: Settings, db: Callable[[], Iterator[sqlite3.Connection]]) -> SearchService:
    service = SearchService(settings)

    @app.get("/search")
    def search(
        q: str = Query(min_length=1, max_length=10000),
        kinds: list[str] = Query(default=[]),
        language: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
        exam_id: int | None = None,
        topics: list[str] = Query(default=[], description="topic codes, e.g. 4 or 4.2; prefix match"),
        concepts: list[str] = Query(default=[], description="math concept tokens that must all match"),
        mode: Literal["hybrid", "keyword"] = "hybrid",
        group_languages: bool = True,
        limit: int = Query(default=10, ge=1, le=50),
        conn: sqlite3.Connection = Depends(db),
    ) -> dict:
        if mode == "keyword":
            f = Filters(kinds=kinds, language=language, year_from=year_from, year_to=year_to)
            questions = search_questions(conn, q, limit, f) if not kinds or "exam" in kinds else []
            return {"terms": query_terms(q), "questions": questions, "pages": search_pages(conn, q, limit * 2, f),
                    "mode": "keyword"}
        f2 = SearchFilters(language=language, year_from=year_from, year_to=year_to, exam_id=exam_id,
                           topics=topics, concepts=concepts, kinds=kinds)
        res = hybrid_search(conn, q, service.embedder, limit, f2, group_languages=group_languages)
        res["mode"] = "hybrid"
        res["index"] = vectors.status(conn, service.embedder.model_id)
        return res

    @app.get("/questions/{question_id}/similar")
    def similar(question_id: int, limit: int = Query(default=10, ge=1, le=50),
                language: str | None = None, year_from: int | None = None, year_to: int | None = None,
                conn: sqlite3.Connection = Depends(db)) -> dict:
        try:
            return similar_questions(conn, question_id, service.embedder, limit,
                                     SearchFilters(language=language, year_from=year_from, year_to=year_to))
        except KeyError:
            raise HTTPException(404, "question not found") from None

    @app.post("/search/similar")
    def similar_text(req: SimilarTextRequest, conn: sqlite3.Connection = Depends(db)) -> dict:
        f = SearchFilters(language=req.language, year_from=req.year_from, year_to=req.year_to, topics=req.topics)
        return similar_to_text(conn, req.text, service.embedder, req.limit, f)

    @app.get("/search/status")
    def search_status(conn: sqlite3.Connection = Depends(db)) -> dict:
        return service.status(conn)

    @app.post("/search/index")
    def search_index(conn: sqlite3.Connection = Depends(db)) -> dict:
        return {**service.build(conn), **service.model_info()}

    return service
