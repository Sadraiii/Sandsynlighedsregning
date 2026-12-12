"""``python -m dtu02405 index`` and ``python -m dtu02405 model status|fetch|import``."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from ..config import Settings
from ..db import connect
from . import vectors
from .embedding import HashingEmbedder, find_model_dir, import_model, load_embedder, verify_model


def index_command(settings: Settings) -> int:
    emb = load_embedder(settings.data_dir)
    if isinstance(emb, HashingEmbedder):
        print("search index: no embedding model installed, using the built-in fallback "
              "(run `python -m dtu02405 model fetch` once, with internet, for semantic search)")

    def progress(done: int, total: int) -> None:
        print(f"\r  embedding {done}/{total}", end="", file=sys.stderr, flush=True)

    report = vectors.build_index(connect(settings.db_path), emb, progress)
    if report.embedded:
        print(file=sys.stderr)
    print(f"search index ({report.model_id}): chunks={report.chunks} added={report.added} "
          f"updated={report.updated} removed={report.removed} embedded={report.embedded}")
    return 0


def model_command(settings: Settings, action: str, source: Path | None) -> int:
    root = settings.data_dir / "models"
    if action == "status":
        d = find_model_dir(settings.data_dir)
        ok, msg = verify_model(d) if d else (False, "not installed")
        print(json.dumps({"model_dir": str(d) if d else None, "ok": ok, "message": msg}, indent=2))
        return 0 if ok else 1
    if action == "fetch":
        from .embedding import fetch_model

        dest = fetch_model(root, progress=print)
    else:
        if source is None:
            print("model import needs a folder: python -m dtu02405 model import <folder>")
            return 2
        dest = import_model(source, root)
    ok, msg = verify_model(dest)
    print(f"model installed in {dest}: {msg}")
    if ok:
        print("now run `python -m dtu02405 index` to embed the archive")
    return 0 if ok else 1
