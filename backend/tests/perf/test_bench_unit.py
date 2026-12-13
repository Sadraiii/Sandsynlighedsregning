"""Fast checks of the benchmark harness on the tiny fixture library (part of the normal suite)."""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

from dtu02405 import bench
from dtu02405.cli import main as cli_main
from dtu02405.ingest.importer import import_paths


def test_percentiles_nearest_rank() -> None:
    p = bench.percentiles([float(x) for x in range(1, 101)])
    assert (p["n"], p["p50"], p["p95"], p["max"]) == (100, 50.0, 95.0, 100.0)
    assert bench.percentiles([])["n"] == 0


def test_paste_ify_adds_pdf_artefacts() -> None:
    text = "Der er en sandsynlighed på 1/5 for at finde en siddeplads, og effektiviteten er fin. " * 4
    out = bench.paste_ify(text, random.Random(1))
    assert "˚a" in out and "ﬁ" in out and "\n" in out
    assert "1 5" in out or "1/5" in out


def test_bench_library_is_read_only_and_finds_pasted_question(conn, settings, corpus: Path) -> None:
    import_paths(conn, settings, [corpus])
    conn.close()
    digest = hashlib.sha256(settings.db_path.read_bytes()).hexdigest()
    res = bench.bench_library(settings.data_dir, n_queries=6, subprocess_cold_start=False)
    assert hashlib.sha256(settings.db_path.read_bytes()).hexdigest() == digest
    assert res["counts"]["question"] == 3
    assert res["self_retrieval"]["top3"] == 1.0
    assert res["latency_ms"]["keyword_api"]["n"] == 6
    assert "latency (ms)" in bench.format_report(res)


def test_cli_bench_import_uses_temp_dir(tmp_path: Path, corpus: Path, capsys) -> None:
    out = tmp_path / "out.json"
    assert cli_main(["bench", "--import", str(corpus), "--queries", "4", "--json", str(out)]) == 0
    res = json.loads(out.read_text(encoding="utf-8"))
    assert res["import"]["imported"] == 3 and res["import"]["reimport_duplicates"] == 3
    assert not Path(res["data_dir"]).exists()  # temporary library is removed afterwards
    assert "Self-retrieval" in capsys.readouterr().out


def test_cli_bench_without_library_fails_cleanly(tmp_path: Path) -> None:
    assert cli_main(["bench", "--data-dir", str(tmp_path / "nope")]) == 2
