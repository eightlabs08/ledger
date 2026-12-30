// Acceptance test for web/ledger.wasm, driven through web/bridge.js (the code the page runs).
//
// The WASM summary must equal tools/oracle.py on every fixture and be byte-identical
// to the native binary's stdout. Prints time and memory for the 20 MB fixture.
//
// Usage: node tools/test_wasm.mjs            (acceptance)
//        node tools/test_wasm.mjs --limit    (also find the largest input that works)
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { isDeepStrictEqual } from "node:util";

import { analyze, loadLedger } from "../web/bridge.js";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const FIXTURES = ["session-20mb", "edge-empty", "edge-all-malformed", "edge-no-usage",
  "edge-unknown-model", "edge-multi-tooluse", "edge-dup-identical", "edge-dup-differs",
  "edge-dup-interleaved", "edge-dup-no-model", "edge-dup-no-id",
  "edge-unpriced", "edge-tool-echo", "edge-tool-id"];
const RUNS = 30;
const COST_TOL = 1e-6;

const fixturePath = (name) => join(ROOT, "fixtures", `${name}.jsonl`);
const run = (command, args) => execFileSync(command, args, { maxBuffer: 1 << 28 });
const oracle = (path) => JSON.parse(run("python3", ["-I", join(ROOT, "tools", "oracle.py"), path]));

function matchesOracle(actual, expected) {
  const { cost_usd: cost, ...rest } = actual;
  const { cost_usd: wantedCost, ...wanted } = expected;
  return isDeepStrictEqual(rest, wanted) && Math.abs(cost - wantedCost) <= COST_TOL;
}

const ledger = await loadLedger(readFileSync(join(ROOT, "web", "ledger.wasm")));
let failures = 0;
const check = (ok, label) => {
  console.log(`${ok ? "PASS" : "FAIL"} ${label}`);
  if (!ok) failures += 1;
};

for (const name of FIXTURES) {
  const path = fixturePath(name);
  const { json, summary } = analyze(ledger, readFileSync(path));
  check(matchesOracle(summary, oracle(path)), `${name} matches oracle`);
  check(json === run(join(ROOT, "build", "ledger"), [path]).toString("utf8"),
    `${name} bytes equal native stdout`);
}

// A result larger than the first output buffer must still come back whole.
const names = Array.from({ length: 40000 }, (_, i) => `tool_${i}_${"x".repeat(40)}`);
const wide = Buffer.from(names.map((name) => JSON.stringify(
  { message: { content: [{ type: "tool_use", name }] } })).join("\n"));
check(Object.keys(analyze(ledger, wide).summary.by_tool).length === names.length,
  "output larger than the first buffer");

const input = readFileSync(fixturePath("session-20mb"));
analyze(ledger, input);
const times = [];
let memoryBytes = 0;
for (let i = 0; i < RUNS; i += 1) {
  const start = performance.now();
  ({ memoryBytes } = analyze(ledger, input));
  times.push(performance.now() - start);
}
times.sort((a, b) => a - b);
const median = (times[RUNS / 2 - 1] + times[RUNS / 2]) / 2;
console.log(`node ${process.version}: input ${input.length} bytes, median ${median.toFixed(1)} ms ` +
  `(min ${times[0].toFixed(1)}, max ${times[RUNS - 1].toFixed(1)}, ${RUNS} runs), ` +
  `wasm linear memory ${(memoryBytes / 1e6).toFixed(1)} MB, ` +
  `process peak RSS ${(process.resourceUsage().maxRSS * 1024 / 1e6).toFixed(1)} MB`);

if (process.argv.includes("--limit")) {
  const expected = oracle(fixturePath("session-20mb"));
  let largest = 0;
  for (const copies of [10, 25, 50, 75, 100, 125, 150, 175, 200]) {
    try {
      const big = Buffer.alloc(input.length * copies, input);
      const { summary, memoryBytes: used } = analyze(ledger, big);
      if (summary.lines !== expected.lines * copies) throw new Error("wrong line count");
      largest = big.length;
      console.log(`limit: ${big.length} bytes ok, linear memory ${(used / 1e6).toFixed(1)} MB`);
    } catch (error) {
      console.log(`limit: ${input.length * copies} bytes failed (${error.message})`);
      break;
    }
  }
  console.log(`largest input that worked: ${largest} bytes`);
}

process.exit(failures ? 1 : 0);
