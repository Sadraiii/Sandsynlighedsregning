"""Content-addressed, read-only store for original files.

Files are copied to ``store/<sha256><ext>`` and never modified, so citations
can always open the exact bytes that were indexed.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import stat
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def store_path(store_dir: Path, sha: str, suffix: str) -> Path:
    return store_dir / f"{sha}{suffix.lower()}"


def put(store_dir: Path, src: Path, sha: str | None = None) -> tuple[str, Path]:
    """Copy ``src`` into the store (idempotent) and return (sha256, stored path)."""
    sha = sha or sha256_file(src)
    dest = store_path(store_dir, sha, src.suffix)
    if not dest.exists():
        tmp = dest.with_suffix(dest.suffix + ".part")
        shutil.copyfile(src, tmp)
        os.replace(tmp, dest)
        dest.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    return sha, dest


def find(store_dir: Path, sha: str) -> Path | None:
    matches = sorted(store_dir.glob(f"{sha}*"))
    return next((m for m in matches if not m.name.endswith(".part")), None)
