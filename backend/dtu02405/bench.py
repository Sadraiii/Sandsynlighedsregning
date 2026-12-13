"""Performance benchmarks for a library: import, self-check, search latency, retrieval accuracy.

Works against any library, synthetic (``tests/perf``) or the real course download:

* :func:`bench_library` is read-only against an existing data directory. Query
  sets are generated from the library itself (question stems, problem texts,
  options), "paste-ified" with the artefacts PDF copy-paste produces, so it
  needs no extra files.
* :func:`bench_import` imports a folder into a fresh temporary data directory
  (cold import, then a full re-import that must be all duplicates) and then
  runs :func:`bench_library` on the result. The user's data dir is never touched.

CLI: ``python -m dtu02405 bench [--data-dir DIR | --import FOLDER] [--json out.json]``.
"""
from __future__ import annotations

import json
import math
import os
import random
import re
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import Settings
from .db import connect
from .search.fts import Filters, query_terms, search_pages, search_questions

DEFAULT_QUERIES = 60
WARMUP = 3
PASTE_MIN, PASTE_MAX = 300, 1500

GENERIC_KEYWORDS = [
    "sandsynlighed", "middelværdi", "varians", "eksponentialfordelt", "normalfordelt", "binomialfordelt",
    "poisson", "betinget sandsynlighed", "uafhængige", "kovarians", "korrelation", "tæthedsfunktion",
    "fordelingsfunktion", "probability", "variance", "expected value", "exponential distribution",
    "normal distribution", "conditional probability", "independent", "covariance", "density",
    "central limit theorem", "Bayes", "geometric", "gamma", "hypergeometric", "uniform", "median",
    "standard deviation", "Markov inequality", "Chebyshev", "joint distribution", "marginal",
]


# --- helpers ------------------------------------------------------------------------------------

def percentiles(samples_ms: list[float]) -> dict[str, float]:
    """n, p50, p95, max and mean of latencies in milliseconds (nearest-rank percentiles)."""
    if not samples_ms:
        return {"n": 0, "p50": 0.0, "p95": 0.0, "max": 0.0, "mean": 0.0}
    s = sorted(samples_ms)

    def rank(p: float) -> float:
        return s[min(len(s) - 1, max(0, math.ceil(p * len(s)) - 1))]

    return {"n": len(s), "p50": round(rank(0.50), 2), "p95": round(rank(0.95), 2),
            "max": round(s[-1], 2), "mean": round(statistics.fmean(s), 2)}


def _time_ms(fn: Callable[[], Any]) -> tuple[float, Any]:
    t = time.perf_counter()
    out = fn()
    return (time.perf_counter() - t) * 1000.0, out


def _measure(items: Iterable[Any], fn: Callable[[Any], Any]) -> dict[str, float]:
    items = list(items)
    for it in items[:WARMUP]:
        fn(it)
    return percentiles([_time_ms(lambda it=it: fn(it))[0] for it in items])


def peak_rss_mb() -> float | None:
    """Peak resident set size of this process in MiB, or None if the platform gives no figure."""
    try:
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(peak / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)
    except ImportError:
        pass
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]

            pmc = PMC()
            pmc.cb = ctypes.sizeof(PMC)
            k32 = ctypes.WinDLL("kernel32")
            psapi = ctypes.WinDLL("psapi")
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            if psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
                return round(pmc.PeakWorkingSetSize / (1024 * 1024), 1)
        except (OSError, AttributeError):
            return None
    return None


def _dir_mb(path: Path) -> float:
    return round(sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / (1024 * 1024), 2) \
        if path.exists() else 0.0


# --- query generation ---------------------------------------------------------------------------

_RING = {"å": "˚a", "Å": "˚A"}
_FRACTION = re.compile(r"\b(\d{1,3})/(\d{1,3})\b")


