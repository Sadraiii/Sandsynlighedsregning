"""Local vector index and math keyword index, stored in the library database.

Units ("chunks") are exam questions (problem text + question stem) and slices of
document pages. Each chunk keeps a hash of its text, its math concept tokens
(see :mod:`mathterms`) and one vector per embedding model, so switching from the
fallback embedder to the real model, or re-importing a changed page, only
re-embeds what changed.

Vectors are float32 blobs in SQLite and are searched with an exact dot product
in NumPy. The whole archive is a few thousand chunks (about 7 MB at 384 dims),
so a brute-force scan takes a few milliseconds and needs no native extension in
the bundled app.

These tables belong to the search module and are created here rather than in
``db/schema.sql``, so the index can always be dropped and rebuilt from the
archive without touching imported data.
"""
from __future__ import annotations

import hashlib
import sqlite3
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import numpy as np

from ..textnorm import for_search
from . import mathterms
from .embedding import Embedder

INDEX_VERSION = 1
PAGE_CHUNK_CHARS = 1000
PAGE_CHUNK_OVERLAP = 200
EMBED_BATCH = 32

_SCHEMA = """
CREATE TABLE IF NOT EXISTS search_chunk (
    id           INTEGER PRIMARY KEY,
    target_type  TEXT NOT NULL,            -- question / page
    target_id    INTEGER NOT NULL,         -- question.id or page.id
    chunk_no     INTEGER NOT NULL DEFAULT 0,
    char_start   INTEGER NOT NULL DEFAULT 0,
    text_hash    TEXT NOT NULL,
    math_terms   TEXT NOT NULL,            -- space separated mathterms tokens
    UNIQUE (target_type, target_id, chunk_no)
);
CREATE TABLE IF NOT EXISTS search_embedding (
    chunk_id   INTEGER NOT NULL REFERENCES search_chunk(id) ON DELETE CASCADE,
    model_id   TEXT NOT NULL,
    text_hash  TEXT NOT NULL,              -- hash of the text that was embedded
    vector     BLOB NOT NULL,              -- float32, L2-normalised
    PRIMARY KEY (chunk_id, model_id)
);
CREATE VIRTUAL TABLE IF NOT EXISTS math_fts USING fts5(
    terms, content='', contentless_delete=1, tokenize = 'unicode61'
);
CREATE TABLE IF NOT EXISTS search_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    with conn:
        conn.executescript(_SCHEMA)
        row = conn.execute("SELECT value FROM search_meta WHERE key='index_version'").fetchone()
        if row is None or int(row[0]) != INDEX_VERSION:
            conn.execute("DELETE FROM search_embedding")
            conn.execute("DELETE FROM search_chunk")
            conn.execute("DELETE FROM math_fts")
            conn.execute("INSERT OR REPLACE INTO search_meta VALUES ('index_version', ?)", (str(INDEX_VERSION),))


# --------------------------------------------------------------------------- chunking


@dataclass
class Chunk:
    target_type: str
    target_id: int
    chunk_no: int
    char_start: int
    text: str

    @property
    def text_hash(self) -> str:
        return hashlib.blake2b(self.text.encode("utf-8"), digest_size=12).hexdigest()


def question_text(problem_text: str, stem_text: str) -> str:
    return for_search(f"{problem_text}\n{stem_text}")


def split_page(text: str, size: int = PAGE_CHUNK_CHARS, overlap: int = PAGE_CHUNK_OVERLAP) -> list[tuple[int, str]]:
    """Slice a page into overlapping windows that break at whitespace."""
    flat = for_search(text)
    if len(flat) <= size:
        return [(0, flat)] if flat else []
    out, start = [], 0
    while start < len(flat):
        end = min(len(flat), start + size)
        if end < len(flat):
            cut = flat.rfind(" ", start + size // 2, end)
            end = cut if cut > 0 else end
        out.append((start, flat[start:end].strip()))
        if end >= len(flat):
            break
        nxt = flat.find(" ", max(start + 1, end - overlap), end)
        start = nxt + 1 if nxt > 0 else end
    return [(s, t) for s, t in out if t]


def iter_chunks(conn: sqlite3.Connection) -> Iterable[Chunk]:
    for r in conn.execute("SELECT id, problem_text, stem_text FROM question ORDER BY id"):
        yield Chunk("question", r["id"], 0, 0, question_text(r["problem_text"], r["stem_text"]))
    for r in conn.execute(
        """SELECT p.id, p.text FROM page p JOIN source_document d ON d.id = p.document_id
           WHERE d.superseded_by IS NULL AND p.char_count > 0 ORDER BY p.id"""
    ):
        for n, (start, text) in enumerate(split_page(r["text"])):
            yield Chunk("page", r["id"], n, start, text)


# --------------------------------------------------------------------------- building


@dataclass
class IndexReport:
    model_id: str
    chunks: int = 0
    added: int = 0
    updated: int = 0
    removed: int = 0
    embedded: int = 0

    def as_dict(self) -> dict:
        return vars(self).copy()


def build_index(conn: sqlite3.Connection, embedder: Embedder,
                progress: Callable[[int, int], None] | None = None) -> IndexReport:
    """Bring chunks, math terms and vectors for ``embedder`` up to date. Incremental."""
    ensure_schema(conn)
    report = IndexReport(model_id=embedder.model_id)
    existing = {(r[1], r[2], r[3]): (r[0], r[4]) for r in conn.execute(
        "SELECT id, target_type, target_id, chunk_no, text_hash FROM search_chunk")}
    seen: set[int] = set()
    texts: dict[int, str] = {}
    with conn:
        for c in iter_chunks(conn):
            report.chunks += 1
            key = (c.target_type, c.target_id, c.chunk_no)
            terms = " ".join(mathterms.extract(c.text))
            h = c.text_hash
            if key in existing:
                cid, old_hash = existing[key]
                if old_hash != h:
                    conn.execute("UPDATE search_chunk SET text_hash=?, math_terms=?, char_start=? WHERE id=?",
                                 (h, terms, c.char_start, cid))
                    conn.execute("DELETE FROM math_fts WHERE rowid=?", (cid,))
                    conn.execute("INSERT INTO math_fts(rowid, terms) VALUES (?,?)", (cid, _fts_terms(terms)))
                    report.updated += 1
            else:
                cid = conn.execute(
                    """INSERT INTO search_chunk(target_type, target_id, chunk_no, char_start, text_hash, math_terms)
                       VALUES (?,?,?,?,?,?)""", (*key, c.char_start, h, terms)).lastrowid
                conn.execute("INSERT INTO math_fts(rowid, terms) VALUES (?,?)", (cid, _fts_terms(terms)))
                report.added += 1
            seen.add(cid)
            texts[cid] = c.text
        stale = [cid for cid, _ in existing.values() if cid not in seen]
        for cid in stale:
            conn.execute("DELETE FROM math_fts WHERE rowid=?", (cid,))
            conn.execute("DELETE FROM search_embedding WHERE chunk_id=?", (cid,))
            conn.execute("DELETE FROM search_chunk WHERE id=?", (cid,))
        report.removed = len(stale)

    have = {r[0]: r[1] for r in conn.execute(
        "SELECT chunk_id, text_hash FROM search_embedding WHERE model_id=?", (embedder.model_id,))}
    hashes = {r[0]: r[1] for r in conn.execute("SELECT id, text_hash FROM search_chunk")}
    todo = [cid for cid in texts if have.get(cid) != hashes[cid]]
    for i in range(0, len(todo), EMBED_BATCH):
        batch = todo[i : i + EMBED_BATCH]
        vecs = np.asarray(embedder.embed_passages([texts[c] for c in batch]), dtype=np.float32)
        with conn:
            conn.executemany(
                "INSERT OR REPLACE INTO search_embedding(chunk_id, model_id, text_hash, vector) VALUES (?,?,?,?)",
                [(c, embedder.model_id, hashes[c], v.tobytes()) for c, v in zip(batch, vecs)])
        report.embedded += len(batch)
        if progress:
            progress(min(i + EMBED_BATCH, len(todo)), len(todo))
    _invalidate()
    return report


def _fts_terms(terms: str) -> str:
    return terms.replace(":", "_")


def status(conn: sqlite3.Connection, model_id: str) -> dict:
    """How complete the index is for this model, without rebuilding anything."""
    ensure_schema(conn)
    questions = conn.execute("SELECT COUNT(*) FROM question").fetchone()[0]
    q_chunks = conn.execute("SELECT COUNT(*) FROM search_chunk WHERE target_type='question'").fetchone()[0]
    total = conn.execute("SELECT COUNT(*) FROM search_chunk").fetchone()[0]
    embedded = conn.execute(
        """SELECT COUNT(*) FROM search_embedding e JOIN search_chunk c ON c.id = e.chunk_id
           WHERE e.model_id = ? AND e.text_hash = c.text_hash""", (model_id,)).fetchone()[0]
    return {"model_id": model_id, "questions": questions, "indexed_questions": q_chunks,
            "chunks": total, "embedded_chunks": embedded,
            "up_to_date": q_chunks == questions and embedded == total}


# --------------------------------------------------------------------------- querying


@dataclass
class _Matrix:
    chunk_ids: np.ndarray
    target_types: np.ndarray
    target_ids: np.ndarray
    vectors: np.ndarray
    stamp: tuple = field(default_factory=tuple)


_matrices: dict[tuple[str, str], _Matrix] = {}
_lock = threading.Lock()


def _invalidate() -> None:
    with _lock:
        _matrices.clear()


def _db_key(conn: sqlite3.Connection) -> str:
    row = conn.execute("PRAGMA database_list").fetchone()
    return row[2] or f"memory:{id(conn)}"


def _load(conn: sqlite3.Connection, model_id: str) -> _Matrix:
    stamp = tuple(conn.execute(
        "SELECT COUNT(*), COALESCE(MAX(rowid),0) FROM search_embedding WHERE model_id=?", (model_id,)).fetchone())
    key = (_db_key(conn), model_id)
    with _lock:
        m = _matrices.get(key)
        if m is not None and m.stamp == stamp:
            return m
    rows = conn.execute(
        """SELECT c.id, c.target_type, c.target_id, e.vector FROM search_embedding e
           JOIN search_chunk c ON c.id = e.chunk_id WHERE e.model_id = ? ORDER BY c.id""", (model_id,)).fetchall()
    if rows:
        vecs = np.vstack([np.frombuffer(r[3], dtype=np.float32) for r in rows])
    else:
        vecs = np.zeros((0, 1), dtype=np.float32)
    m = _Matrix(np.array([r[0] for r in rows], dtype=np.int64), np.array([r[1] for r in rows]),
                np.array([r[2] for r in rows], dtype=np.int64), vecs, stamp)
    with _lock:
        _matrices[key] = m
    return m


def vector_search(conn: sqlite3.Connection, embedder: Embedder, query: str | np.ndarray, target_type: str,
                  k: int = 100, allowed: set[int] | None = None) -> list[tuple[int, float]]:
    """Nearest targets (question or page ids) by cosine similarity; best chunk per target."""
    m = _load(conn, embedder.model_id)
    if not len(m.chunk_ids):
        return []
    q = query if isinstance(query, np.ndarray) else embedder.embed_queries([query])[0]
    if q.shape[-1] != m.vectors.shape[1]:
        return []
    mask = m.target_types == target_type
    if allowed is not None:
        mask &= np.isin(m.target_ids, np.fromiter(allowed, dtype=np.int64, count=len(allowed)))
    idx = np.nonzero(mask)[0]
    if not len(idx):
        return []
    sims = m.vectors[idx] @ q.astype(np.float32)
    order = np.argsort(-sims)
    best: dict[int, float] = {}
    for j in order:
        tid = int(m.target_ids[idx[j]])
        if tid not in best:
            best[tid] = float(sims[j])
            if len(best) >= k:
                break
    return list(best.items())


def vector_of(conn: sqlite3.Connection, model_id: str, target_type: str, target_id: int) -> np.ndarray | None:
    row = conn.execute(
        """SELECT e.vector FROM search_embedding e JOIN search_chunk c ON c.id = e.chunk_id
           WHERE e.model_id=? AND c.target_type=? AND c.target_id=? ORDER BY c.chunk_no LIMIT 1""",
        (model_id, target_type, target_id)).fetchone()
    return np.frombuffer(row[0], dtype=np.float32) if row else None


def math_search(conn: sqlite3.Connection, tokens: list[str], target_type: str, k: int = 100,
                allowed: set[int] | None = None) -> list[tuple[int, float]]:
    """Rank targets by shared math concepts (BM25 over concept tokens, so rare concepts weigh more)."""
    if not tokens:
        return []
    q = " OR ".join('"' + mathterms_fts(t) + '"' for t in tokens)
    rows = conn.execute(
        """SELECT c.target_id, bm25(math_fts) AS s FROM math_fts JOIN search_chunk c ON c.id = math_fts.rowid
           WHERE math_fts MATCH ? AND c.target_type = ? ORDER BY s LIMIT ?""",
        (q, target_type, k * 4)).fetchall()
    best: dict[int, float] = {}
    for tid, s in rows:
        if (allowed is None or tid in allowed) and tid not in best:
            best[tid] = -float(s)
            if len(best) >= k:
                break
    return list(best.items())


def mathterms_fts(token: str) -> str:
    return token.replace(":", "_")


def terms_of(conn: sqlite3.Connection, target_type: str, ids: Iterable[int]) -> dict[int, list[str]]:
    ids = list(ids)
    if not ids:
        return {}
    out: dict[int, list[str]] = {}
    for tid, terms in conn.execute(
        f"""SELECT target_id, math_terms FROM search_chunk WHERE target_type=?
            AND target_id IN ({','.join('?' * len(ids))}) ORDER BY chunk_no""", (target_type, *ids)):
        acc = out.setdefault(tid, [])
        acc.extend(t for t in terms.split() if t not in acc)
    return out
