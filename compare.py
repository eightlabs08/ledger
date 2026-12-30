"""Acceptance test for the Blood 'ledger' analyzer and its Node twin.

Runs the built Blood binary and then the Node twin on the 20 MB fixture and the edge fixtures and asserts
its stdout JSON equals the reference oracle (tools/oracle.py) on the same file:
every integer field exactly, cost_usd within 1e-6.

The commands come from the env vars LEDGER_CMD (Blood, default ./build/ledger) and
TWIN_CMD (default node twin/dist/analyze.mjs); the .jsonl path is appended as the
final argument.

Usage: python3 -I compare.py
"""
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import oracle  # noqa: E402

PRICING = json.loads((ROOT / "tools" / "pricing.json").read_text(encoding="utf-8"))
LEDGER_CMD = os.environ.get("LEDGER_CMD", str(ROOT / "build" / "ledger"))
TWIN_CMD = os.environ.get(
    "TWIN_CMD", shlex.join(["node", str(ROOT / "twin" / "dist" / "analyze.mjs")]))

FIXTURES = [
    ROOT / "fixtures" / "session-20mb.jsonl",
    ROOT / "fixtures" / "edge-empty.jsonl",
    ROOT / "fixtures" / "edge-all-malformed.jsonl",
    ROOT / "fixtures" / "edge-no-usage.jsonl",
    ROOT / "fixtures" / "edge-unknown-model.jsonl",
    ROOT / "fixtures" / "edge-multi-tooluse.jsonl",
    ROOT / "fixtures" / "edge-dup-identical.jsonl",
    ROOT / "fixtures" / "edge-dup-differs.jsonl",
    ROOT / "fixtures" / "edge-dup-interleaved.jsonl",
    ROOT / "fixtures" / "edge-dup-no-model.jsonl",
    ROOT / "fixtures" / "edge-dup-no-id.jsonl",
    ROOT / "fixtures" / "edge-unpriced.jsonl",
    ROOT / "fixtures" / "edge-tool-echo.jsonl",
    ROOT / "fixtures" / "edge-tool-id.jsonl",
]

COST_TOL = 1e-6


def run_ledger(path, command=LEDGER_CMD):
    cmd = shlex.split(command) + [str(path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        raise RuntimeError(
            f"command not found: {cmd[0]} "
            f"(set LEDGER_CMD / TWIN_CMD, or build the analyzers first)")
    if proc.returncode != 0:
        raise RuntimeError(
            f"ledger exited {proc.returncode} on {path.name}\n"
            f"cmd: {' '.join(cmd)}\nstderr:\n{proc.stderr.strip()}")
    try:
        return json.loads(proc.stdout)
    except ValueError as err:
        raise RuntimeError(
            f"ledger stdout was not JSON on {path.name}: {err}\n"
            f"stdout (first 400 chars):\n{proc.stdout[:400]}")


def diff(expected, actual):
    """Return a list of human-readable mismatches ([] means equal under the contract)."""
    problems = []
    exp = dict(expected)
    act = dict(actual) if isinstance(actual, dict) else {}
    exp_cost = exp.pop("cost_usd", None)
    act_cost = act.pop("cost_usd", None)
    if exp != act:
        for key in ("lines", "totals", "by_model", "by_tool", "unpriced_models"):
            if exp.get(key) != act.get(key):
                problems.append(f"  {key}: expected {exp.get(key)!r} got {act.get(key)!r}")
        extra = set(act) - set(exp)
        if extra:
            problems.append(f"  unexpected keys: {sorted(extra)}")
    if act_cost is None:
        problems.append("  cost_usd: missing from ledger output")
    elif not isinstance(act_cost, (int, float)):
        problems.append(f"  cost_usd: not a number ({act_cost!r})")
    elif abs(float(exp_cost) - float(act_cost)) > COST_TOL:
        problems.append(f"  cost_usd: expected {exp_cost} got {act_cost} (tol {COST_TOL})")
    return problems


def main():
    missing = [f for f in FIXTURES if not f.exists()]
    if missing:
        print("FAIL: fixtures missing — run gen_sessions.py and gen_edge_fixtures.py first:")
        for f in missing:
            print(f"  {f}")
        return 1

    expected_by_fixture = {f: oracle.summarize(str(f), PRICING) for f in FIXTURES}
    failures = 0
    for label, command in (("blood", LEDGER_CMD), ("twin", TWIN_CMD)):
        for fixture, expected in expected_by_fixture.items():
            try:
                actual = run_ledger(fixture, command)
            except RuntimeError as err:
                print(f"FAIL [{label}] {fixture.name}: {err}")
                failures += 1
                continue
            problems = diff(expected, actual)
            if problems:
                print(f"FAIL [{label}] {fixture.name}:")
                print("\n".join(problems))
                failures += 1
            else:
                print(f"PASS [{label}] {fixture.name} "
                      f"(lines={expected['lines']}, cost_usd={expected['cost_usd']:.6f})")

    print()
    if failures:
        print(f"{failures}/{2 * len(FIXTURES)} checks FAILED")
        return 1
    print(f"blood and twin match the oracle on all {len(FIXTURES)} fixtures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