def paste_ify(text: str, rng: random.Random, width: int = 82) -> str:
    """Make clean text look like a copy-paste from an exam PDF.

    Adds the artefacts seen in real pastes: LaTeX ring accents (``p˚a``), ``ﬁ``/``ﬂ``
    ligatures, stacked fractions flattened to ``1 5``, hard line breaks and
    hyphenated line ends, and stray double spaces.
    """
    text = "".join(_RING.get(ch, ch) if rng.random() < 0.9 else ch for ch in text)
    text = text.replace("fi", "ﬁ").replace("fl", "ﬂ")
    text = _FRACTION.sub(lambda m: f"{m.group(1)} {m.group(2)}" if rng.random() < 0.7 else m.group(0), text)
    words = text.split()
    lines, line = [], ""
    for w in words:
        if line and len(line) + 1 + len(w) > width:
            if len(w) > 8 and w.isalpha() and rng.random() < 0.3:
                cut = len(w) // 2
                lines.append(f"{line} {w[:cut]}-")
                line = w[cut:]
                continue
            lines.append(line)
            line = w
        else:
            line = f"{line}{'  ' if rng.random() < 0.03 else ' '}{w}" if line else w
    if line:
        lines.append(line)
    return "\n".join(lines)


@dataclass
class PastedQuery:
    question_id: int
    exam_id: int
    question_no: int
    text: str


@dataclass
class QuerySets:
    keyword: list[str] = field(default_factory=list)
    pasted: list[PastedQuery] = field(default_factory=list)
    filtered: list[tuple[str, Filters]] = field(default_factory=list)


def _question_paste_source(conn: sqlite3.Connection, qid: int, header: str | None) -> str:
    q = conn.execute("SELECT problem_text, stem_text, question_no FROM question WHERE id = ?", (qid,)).fetchone()
    opts = conn.execute("SELECT option_no, text FROM answer_option WHERE question_id = ? ORDER BY option_no",
                        (qid,)).fetchall()
    parts = [q["problem_text"]]
    if header:
        parts.append(f"{header} {q['question_no']}")
    parts.append(q["stem_text"])
    parts += [f"{o['option_no']} 2 {o['text']}" for o in opts]
    return "\n".join(p for p in parts if p)


def _clip(text: str, rng: random.Random) -> str:
    """Cut a paste to a random target length in [PASTE_MIN, PASTE_MAX].

    People paste the end of the problem plus the question, so the tail
    (question stem and options) is kept and the head is dropped at a word boundary.
    """
    target = rng.randint(PASTE_MIN, PASTE_MAX)
    if len(text) <= target:
        return text
    cut = len(text) - target
    sp = text.find(" ", cut)
    return text[sp + 1 if 0 <= sp < cut + 40 else cut:]


def build_query_sets(conn: sqlite3.Connection, n: int = DEFAULT_QUERIES, seed: int = 2405) -> QuerySets:
    """Query sets drawn from the library itself (deterministic for a given library and seed)."""
    rng = random.Random(seed)
    qs = QuerySets()
    qids = [r[0] for r in conn.execute(
        "SELECT id FROM question WHERE parse_ok = 1 AND length(problem_text) + length(stem_text) > 40 ORDER BY id")]
    # Keyword queries: half generic course vocabulary, half 1-4 distinctive terms of a random question.
    for i in range(n):
        if i % 2 == 0 or not qids:
            qs.keyword.append(rng.choice(GENERIC_KEYWORDS))
            continue
        row = conn.execute("SELECT problem_text || ' ' || stem_text FROM question WHERE id = ?",
                           (rng.choice(qids),)).fetchone()
        terms = [t for t in query_terms(row[0]) if t.isalpha() and len(t) > 3]
        k = min(len(terms), rng.randint(1, 4))
        qs.keyword.append(" ".join(rng.sample(terms, k)) if k else rng.choice(GENERIC_KEYWORDS))
    # Pasted queries: whole questions with PDF artefacts, 300-1500 chars where the source allows.
    for qid in rng.sample(qids, min(n, len(qids))):
        meta = conn.execute("SELECT exam_id, question_no, language FROM question WHERE id = ?", (qid,)).fetchone()
        header = rng.choice([None, "Spørgsmål" if meta["language"] == "da" else "Question"])
        text = _clip(paste_ify(_question_paste_source(conn, qid, header), rng), rng)
        qs.pasted.append(PastedQuery(qid, meta["exam_id"], meta["question_no"], text))
    # Filtered queries: keyword and pasted queries combined with kind/language/year filters.
    kinds = [r[0] for r in conn.execute("SELECT DISTINCT kind FROM source_document ORDER BY kind")]
    years = [r[0] for r in conn.execute(
        "SELECT DISTINCT CAST(substr(exam_date,1,4) AS INTEGER) FROM exam WHERE exam_date GLOB '[0-9]*' ORDER BY 1")]
    for i in range(n):
        text = qs.keyword[i % len(qs.keyword)] if i % 2 == 0 or not qs.pasted else qs.pasted[i % len(qs.pasted)].text
        f = Filters()
        choice = i % 4
        if choice == 0 and kinds:
            f.kinds = rng.sample(kinds, min(len(kinds), rng.randint(1, 3)))
        elif choice == 1:
            f.language = rng.choice(["da", "en"])
        elif choice == 2 and years:
            lo = rng.choice(years)
            f.year_from, f.year_to = lo, rng.choice([y for y in years if y >= lo])
        else:
            f.kinds = ["exam"]
            f.language = rng.choice(["da", "en"])
            if years:
                f.year_from = rng.choice(years)
        qs.filtered.append((text, f))
    return qs


