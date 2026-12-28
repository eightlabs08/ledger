"""Benchmark the Blood analyzer against its Node twin and record it in BENCHMARKS.md.

Each corpus is first checked against the oracle, so a wrong answer is never timed.
Times are whole-process wall time with stdout discarded, after warm-up runs, with the
two implementations alternating so that drift hits both alike. Peak memory is the
child's ru_maxrss from wait4.

Usage: /usr/bin/python3 -I tools/bench.py [--runs 30] [--warmup 3] [--node PATH]...
Without --node it measures the node on PATH and the newest Node 24 (LTS) under nvm.
Every Node result is labelled with its version.
Use a Python built for the machine's own architecture: one running under Rosetta
adds translation overhead to every process it starts, so the script refuses.
Build both first: see BUILDING.md (Blood) and `npm run build` in twin/.
"""
import argparse
import datetime
import os
import platform
import re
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
    # wasm.blood is the browser entry, which the Node twin has no counterpart of.
    sources = sorted(p for p in (ROOT / "native").glob("*.blood") if p.name != "wasm.blood")
    return {
        "blood_loc": sum(map(_line_count, sources)),
        "blood_loc_without_tests": sum(
            _line_count(p) for p in sources if not p.name.endswith("_tests.blood")),
        "twin_loc": _line_count(ROOT / "twin" / "analyze.ts"),
        "twin_shim_loc": _line_count(ROOT / "twin" / "node-shim.d.ts"),
        "blood_build_commits": int(_output("git", "rev-list", "--count", BUILD_RANGE)),
    }


def default_nodes():
    """The node on PATH, plus the newest nvm-installed Node 24 if there is one."""
    nvm = Path(os.environ.get("NVM_DIR", Path.home() / ".nvm")) / "versions" / "node"
    lts = sorted(nvm.glob("v24.*/bin/node"),
                 key=lambda p: tuple(map(int, p.parts[-3][1:].split("."))))
    return ["node"] + [str(path) for path in lts[-1:]]


def node_commands(nodes):
    """Blood plus one twin command per Node version, keyed by that version."""
    commands = {"blood": COMMANDS["blood"]}
    for node in nodes:
        commands[_output(node, "-p", "process.version")] = [node, str(BUNDLE)]
    return commands


def check_correct(commands, corpus):
    """Raise unless every implementation matches the oracle on corpus."""
    sys.path.insert(0, str(ROOT / "tools"))
    import compare_loader
    import oracle

    compare = compare_loader.compare
    expected = oracle.summarize(str(corpus), compare.PRICING)
    for name, command in commands.items():
        actual = compare.run_ledger(corpus, shlex.join(command))
        problems = compare.diff(expected, actual)
        if problems:
            raise RuntimeError(f"{name} is wrong on {corpus.name}:\n" + "\n".join(problems))


def _label(name):
    return "Blood (native)" if name == "blood" else f"Node {name} twin"


def _table(results):
    lines = [f"`{results['corpus']}`, {results['bytes']:,} bytes, {results['runs']} runs "
             f"each after {results['warmup']} warm-up runs:", "",
             "| Implementation | Median | Min | Max | Throughput | Peak memory |",
             "|---|---|---|---|---|---|"]
    for name, row in results["implementations"].items():
        lines.append(f"| {_label(name)} | {row['median_s'] * 1000:.1f} ms "
                     f"| {row['min_s'] * 1000:.1f} | {row['max_s'] * 1000:.1f} "
                     f"| {row['mb_per_s']:.0f} MB/s | {row['max_rss_bytes'] / 1e6:.1f} MB |")
    return lines + ["", _verdict(results), ""]


def _compare_time(blood, node):
    """'faster', 'slower' or 'tied'. Overlapping min..max ranges count as a tie."""
    if blood["max_s"] < node["min_s"]:
        return "faster"
    return "slower" if blood["min_s"] > node["max_s"] else "tied"


