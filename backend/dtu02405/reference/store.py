"""Load the bundled reference JSON into SQLite and query it.

The JSON files in ``data/`` are the source of truth. On startup the loader
compares their hash with the one stored in ``reference_meta`` and reseeds the
tables when they differ, so editing a JSON file is all it takes to update the app.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from importlib import resources
from typing import Any

from ..textnorm import for_search

DATA_FILES = ("distributions.json", "formulas.json")
KINDS = ("distribution", "formula")

REQUIRED = {
    "distribution": ("slug", "name_en", "family", "notation", "parameters", "support", "formulas",
                     "mean", "variance", "conditions", "uses", "example", "mistakes", "related", "pitman"),
    "formula": ("slug", "name_en", "family", "latex", "variables", "conditions", "uses", "example",
                "mistakes", "related", "pitman"),
}


class ReferenceDataError(ValueError):
    """The bundled reference data is malformed (missing field, broken link, ...)."""


def _schema() -> str:
    return resources.files(__package__).joinpath("schema.sql").read_text(encoding="utf-8")


def load_bundled() -> list[dict[str, Any]]:
    """Read and validate all bundled entries, in display order."""
    entries: list[dict[str, Any]] = []
    data_dir = resources.files(__package__).joinpath("data")
    for name in DATA_FILES:
        doc = json.loads(data_dir.joinpath(name).read_text(encoding="utf-8"))
        kind = doc["kind"]
        if kind not in KINDS:
            raise ReferenceDataError(f"{name}: unknown kind {kind!r}")
        for e in doc["entries"]:
            e = {"kind": kind, **e}
            missing = [f for f in REQUIRED[kind] if f not in e]
            if missing:
                raise ReferenceDataError(f"{name}: {e.get('slug', '?')} is missing {', '.join(missing)}")
            if not e["pitman"]:
                raise ReferenceDataError(f"{e['slug']}: needs at least one Pitman citation")
            entries.append(e)
    slugs = [e["slug"] for e in entries]
    dupes = {s for s in slugs if slugs.count(s) > 1}
    if dupes:
        raise ReferenceDataError(f"duplicate slugs: {', '.join(sorted(dupes))}")
    known = set(slugs)
    for e in entries:
        broken = [r for r in e["related"] if r not in known]
        if broken:
            raise ReferenceDataError(f"{e['slug']}: related entries do not exist: {', '.join(broken)}")
    return entries


def _bundle_hash() -> str:
    data_dir = resources.files(__package__).joinpath("data")
    h = hashlib.sha256(_schema().encode())
    for name in DATA_FILES:
        h.update(data_dir.joinpath(name).read_bytes())
    return h.hexdigest()


_LATEX_CMD = re.compile(r"\\[a-zA-Z]+")


def _plain(text: str) -> str:
    """LaTeX to rough searchable words: drop commands and braces, keep symbols' names out."""
    return re.sub(r"[{}_^&\\$]", " ", _LATEX_CMD.sub(" ", text))


def _texts(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [t for k, v in value.items() if k != "sympy" for t in _texts(v)]
    if isinstance(value, list):
        return [t for v in value for t in _texts(v)]
    return []


def _search_text(e: dict[str, Any]) -> tuple[str, str]:
    names = " ".join([e["slug"].replace("-", " "), e["name_en"], e.get("name_da") or "", *e.get("aliases", [])])
    body = " ".join(_plain(t) for k, v in e.items() if k not in ("slug", "name_en", "name_da", "aliases")
                    for t in _texts(v))
    return for_search(names), for_search(body)


def ensure_loaded(conn: sqlite3.Connection, force: bool = False) -> int:
    """Create the reference tables and (re)seed them if the bundled data changed.

    Returns the number of entries loaded, or 0 when the database was already current.
    """
    conn.executescript(_schema())
    digest = _bundle_hash()
    row = conn.execute("SELECT value FROM reference_meta WHERE key = 'bundle_sha256'").fetchone()
    if row and row[0] == digest and not force:
        return 0
    entries = load_bundled()
    with conn:
        conn.execute("DELETE FROM reference_link")
        conn.execute("DELETE FROM reference_entry")
        conn.execute("DELETE FROM reference_fts")
        ids: dict[str, int] = {}
        for order, e in enumerate(entries):
            cur = conn.execute(
                """INSERT INTO reference_entry(slug, kind, family, name_en, name_da, pitman_section, sort_order, body)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (e["slug"], e["kind"], e["family"], e["name_en"], e.get("name_da"), e["pitman"][0]["section"],
                 order, json.dumps(e, ensure_ascii=False)),
            )
            rid = int(cur.lastrowid)
            ids[e["slug"]] = rid
            names, body = _search_text(e)
            conn.execute("INSERT INTO reference_fts(rowid, names, body_text) VALUES (?,?,?)", (rid, names, body))
        for e in entries:
            for r in e["related"]:
                conn.execute("INSERT OR IGNORE INTO reference_link(from_id, to_id) VALUES (?,?)",
                             (ids[e["slug"]], ids[r]))
        conn.execute("INSERT OR REPLACE INTO reference_meta(key, value) VALUES ('bundle_sha256', ?)", (digest,))
    return len(entries)


def _summary(row: sqlite3.Row) -> dict[str, Any]:
    body = json.loads(row["body"])
    out = {k: body.get(k) for k in ("slug", "kind", "family", "name_en", "name_da", "aliases", "notation",
                                     "latex", "mean", "variance")}
    out["pitman"] = body["pitman"]
    out["has_convention_warning"] = bool(body.get("other_conventions"))
    return out


def list_entries(conn: sqlite3.Connection, kind: str | None = None, full: bool = False) -> list[dict[str, Any]]:
    sql = "SELECT body FROM reference_entry"
    args: tuple = ()
    if kind:
        sql += " WHERE kind = ?"
        args = (kind,)
    rows = conn.execute(sql + " ORDER BY sort_order", args).fetchall()
    return [_public(json.loads(r["body"])) if full else _summary(r) for r in rows]


def _public(body: dict[str, Any]) -> dict[str, Any]:
    """Entry as served to the UI: the SymPy test spec is internal."""
    return {k: v for k, v in body.items() if k != "sympy"}


def get_entry(conn: sqlite3.Connection, slug: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT id, body FROM reference_entry WHERE slug = ?", (slug,)).fetchone()
    if row is None:
        return None
    entry = _public(json.loads(row["body"]))
    entry["related_entries"] = [
        {"slug": r["slug"], "name_en": r["name_en"], "kind": r["kind"]}
        for r in conn.execute(
            """SELECT e.slug, e.name_en, e.kind FROM reference_link l JOIN reference_entry e ON e.id = l.to_id
               WHERE l.from_id = ? ORDER BY e.sort_order""", (row["id"],))
    ]
    return entry


def search_entries(conn: sqlite3.Connection, q: str, kind: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    """Prefix search ("expo" finds exponential); names weigh 10x more than body text."""
    words = [w for w in re.findall(r"\w+", for_search(q)) if w]
    if not words:
        return list_entries(conn, kind)[:limit]
    match = " ".join(f'"{w}"*' for w in words)
    sql = """SELECT e.body FROM reference_fts f JOIN reference_entry e ON e.id = f.rowid
             WHERE reference_fts MATCH ?"""
    args: list[Any] = [match]
    if kind:
        sql += " AND e.kind = ?"
        args.append(kind)
    sql += " ORDER BY bm25(reference_fts, 10.0, 1.0) LIMIT ?"
    args.append(limit)
    return [_summary(r) for r in conn.execute(sql, args)]
