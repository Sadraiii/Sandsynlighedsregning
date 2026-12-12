"""Readiness and offline-status endpoints (pre-exam check, header indicator)."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter
from fastapi.responses import Response

from .. import offline
from ..config import Settings
from ..readiness import render_markdown, run_readiness


def make_readiness_router(settings: Settings) -> APIRouter:
    router = APIRouter()

    @router.get("/readiness")
    def readiness(full: bool = False) -> dict:
        return run_readiness(settings, full=full)

    @router.get("/readiness/report.md")
    def readiness_markdown(full: bool = False) -> Response:
        report = run_readiness(settings, full=full)
        stamp = datetime.now().strftime("%Y%m%d-%H%M")
        return Response(
            render_markdown(report),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="readiness-{stamp}.md"'},
        )

    @router.get("/offline")
    def offline_status() -> dict:
        return offline.status()

    return router
