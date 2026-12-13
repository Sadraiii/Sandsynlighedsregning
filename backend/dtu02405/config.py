"""Where the app keeps its data. Everything is local; nothing is fetched at runtime."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

APP_DIR_NAME = "dtu02405"


def default_data_dir() -> Path:
    """Per-user data directory: %APPDATA% on Windows, XDG data home elsewhere."""
    override = os.environ.get("DTU02405_DATA")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / APP_DIR_NAME


@dataclass(frozen=True)
class Settings:
    data_dir: Path

    @property
    def db_path(self) -> Path:
        return self.data_dir / "library.sqlite3"

    @property
    def store_dir(self) -> Path:
        return self.data_dir / "store"

    @classmethod
    def load(cls, data_dir: Path | None = None) -> "Settings":
        d = Path(data_dir) if data_dir else default_data_dir()
        d.mkdir(parents=True, exist_ok=True)
        (d / "store").mkdir(exist_ok=True)
        return cls(data_dir=d)