def _verdict(results):
    """One sentence group per Node version, wins and losses alike."""
    rows = dict(results["implementations"])
    blood = rows.pop("blood")
    wins, losses = [], []
    for version, node in rows.items():
        outcome = _compare_time(blood, node)
        if outcome == "faster":
            wins.append(f"{node['median_s'] / blood['median_s']:.2f}x faster than "
                        f"Node {version} (median time)")
        elif outcome == "slower":
            losses.append(f"slower than Node {version} "
                          f"({blood['median_s'] / node['median_s']:.2f}x its median time)")
        else:
            losses.append(f"tied with Node {version} on time (run ranges overlap)")
        ratio = node["max_rss_bytes"] / blood["max_rss_bytes"]
        if ratio > 1:
            wins.append(f"{ratio:.1f}x less peak memory than Node {version}")
        elif ratio < 1:
            losses.append(f"uses more peak memory than Node {version}")
        else:
            losses.append(f"tied with Node {version} on peak memory")
    return (f"**Blood wins:** {'; '.join(wins) or 'nothing'}. "
            f"**Blood loses or ties:** {'; '.join(losses) or 'no time or memory result here'}.")


def _size_and_code_losses(metrics):
    losses = []
    binary, bundle = BINARY.stat().st_size, BUNDLE.stat().st_size
    if binary >= bundle:
        losses.append(f"shipped artifact size ({binary:,} bytes against {bundle:,}; the "
                      "Node runtime the bundle needs is not counted)")
    twin = metrics["twin_loc"] + metrics["twin_shim_loc"]
    if metrics["blood_loc_without_tests"] >= twin:
        losses.append(f"lines of code ({metrics['blood_loc_without_tests']} without tests "
                      f"against {twin})")
    return losses


def environment():
    arch = _output("node", "-p", "process.arch")
    lines = [f"{arch} Node, {platform.system()} "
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
             "Method: `/usr/bin/python3 -I tools/bench.py`. Every output is checked against "
             "`tools/oracle.py` before timing. Times are whole-process wall time "
             "(startup, reading, parsing, aggregating), stdout discarded, file in the "
             "page cache, implementations run in alternating order. Each program runs its "
             "own code on one thread and streams the file in 64 KiB reads; Node's runtime "
             "may use extra threads for GC, JIT and file I/O. MB is 10^6 bytes. "
             "The larger corpus is the 20 MB file repeated "
             f"{LARGE_COPIES} times. All input is synthetic.", ""]
    lines += ["### Headline", ""]
    for results in all_results:
        lines += [f"- `{results['corpus']}`. {_verdict(results)}"]
    lines += [f"- **Blood also loses on:** "
              f"{'; '.join(_size_and_code_losses(metrics)) or 'neither size nor code'}.", ""]
    for results in all_results:
        lines += _table(results)
    empty = startup["implementations"]
    times = ", ".join(f"{_label(name)} {row['median_s'] * 1000:.1f} ms"
                      for name, row in empty.items())
    lines += ["### Startup", "",
              f"Median on an empty file: {times}. This is part of every time above. "
              + _verdict(startup), ""]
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
        "- One machine, one synthetic corpus shape, only the Node versions named above. Other versions, "
        "line sizes and hardware can change the ranking.",
        "- The twin loses precision on token values or totals above 2^53; the Blood "
        "build's limit is 2^63. Neither occurs in the fixtures.",
    ]
    return "\n".join(lines) + "\n"


def write_section(section, path=BENCHMARKS):
    """Replace this script's section (up to the next "## " heading), or append it."""
    text = path.read_text(encoding="utf-8")
    before, found, rest = text.partition(HEADING + "\n")
    following = re.search(r"^## ", rest, flags=re.MULTILINE) if found else None
    after = "\n" + rest[following.start():] if following else ""
    path.write_text(before.rstrip() + "\n\n" + section.rstrip() + "\n" + after,
                    encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=30)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--node", action="append", help="node binary; repeatable")
    args = parser.parse_args()
    if is_translated():
        sys.exit("bench: this Python runs under Rosetta; use /usr/bin/python3 -I")

    commands = node_commands(args.node or default_nodes())
    large = ROOT / "build" / "session-200mb.jsonl"
    large.write_bytes(SAMPLE.read_bytes() * LARGE_COPIES)
    try:
        all_results = []
        for corpus in (SAMPLE, large):
            check_correct(commands, corpus)
            all_results.append(run_bench(commands, corpus, args.runs, args.warmup))
        empty = ROOT / "fixtures" / "edge-empty.jsonl"
        check_correct(commands, empty)
        startup = run_bench(commands, empty, args.runs, args.warmup)
    finally:
        large.unlink()
    section = report(all_results, startup)
    write_section(section)
    print(section)


if __name__ == "__main__":
    main()