# --- benchmarks ---------------------------------------------------------------------------------

def _search_direct(conn: sqlite3.Connection, text: str, f: Filters | None = None, limit: int = 10) -> dict:
    """What GET /search does, without HTTP: questions (unless kinds excludes exams) + pages."""
    f = f or Filters()
    questions = search_questions(conn, text, limit, f) if not f.kinds or "exam" in f.kinds else []
    return {"questions": questions, "pages": search_pages(conn, text, limit * 2, f)}


def _search_params(text: str, f: Filters | None = None) -> list[tuple[str, str | int]]:
    params: list[tuple[str, str | int]] = [("q", text[:5000])]
    if f:
        params += [("kinds", k) for k in f.kinds]
        if f.language:
            params.append(("language", f.language))
        if f.year_from:
            params.append(("year_from", f.year_from))
        if f.year_to:
            params.append(("year_to", f.year_to))
    return params


def self_retrieval(conn: sqlite3.Connection, pasted: list[PastedQuery], limit: int = 10) -> dict[str, Any]:
    """Paste a question's own text: is that question at rank 1 / in the top 3 / top 10?

    ``*_same_number`` also accepts the same question number of the same exam in the
    other language (the Danish and English papers are the same exam).
    """
    r1 = r3 = r10 = s1 = s3 = 0
    misses: list[dict[str, Any]] = []
    for pq in pasted:
        hits = search_questions(conn, pq.text, limit)
        ids = [h["question_id"] for h in hits]
        same = [h["exam"]["id"] == pq.exam_id and h["question_no"] == pq.question_no for h in hits]
        rank = ids.index(pq.question_id) + 1 if pq.question_id in ids else None
        r1 += rank == 1
        r3 += rank is not None and rank <= 3
        r10 += rank is not None
        s1 += bool(same[:1] and same[0])
        s3 += any(same[:3])
        if rank != 1 and len(misses) < 10:
            misses.append({"question_id": pq.question_id, "rank": rank, "top": ids[:3], "chars": len(pq.text)})
    n = max(1, len(pasted))
    return {"n": len(pasted), "rank1": round(r1 / n, 4), "top3": round(r3 / n, 4), "top10": round(r10 / n, 4),
            "rank1_same_number": round(s1 / n, 4), "top3_same_number": round(s3 / n, 4), "misses": misses}


def _open_read_only(db_path: Path) -> sqlite3.Connection:
    try:
        conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("SELECT 1 FROM source_document LIMIT 1")
        return conn
    except sqlite3.Error:
        return connect(db_path)


def cold_start_subprocess(data_dir: Path) -> float | None:
    """Seconds for a fresh Python process to import the API and build the app (no server)."""
    code = ("import time,sys;t=time.perf_counter();from pathlib import Path;"
            "from dtu02405.api.app import create_app;from dtu02405.config import Settings;"
            "create_app(Settings(data_dir=Path(sys.argv[1])));print(time.perf_counter()-t)")
    env = dict(os.environ)
    pkg_root = str(Path(__file__).resolve().parent.parent)
    env["PYTHONPATH"] = pkg_root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    try:
        out = subprocess.run([sys.executable, "-c", code, str(data_dir)], capture_output=True, text=True,
                             env=env, timeout=120, check=True)
        return round(float(out.stdout.strip().splitlines()[-1]), 3)
    except (subprocess.SubprocessError, ValueError, IndexError, OSError):
        return None


