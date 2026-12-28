"""Smoke test for bench.py's core with a tiny N. Needs both analyzers built.

Run: python3 -m pytest tools/test_bench.py
"""
import sys

import pytest

import bench

CORPUS = bench.ROOT / "fixtures" / "edge-multi-tooluse.jsonl"


def test_run_bench_returns_results_dict():
    results = bench.run_bench(bench.COMMANDS, CORPUS, runs=2, warmup=1)

    assert set(results) == {"corpus", "bytes", "runs", "warmup", "implementations"}
    assert results["bytes"] == CORPUS.stat().st_size
    assert set(results["implementations"]) == {"blood", "node"}
    for row in results["implementations"].values():
        assert set(row) == {"median_s", "min_s", "max_s", "mb_per_s", "max_rss_bytes"}
        assert 0 < row["min_s"] <= row["median_s"] <= row["max_s"]
        assert row["max_rss_bytes"] > 0


def test_run_bench_rejects_a_failing_command():
    with pytest.raises(RuntimeError):
        bench.run_bench({"bad": [sys.executable, "-c", "raise SystemExit(3)"]},
                        CORPUS, runs=1, warmup=0)


def test_dx_metrics_are_computed():
    metrics = bench.dx_metrics()

    assert metrics["blood_loc"] >= metrics["blood_loc_without_tests"] > 0
    assert metrics["twin_loc"] > 0
    assert metrics["blood_build_commits"] == 10
