"""Benchmark the Blood analyzer against its Node twin and record it in BENCHMARKS.md.

Each corpus is first checked against the oracle, so a wrong answer is never timed.
Times are whole-process wall time with stdout discarded, after warm-up runs, with the
two implementations alternating so that drift hits both alike. Peak memory is the
child's ru_maxrss from wait4.

Usage: /usr/bin/python3 -I tools/bench.py [--runs 30] [--warmup 3]
Use a Python built for the machine's own architecture: one running under Rosetta
adds translation overhead to every process it starts, so the script refuses.
Build both first: see BUILDING.md (Blood) and `npm run build` in twin/.
"""
import argparse
import datetime
import os
import platform
import shlex
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BINARY = ROOT / "build" / "ledger"
BUNDLE = ROOT / "twin" / "dist" / "analyze.mjs"
SAMPLE = ROOT / "fixtures" / "session-20mb.jsonl"
BENCHMARKS = ROOT / "BENCHMARKS.md"
COMMANDS = {"blood": [str(BINARY)], "node": ["node", str(BUNDLE)]}
LABELS = {"blood": "Blood (native)", "node": "Node twin"}
HEADING = "## Blood vs Node twin"
# Task 2's captured build: from the acceptance test to its last commit.
BUILD_RANGE = "8073ea7..efa172b"
LARGE_COPIES = 10


def run_once(command, corpus):
    """Run one process; return (wall seconds, peak resident bytes)."""
    start = time.perf_counter()
    process = subprocess.Popen(command + [str(corpus)], stdout=subprocess.DEVNULL)
    _, status, usage = os.wait4(process.pid, 0)
    elapsed = time.perf_counter() - start
    process.returncode = os.waitstatus_to_exitcode(status)
    if process.returncode != 0:
        raise RuntimeError(f"{command} exited {process.returncode} on {corpus}")
    # ru_maxrss is bytes on macOS and KiB on Linux.
    unit = 1 if sys.platform == "darwin" else 1024
    return elapsed, usage.ru_maxrss * unit


def run_bench(commands, corpus, runs, warmup):
    """Time every command on corpus and return the results dict."""
    size = Path(corpus).stat().st_size
    for _ in range(warmup):
        for command in commands.values():
            run_once(command, corpus)

    samples = {name: [] for name in commands}
    for index in range(runs):
        order = list(commands) if index % 2 == 0 else list(reversed(commands))
        for name in order:
            samples[name].append(run_once(commands[name], corpus))

    rows = {}
    for name, pairs in samples.items():
        times = [seconds for seconds, _ in pairs]
        median = statistics.median(times)
        rows[name] = {"median_s": median, "min_s": min(times), "max_s": max(times),
                      "mb_per_s": size / median / 1e6,
                      "max_rss_bytes": max(rss for _, rss in pairs)}
    return {"corpus": Path(corpus).name, "bytes": size, "runs": runs, "warmup": warmup,
            "implementations": rows}


def _output(*command):
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                          check=True).stdout.strip()


def _line_count(path):
    return path.read_bytes().count(b"\n")


def dx_metrics():
    """Developer-experience numbers that can be computed from the repo."""
    sources = sorted((ROOT / "native").glob("*.blood"))
    return {
        "blood_loc": sum(map(_line_count, sources)),
        "blood_loc_without_tests": sum(
            _line_count(p) for p in sources if not p.name.endswith("_tests.blood")),
        "twin_loc": _line_count(ROOT / "twin" / "analyze.ts"),
        "twin_shim_loc": _line_count(ROOT / "twin" / "node-shim.d.ts"),
        "blood_build_commits": int(_output("git", "rev-list", "--count", BUILD_RANGE)),
    }


def check_correct(corpus):
    """Raise unless both implementations match the oracle on corpus."""
    sys.path.insert(0, str(ROOT / "tools"))
    import compare_loader
    import oracle

    compare = compare_loader.compare
    expected = oracle.summarize(str(corpus), compare.PRICING)
    for name, command in COMMANDS.items():
        actual = compare.run_ledger(corpus, shlex.join(command))
        problems = compare.diff(expected, actual)
        if problems:
            raise RuntimeError(f"{name} is wrong on {corpus.name}:\n" + "\n".join(problems))


def _table(results):
    lines = [f"`{results['corpus']}`, {results['bytes']:,} bytes, {results['runs']} runs "
             f"each after {results['warmup']} warm-up runs:", "",
             "| Implementation | Median | Min | Max | Throughput | Peak memory |",
             "|---|---|---|---|---|---|"]
    for name, row in results["implementations"].items():
        lines.append(f"| {LABELS[name]} | {row['median_s'] * 1000:.1f} ms "
                     f"| {row['min_s'] * 1000:.1f} | {row['max_s'] * 1000:.1f} "
                     f"| {row['mb_per_s']:.0f} MB/s | {row['max_rss_bytes'] / 1e6:.1f} MB |")
    return lines + ["", _verdict(results), ""]