def bench_library(data_dir: Path, n_queries: int = DEFAULT_QUERIES, seed: int = 2405,
                  subprocess_cold_start: bool = True) -> dict[str, Any]:
    """Benchmark an existing library without changing it."""
    from fastapi.testclient import TestClient

    from .api.app import create_app

    data_dir = Path(data_dir)
    settings = Settings(data_dir=data_dir)
    if not settings.db_path.exists():
        raise FileNotFoundError(f"no library at {settings.db_path}")
    result: dict[str, Any] = {"data_dir": str(data_dir)}
    conn = _open_read_only(settings.db_path)
    try:
        result["counts"] = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                            for t in ("source_document", "page", "exam", "question", "official_answer")}
        qs = build_query_sets(conn, n_queries, seed)
        lengths = [len(p.text) for p in qs.pasted]
        result["query_sets"] = {"keyword": len(qs.keyword), "pasted": len(qs.pasted), "filtered": len(qs.filtered),
                                "pasted_chars": percentiles([float(x) for x in lengths])}

        t = time.perf_counter()
        app = create_app(settings)
        result["create_app_s"] = round(time.perf_counter() - t, 3)
        client = TestClient(app)

        def get(path: str, params: Any = None) -> Any:
            r = client.get(path, params=params)
            r.raise_for_status()
            return r.json()

        ms, check = _time_ms(lambda: get("/self-check"))
        result["self_check_ms"] = round(_measure(range(5), lambda _: get("/self-check"))["p50"], 2)
        result["self_check_first_ms"] = round(ms, 2)
        result["self_check_ok"] = bool(check.get("ok"))
        result["self_check_failed"] = sorted(k for k, v in check.get("checks", {}).items() if not v)
        probe = client.get("/readiness")
        if probe.status_code == 404:
            result["readiness_ms"] = None
        else:
            result["readiness_ms"] = round(_measure(range(5), lambda _: client.get("/readiness"))["p50"], 2)

        lat: dict[str, dict[str, float]] = {}
        lat["keyword_direct"] = _measure(qs.keyword, lambda q: _search_direct(conn, q))
        lat["keyword_api"] = _measure(qs.keyword, lambda q: get("/search", _search_params(q)))
        lat["pasted_direct"] = _measure(qs.pasted, lambda p: _search_direct(conn, p.text))
        lat["pasted_api"] = _measure(qs.pasted, lambda p: get("/search", _search_params(p.text)))
        lat["pasted_questions_only"] = _measure(qs.pasted, lambda p: search_questions(conn, p.text, 10))
        lat["pasted_pages_only"] = _measure(qs.pasted, lambda p: search_pages(conn, p.text, 20))
        lat["filtered_direct"] = _measure(qs.filtered, lambda qf: _search_direct(conn, qf[0], qf[1]))
        lat["filtered_api"] = _measure(qs.filtered, lambda qf: get("/search", _search_params(qf[0], qf[1])))
        qids = [p.question_id for p in qs.pasted] or [r[0] for r in conn.execute("SELECT id FROM question LIMIT 50")]
        lat["question_detail_api"] = _measure(qids, lambda i: get(f"/questions/{i}"))
        lat["documents_api"] = _measure(range(max(20, n_queries // 3)), lambda _: get("/documents"))
        lat["exams_api"] = _measure(range(20), lambda _: get("/exams"))
        result["latency_ms"] = lat
        result["self_retrieval"] = self_retrieval(conn, qs.pasted)
    finally:
        conn.close()

    wal = settings.db_path.with_name(settings.db_path.name + "-wal")
    result["db_mb"] = round((settings.db_path.stat().st_size + (wal.stat().st_size if wal.exists() else 0))
                            / (1024 * 1024), 2)
    result["store_mb"] = _dir_mb(settings.store_dir)
    if subprocess_cold_start:
        result["cold_start_process_s"] = cold_start_subprocess(data_dir)
    result["peak_rss_mb"] = peak_rss_mb()
    return result


def import_timed(folder: Path, data_dir: Path) -> dict[str, Any]:
    """Cold import of ``folder`` into ``data_dir``, then a re-import (all duplicates)."""
    from .ingest.importer import import_paths

    settings = Settings.load(data_dir)
    conn = connect(settings.db_path)
    try:
        t = time.perf_counter()
        first = import_paths(conn, settings, [folder])
        cold = time.perf_counter() - t
        t = time.perf_counter()
        second = import_paths(conn, settings, [folder])
        again = time.perf_counter() - t
    finally:
        conn.close()
    return {"import_s": round(cold, 3), "reimport_s": round(again, 3),
            "imported": first.count("imported"), "failed": first.count("failed"),
            "unsupported": first.count("unsupported"), "reimport_duplicates": second.count("duplicate"),
            "reimport_imported": second.count("imported"),
            "questions": sum(f.questions for f in first.files), "answers": sum(f.answers for f in first.files)}


def bench_import(folder: Path, n_queries: int = DEFAULT_QUERIES, seed: int = 2405,
                 keep: Path | None = None) -> dict[str, Any]:
    """Import ``folder`` into a fresh temporary data dir and benchmark the result."""
    with tempfile.TemporaryDirectory(prefix="dtu02405-bench-") as tmp:
        data_dir = Path(keep) if keep else Path(tmp) / "data"
        if keep and (data_dir / "library.sqlite3").exists():
            raise FileExistsError(f"{data_dir} already holds a library; pick an empty directory")
        imp = import_timed(Path(folder), data_dir)
        res = bench_library(data_dir, n_queries, seed)
        res["import"] = imp
        res["source_folder"] = str(folder)
        return res


# --- output -------------------------------------------------------------------------------------

def format_report(r: dict[str, Any]) -> str:
    out: list[str] = []
    c = r.get("counts", {})
    out.append(f"Library: {r.get('data_dir')}")
    out.append("  documents={source_document} pages={page} exams={exam} questions={question} "
               "official_answers={official_answer}".format(**c) if c else "")
    if "import" in r:
        i = r["import"]
        out.append(f"Import:  cold {i['import_s']:.2f} s ({i['imported']} imported, {i['failed']} failed), "
                   f"re-import {i['reimport_s']:.2f} s ({i['reimport_duplicates']} duplicates, "
                   f"{i['reimport_imported']} re-imported)")
    out.append(f"Startup: create_app {r['create_app_s'] * 1000:.0f} ms"
               + (f", fresh process {r['cold_start_process_s']:.2f} s" if r.get("cold_start_process_s") else ""))
    rd = r.get("readiness_ms")
    out.append(f"Checks:  /self-check {r['self_check_ms']:.1f} ms (first {r['self_check_first_ms']:.1f} ms, "
               f"ok={r['self_check_ok']}"
               + (f" failed: {', '.join(r['self_check_failed'])}" if r.get("self_check_failed") else "")
               + "), /readiness " + (f"{rd:.1f} ms" if rd is not None else "n/a (404)"))
    pc = r["query_sets"]["pasted_chars"]
    out.append(f"Queries: {r['query_sets']['keyword']} keyword, {r['query_sets']['pasted']} pasted "
               f"(chars p50 {pc['p50']:.0f}, max {pc['max']:.0f}), {r['query_sets']['filtered']} filtered")
    out.append("")
    out.append(f"  {'latency (ms)':<24}{'n':>5}{'p50':>9}{'p95':>9}{'max':>9}{'mean':>9}")
    for name, s in r["latency_ms"].items():
        out.append(f"  {name:<24}{s['n']:>5}{s['p50']:>9.2f}{s['p95']:>9.2f}{s['max']:>9.2f}{s['mean']:>9.2f}")
    out.append("")
    sr = r["self_retrieval"]
    out.append(f"Self-retrieval (paste a question, n={sr['n']}): rank1 {sr['rank1']:.1%}, top3 {sr['top3']:.1%}, "
               f"top10 {sr['top10']:.1%}; same exam+number in either language: rank1 "
               f"{sr['rank1_same_number']:.1%}, top3 {sr['top3_same_number']:.1%}")
    rss = r.get("peak_rss_mb")
    out.append(f"Size:    db {r['db_mb']:.1f} MiB, store {r['store_mb']:.1f} MiB, peak RSS "
               + (f"{rss:.0f} MiB" if rss is not None else "n/a"))
    return "\n".join(line for line in out if line is not None)


def main(data_dir: Path | None, import_folder: Path | None, json_out: Path | None,
         n_queries: int = DEFAULT_QUERIES, seed: int = 2405) -> int:
    """Entry point for ``python -m dtu02405 bench``."""
    from .config import default_data_dir

    if import_folder:
        if not import_folder.exists():
            print(f"folder does not exist: {import_folder}", file=sys.stderr)
            return 2
        res = bench_import(import_folder, n_queries, seed)
    else:
        d = data_dir or default_data_dir()
        if not (d / "library.sqlite3").exists():
            print(f"no library at {d}; import first or pass --data-dir / --import", file=sys.stderr)
            return 2
        res = bench_library(d, n_queries, seed)
    print(format_report(res))
    if json_out:
        json_out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nwrote {json_out}")
    return 0
