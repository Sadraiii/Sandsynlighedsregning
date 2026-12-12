"""SQLite access: one connection per call site, schema applied on open."""
from __future__ import annotations

import json
import sqlite3
from importlib import resources
from pathlib import Path

SCHEMA_VERSION = 2


def connect(path: Path | str) -> sqlite3.Connection:
    """Open the library database, creating or migrating the schema as needed."""
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    current = 0
    has_table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_version'"
    ).fetchone()
    if has_table:
        row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
        current = row[0] or 0
    if current >= SCHEMA_VERSION:
        return
    sql = resources.files(__package__).joinpath("schema.sql").read_text(encoding="utf-8")
    with conn:
        conn.executescript(sql)
        conn.execute("DELETE FROM schema_version")
        conn.execute("INSERT INTO schema_version(version) VALUES (?)", (SCHEMA_VERSION,))
    seed_taxonomy(conn)


def seed_taxonomy(conn: sqlite3.Connection) -> int:
    """Load the Pitman chapter/section tree once. Returns the number of rows added."""
    if conn.execute("SELECT 1 FROM topic LIMIT 1").fetchone():
        return 0
    data = json.loads(resources.files("dtu02405.seed").joinpath("taxonomy.json").read_text(encoding="utf-8"))
    ids: dict[str, int] = {}
    with conn:
        for t in data["topics"]:
            cur = conn.execute(
                "INSERT INTO topic(parent_id, level, code, name_en, name_da) VALUES (?,?,?,?,?)",
                (ids.get(t["parent"]) if t["parent"] else None, t["level"], t["code"], t["name_en"], t["name_da"]),
            )
            ids[t["code"]] = int(cur.lastrowid)
    return len(ids)
