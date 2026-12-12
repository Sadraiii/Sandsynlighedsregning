"""Performance budgets on a full-size synthetic collection. Opt-in: ``pytest -m perf``.

Budgets are deliberately generous for a laptop; the measured numbers are printed
(``-s``) so regressions are visible long before a budget fails.
"""
from __future__ import annotations

import json
from typing import Any

import pytest

from dtu02405.bench import format_report

from .corpus import CorpusInfo

pytestmark = pytest.mark.perf

FULL_IMPORT_S = 60.0
KEYWORD_P95_MS = 100.0
PASTED_P95_MS = 300.0
QUESTION_DETAIL_P95_MS = 50.0
SELF_CHECK_S = 2.0
TOP3_SELF_RETRIEVAL = 0.95
CORPUS_BUILD_S = 60.0


def test_corpus_is_full_size(perf_corpus: CorpusInfo) -> None:
    assert perf_corpus.documents >= 450
    assert perf_corpus.pages >= 5000
    assert perf_corpus.exams >= 20
    assert perf_corpus.seconds < CORPUS_BUILD_S


def test_full_import_within_budget(perf_corpus: CorpusInfo, perf_import: dict[str, Any]) -> None:
    print(f"\nimport {perf_import['import_s']:.2f} s, re-import {perf_import['reimport_s']:.2f} s")
    assert perf_import["failed"] == 0
    assert perf_import["imported"] == perf_corpus.documents
    assert perf_import["questions"] == perf_corpus.questions
    assert perf_import["import_s"] < FULL_IMPORT_S
    # Re-importing the same folder only hashes files: every one is a duplicate.
    assert perf_import["reimport_duplicates"] == perf_corpus.documents
    assert perf_import["reimport_imported"] == 0
    assert perf_import["reimport_s"] < FULL_IMPORT_S / 4


def test_report_prints(perf_bench: dict[str, Any]) -> None:
    print("\n" + format_report(perf_bench))
    json.dumps(perf_bench)  # JSON-serialisable for --json


def test_parsed_counts_match_collection(perf_corpus: CorpusInfo, perf_bench: dict[str, Any]) -> None:
    c = perf_bench["counts"]
    assert c["source_document"] == perf_corpus.documents
    assert c["page"] == perf_corpus.pages
    assert c["exam"] == perf_corpus.exams
    assert c["question"] == perf_corpus.questions
    assert c["official_answer"] >= perf_corpus.answers


def test_pasted_queries_are_realistic(perf_bench: dict[str, Any]) -> None:
    qs = perf_bench["query_sets"]
    assert qs["keyword"] >= 50 and qs["pasted"] >= 50 and qs["filtered"] >= 50
    assert qs["pasted_chars"]["p50"] >= 300
    assert qs["pasted_chars"]["max"] <= 1500


@pytest.mark.parametrize("name", ["keyword_direct", "keyword_api"])
def test_keyword_search_p95(perf_bench: dict[str, Any], name: str) -> None:
    assert perf_bench["latency_ms"][name]["p95"] < KEYWORD_P95_MS


@pytest.mark.parametrize("name", ["pasted_direct", "pasted_api", "filtered_direct", "filtered_api"])
def test_pasted_and_filtered_search_p95(perf_bench: dict[str, Any], name: str) -> None:
    assert perf_bench["latency_ms"][name]["p95"] < PASTED_P95_MS


def test_question_detail_p95(perf_bench: dict[str, Any]) -> None:
    assert perf_bench["latency_ms"]["question_detail_api"]["p95"] < QUESTION_DETAIL_P95_MS


def test_self_check_within_budget(perf_bench: dict[str, Any]) -> None:
    # The offline socket guard is installed by the CLI, not inside pytest; every other check must pass.
    assert set(perf_bench["self_check_failed"]) <= {"offline_guard"}
    assert perf_bench["self_check_first_ms"] < SELF_CHECK_S * 1000
    if perf_bench["readiness_ms"] is not None:
        assert perf_bench["readiness_ms"] < SELF_CHECK_S * 1000


def test_pasting_a_question_finds_it(perf_bench: dict[str, Any]) -> None:
    sr = perf_bench["self_retrieval"]
    assert sr["n"] >= 50
    assert sr["top3"] >= TOP3_SELF_RETRIEVAL, sr["misses"]


def test_cold_start(perf_bench: dict[str, Any]) -> None:
    assert perf_bench["create_app_s"] < 2.0
    if perf_bench.get("cold_start_process_s") is not None:
        assert perf_bench["cold_start_process_s"] < 10.0
