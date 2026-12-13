"""SQLite access: one connection per call site, schema applied on open."""
from __future__ import annotations

import json
import sqlite3
from importlib import resources
from pathlib import Path

SCHEMA_VERSION = 4

# On every upgrade schema.sql is re-applied (it only uses CREATE ... IF NOT EXISTS),
# then the numbered migrations above the stored version run in order. Version 2 added
# the learning-mode tables to schema.sql; version 4 re-applies them for libraries
# that reached version 3 without them.
MIGRATIONS = {3: "migrations/003_taxonomy.sql", 4: "migrations/004_learning_mode.sql"}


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
    if current < SCHEMA_VERSION:
        pkg = resources.files(__package__)
        with conn:
            conn.executescript(pkg.joinpath("schema.sql").read_text(encoding="utf-8"))
            current = max(current, 1)
            for version in sorted(v for v in MIGRATIONS if v > current):
                conn.executescript(pkg.joinpath(MIGRATIONS[version]).read_text(encoding="utf-8"))
                current = version
            conn.execute("DELETE FROM schema_version")
            conn.execute("INSERT INTO schema_version(version) VALUES (?)", (current,))
    seed_taxonomy(conn)


def load_taxonomy() -> dict:
    return json.loads(resources.files("dtu02405.seed").joinpath("taxonomy.json").read_text(encoding="utf-8"))


def seed_taxonomy(conn: sqlite3.Connection) -> int:
    """Upsert the Pitman topic tree and the tag vocabulary by code.

    Runs on every open so a newer taxonomy.json reaches existing libraries. Rows are
    matched by code, so ids (and classifications pointing at them) stay stable.
    Returns the number of topic rows added.
    """
    data = load_taxonomy()
    stamp = f"taxonomy:{data.get('version', 1)}:{len(data['topics'])}:{len(data.get('tags', []))}"
    conn.execute("CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    row = conn.execute("SELECT value FROM app_meta WHERE key = 'taxonomy'").fetchone()
    if row and row[0] == stamp:
        return 0
    added = 0
    with conn:
        ids = {r["code"]: r["id"] for r in conn.execute("SELECT id, code FROM topic")}
        for t in data["topics"]:
            parent = ids.get(t["parent"]) if t["parent"] else None
            vals = (parent, t["level"], t["name_en"], t.get("name_da"), t.get("pitman_pages"))
            if t["code"] in ids:
                conn.execute("UPDATE topic SET parent_id=?, level=?, name_en=?, name_da=?, pitman_pages=? WHERE id=?",
                             (*vals, ids[t["code"]]))
            else:
                cur = conn.execute(
                    "INSERT INTO topic(parent_id, level, name_en, name_da, pitman_pages, code) VALUES (?,?,?,?,?,?)",
                    (*vals, t["code"]))
                ids[t["code"]] = int(cur.lastrowid)
                added += 1
        for g in data.get("tags", []):
            conn.execute(
                """INSERT INTO tag(kind, code, name_en, name_da, note) VALUES (?,?,?,?,?)
                   ON CONFLICT(kind, code) DO UPDATE SET name_en=excluded.name_en, name_da=excluded.name_da,
                   note=excluded.note""",
                (g["kind"], g["code"], g["name_en"], g.get("name_da"), g.get("note")))
        conn.execute("INSERT OR REPLACE INTO app_meta(key, value) VALUES ('taxonomy', ?)", (stamp,))
    return added
