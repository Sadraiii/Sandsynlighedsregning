"""A Phase 1 library (schema version 1) upgrades in place and keeps its rows."""
from __future__ import annotations

import sqlite3
from importlib import resources

from dtu02405.db import SCHEMA_VERSION, connect


def test_upgrade_from_version_1(tmp_path) -> None:
    path = tmp_path / "old.sqlite3"
    old = sqlite3.connect(path)
    old.executescript(resources.files("dtu02405.db").joinpath("schema.sql").read_text(encoding="utf-8"))
    old.execute("INSERT INTO schema_version(version) VALUES (1)")
    old.execute("INSERT INTO topic(level, code, name_en) VALUES ('chapter', '4', 'Old name')")
    old.commit()
    old.close()

    conn = connect(path)
    assert conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == SCHEMA_VERSION
    cols = {r[1] for r in conn.execute("PRAGMA table_info(classification)")}
    assert {"evidence", "needs_review"} <= cols
    row = conn.execute("SELECT id, name_en FROM topic WHERE code = '4'").fetchone()
    assert row["id"] == 1 and row["name_en"] == "Continuous distributions"  # upserted, id kept
    assert conn.execute("SELECT COUNT(*) FROM tag WHERE kind = 'distribution'").fetchone()[0] >= 15
    conn.close()
    assert connect(path).execute("SELECT COUNT(*) FROM topic").fetchone()[0] == 109  # reopen is a no-op