def _verdict(results):
    rows = results["implementations"]
    fast, slow = sorted(rows, key=lambda name: rows[name]["median_s"])
    ratio = rows[slow]["median_s"] / rows[fast]["median_s"]
    lean, heavy = sorted(rows, key=lambda name: rows[name]["max_rss_bytes"])
    memory = rows[heavy]["max_rss_bytes"] / rows[lean]["max_rss_bytes"]
    return (f"**{LABELS[fast]} is faster: {ratio:.2f}x on median time.** "
            f"{LABELS[lean]} uses {memory:.1f}x less peak memory.")


def environment():
    node = _output("node", "-v")
    arch = _output("node", "-p", "process.arch")
    lines = [f"Node {node} ({arch}), {platform.system()} "
             f"{platform.mac_ver()[0] or platform.release()}"]
    if sys.platform == "darwin":
        lines.append(_output("sysctl", "-n", "machdep.cpu.brand_string"))
        power = _output("pmset", "-g", "batt").splitlines()[0]
        lines.append("on battery power" if "Battery" in power else "on mains power")
    return ", ".join(lines)


def is_translated():
    """True when this Python is an x86_64 build running under Rosetta."""
    if sys.platform != "darwin":
        return False
    probe = subprocess.run(["sysctl", "-n", "sysctl.proc_translated"],
                           capture_output=True, text=True)
    return probe.stdout.strip() == "1"


def report(all_results, startup):
    metrics = dx_metrics()
    lines = [HEADING, "",
             f"Measured {datetime.date.today().isoformat()}. {environment()}.", "",
             "Method: `/usr/bin/python3 -I tools/bench.py`. Both outputs are checked against "
             "`tools/oracle.py` before timing. Times are whole-process wall time "
             "(startup, reading, parsing, aggregating), stdout discarded, file in the "
             "page cache, the two implementations alternating. Both programs run their "
             "own code on one thread and stream the file in 64 KiB reads; Node's runtime "
             "may use extra threads for GC, JIT and file I/O. MB is 10^6 bytes. "
             "The larger corpus is the 20 MB file repeated "
             f"{LARGE_COPIES} times. All input is synthetic.", ""]
    for results in all_results:
        lines += _table(results)
    empty = startup["implementations"]
    lines += ["### Startup", "",
              f"Median on an empty file: Blood {empty['blood']['median_s'] * 1000:.1f} ms, "
              f"Node twin {empty['node']['median_s'] * 1000:.1f} ms. This is part of every "
              "time above.", ""]
    lines += [
        "### Size", "",
        "| Artifact | Bytes | Also needed to run |", "|---|---|---|",
        f"| `build/ledger` | {BINARY.stat().st_size:,} | nothing beyond system libraries |",
        f"| `twin/dist/analyze.mjs` | {BUNDLE.stat().st_size:,} | the Node runtime "
        "(installed separately, not counted) and `tools/pricing.json` |", "",
        "The Blood binary has the rates compiled in; the twin reads them at run time.", "",
        "### Developer experience", "",
        f"- Agent-written Blood: {metrics['blood_loc']} lines "
        f"({metrics['blood_loc_without_tests']} without tests), in "
        f"{metrics['blood_build_commits']} commits (`git rev-list --count {BUILD_RANGE}`).",
        f"- Node twin: {metrics['twin_loc']} lines of TypeScript plus a "
        f"{metrics['twin_shim_loc']}-line type shim.",
        "- Dead end in the Blood build: `std.json.Cursor.field` returns the first of two "
        "duplicate keys, Python keeps the last. The session found this by probing "
        "(commit da97ebb) and switched to `std.json.Doc.get`.",
        "- The twin has its own trap: `JSON.parse` cannot tell `1.0` from `1`, so lines "
        "that may hold a non-integer are parsed a second time. It also splits on `\\n` "
        "itself because `readline` breaks on U+2028.",
        "- Turns-to-green and stuck-event counts were not recorded in the Task 2 notes, "
        "so they are not reported.",
        "- Not a like-for-like DX test: the twin was written afterwards, with the oracle, "
        "the Blood solution and its hostile-input cases already available.", "",
        "### Limits", "",
        "- One machine, one Node version, one synthetic corpus shape. Other versions, "
        "line sizes and hardware can change the ranking.",
        "- The twin loses precision on token values or totals above 2^53; the Blood "
        "build's limit is 2^63. Neither occurs in the fixtures.",
    ]
    return "\n".join(lines) + "\n"


def write_section(section):
    """Replace this script's section of BENCHMARKS.md, keeping what comes before it."""
    text = BENCHMARKS.read_text(encoding="utf-8")
    BENCHMARKS.write_text(text.split(HEADING)[0].rstrip() + "\n\n" + section,
                          encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=3)
    args = parser.parse_args()
    if is_translated():
        sys.exit("bench: this Python runs under Rosetta; use /usr/bin/python3 -I")

    large = ROOT / "build" / "session-200mb.jsonl"
    large.write_bytes(SAMPLE.read_bytes() * LARGE_COPIES)
    try:
        all_results = []
        for corpus in (SAMPLE, large):
            check_correct(corpus)
            all_results.append(run_bench(COMMANDS, corpus, args.runs, args.warmup))
        empty = ROOT / "fixtures" / "edge-empty.jsonl"
        check_correct(empty)
        startup = run_bench(COMMANDS, empty, args.runs, args.warmup)
    finally:
        large.unlink()
    section = report(all_results, startup)
    write_section(section)
    print(section)


if __name__ == "__main__":
    main()
