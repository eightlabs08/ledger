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


def test_write_section_replaces_only_its_own_section(tmp_path):
    path = tmp_path / "B.md"
    path.write_text(f"# T\n\nnative\n\n{bench.HEADING}\n\nold\n\n### Sub\n\nold sub\n\n"
                    "## Later\n\nkeep me\n", encoding="utf-8")

    bench.write_section(f"{bench.HEADING}\n\nnew\n", path)
    bench.write_section(f"{bench.HEADING}\n\nnew\n", path)

    assert path.read_text(encoding="utf-8") == (
        f"# T\n\nnative\n\n{bench.HEADING}\n\nnew\n\n## Later\n\nkeep me\n")


def test_write_section_appends_when_missing(tmp_path):
    path = tmp_path / "B.md"
    path.write_text("# T\n", encoding="utf-8")

    bench.write_section(f"{bench.HEADING}\n\nnew\n", path)

    assert path.read_text(encoding="utf-8") == f"# T\n\n{bench.HEADING}\n\nnew\n"


def _row(low, median, high, rss):
    return {"min_s": low, "median_s": median, "max_s": high, "max_rss_bytes": rss,
            "mb_per_s": 1.0}


def test_verdict_names_the_node_version_and_where_blood_loses():
    results = {"implementations": {
        "blood": _row(0.9, 1.0, 1.1, 50),
        "v20.0.0": _row(1.9, 2.0, 2.1, 100),    # Blood wins both
        "v24.0.0": _row(0.7, 0.8, 0.85, 40),    # Blood slower, more memory
        "v26.0.0": _row(1.0, 1.05, 1.2, 100),   # ranges overlap: tied
    }}

    verdict = bench._verdict(results)

    assert "2.00x faster than Node v20.0.0" in verdict
    assert "slower than Node v24.0.0" in verdict
    assert "uses more peak memory than Node v24.0.0" in verdict
    assert "tied with Node v26.0.0" in verdict
