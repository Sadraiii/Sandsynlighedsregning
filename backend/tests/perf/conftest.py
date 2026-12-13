"""Session fixtures for the perf suite: one synthetic collection, one import, one benchmark run.

Set ``DTU02405_PERF_CACHE=<dir>`` to keep the generated collection between runs
(it is regenerated when ``CORPUS_VERSION`` changes).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from dtu02405.bench import bench_library, import_timed

from .corpus import CORPUS_VERSION, CorpusInfo, build_corpus, summary


@pytest.fixture(scope="session")
def perf_corpus(tmp_path_factory: pytest.TempPathFactory) -> CorpusInfo:
    cache = os.environ.get("DTU02405_PERF_CACHE")
    if not cache:
        return build_corpus(tmp_path_factory.mktemp("perf") / "corpus")
    root = Path(cache) / f"corpus-v{CORPUS_VERSION}"
    stamp = root / "corpus.json"
    if stamp.exists():
        d = json.loads(stamp.read_text(encoding="utf-8"))
        d.pop("root", None)
        return CorpusInfo(root=root / "files", **d)
    info = build_corpus(root / "files")
    stamp.write_text(json.dumps(summary(info)), encoding="utf-8")
    return info


@pytest.fixture(scope="session")
def perf_import(perf_corpus: CorpusInfo, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    data_dir = tmp_path_factory.mktemp("perf-data") / "data"
    res = import_timed(perf_corpus.root, data_dir)
    res["data_dir"] = data_dir
    return res


@pytest.fixture(scope="session")
def perf_bench(perf_import: dict[str, Any]) -> dict[str, Any]:
    return bench_library(perf_import["data_dir"], n_queries=60, subprocess_cold_start=True)
