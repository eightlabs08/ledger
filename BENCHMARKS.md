# Benchmarks: Blood native analyzer

## What changed on 2026-12-31

- `by_tool` now counts each `tool_use` id once. Newer Claude Code logs echo earlier `tool_use`
  blocks on `api-request-blob` lines, so the old count was too high on real logs. This is part of
  contract v2. Keeping the ids costs memory as well: the native build's peak on the 20 MB fixture
  went from 3.7 MB to 4.7 MB (about 10,800 tool calls).
- The "Blood vs Node twin" and WASM sections below were measured again on 2026-12-31, on mains
  power (`pmset -g batt`: "Now drawing from 'AC Power'"). The 2026-12-30 run was on battery.
  The medians from both runs:

| Median, synthetic input | 2026-12-30, battery | 2026-12-31, mains |
|---|---|---|
| Blood native, 20 MB | 48.1 ms, 3.7 MB | 46.8 ms, 4.7 MB |
| Node v20.19.4 twin, 20 MB | 196.1 ms | 183.6 ms |
| Node v24.22.3 twin, 20 MB | 173.4 ms | 168.9 ms |
| Blood native, 200 MB | 432.6 ms | 427.2 ms |
| Node v24.22.3 twin, 200 MB | 1211.6 ms | 1171.0 ms |
| Blood vs Node v24.22.3, 20 MB / 200 MB | 3.61x / 2.80x | 3.61x / 2.74x |
| Startup (empty file), Blood / Node v24.22.3 | 5.2 / 43.4 ms | 4.6 / 41.2 ms |
| WASM in-process, Node v20.19.4 / v24.22.3 | 66.7 / 60.0 ms | 66.1 / 62.9 ms |

  The two runs are not a clean test of power alone: the 2026-12-31 builds also contain the
  `by_tool` fix. The medians moved by 1 to 7 per cent and the Blood-vs-Node ratio barely moved.
  Both runs have a few slow outliers (the maxima), so compare medians.

## What changed on 2026-12-30

Commits from 2026-12-30 call the intermediate steps of contract v2 "v2" and "v3"; the measurements of that day predate its `by_tool` fix (2026-12-31).

- Blood 0.0.28 (pinned in `native/package.blood`), up from 0.0.25. Nothing broke on the upgrade.
- Contract v2. Usage now counts once per `message.id`, and models with no rate are listed in
  `unpriced_models`. Keeping one entry per id costs memory: the native build's peak went from
  2.0 MB to 3.7 MB on the 20 MB fixture (about 12,000 ids). A one-off check in the fix session
  measured 269 MB for 1 million lines that all have different ids.
- The "Blood vs Node twin" and WASM sections below were measured again on 2026-12-30, and once
  more on 2026-12-31 (see above). The first table here is the original 0.0.25 measurement and is
  kept as a record.
- Every 2026-12-30 number was taken on battery power; the machine could not be plugged in.

## First measurement (Blood 0.0.25, contract v1)

Measured 2026-12-28.

| Input | Size | Wall time (median) | Throughput |
|---|---|---|---|
| `fixtures/session-20mb.jsonl` | 20,972,156 bytes | 49.0 ms (min 47.9, max 51.3) | 428 MB/s (408 MiB/s) |

- Machine: Apple M3 Max, 14 cores, 96 GiB, macOS 26.6.2, **on battery power**.
- Build: Blood 0.0.25, default (release) `blood build`, Apple clang 21. Binary: 434,899 bytes.
- Method: 30 runs after one warm-up run, file already in the page cache, stdout discarded.
  Time is for the whole process, so it includes startup, reading, parsing and
  aggregating. It is not parse time alone. The program is single-threaded.
- Memory (`/usr/bin/time -l`, one run): 2.0 MB maximum resident set, on both the 20 MB
  file and a 209.7 MB file (the fixture repeated 10 times; 0.40 s, output matched the oracle).

The input is synthetic. Other line shapes and sizes will give other numbers. The comparison
with Node is in the next section.

## Blood vs Node twin

Measured 2026-12-31. arm64 Node, Darwin 26.6.2, Apple M3 Max, on mains power.

Method: `/usr/bin/python3 -I tools/bench.py`. Every output is checked against `tools/oracle.py` before timing. Times are whole-process wall time (startup, reading, parsing, aggregating), stdout discarded, file in the page cache, implementations run in alternating order. Each program runs its own code on one thread and streams the file in 64 KiB reads; Node's runtime may use extra threads for GC, JIT and file I/O. MB is 10^6 bytes. The larger corpus is the 20 MB file repeated 10 times. All input is synthetic.

### Headline

- `session-20mb.jsonl`. **Blood wins:** 3.92x faster than Node v20.19.4 (median time); 12.5x less peak memory than Node v20.19.4; 3.61x faster than Node v24.22.3 (median time); 15.4x less peak memory than Node v24.22.3. **Blood loses or ties:** no time or memory result here.
- `session-200mb.jsonl`. **Blood wins:** 3.14x faster than Node v20.19.4 (median time); 20.2x less peak memory than Node v20.19.4; 2.74x faster than Node v24.22.3 (median time); 29.6x less peak memory than Node v24.22.3. **Blood loses or ties:** no time or memory result here.
- **Blood also loses on:** shipped artifact size (450,947 bytes against 7,677; the Node runtime the bundle needs is not counted); lines of code (416 without tests against 256).

`session-20mb.jsonl`, 20,972,156 bytes, 30 runs each after 3 warm-up runs:

| Implementation | Median | Min | Max | Throughput | Peak memory |
|---|---|---|---|---|---|
| Blood (native) | 46.8 ms | 45.8 | 68.0 | 448 MB/s | 4.7 MB |
| Node v20.19.4 twin | 183.6 ms | 175.6 | 247.3 | 114 MB/s | 58.4 MB |
| Node v24.22.3 twin | 168.9 ms | 161.7 | 205.2 | 124 MB/s | 71.9 MB |

**Blood wins:** 3.92x faster than Node v20.19.4 (median time); 12.5x less peak memory than Node v20.19.4; 3.61x faster than Node v24.22.3 (median time); 15.4x less peak memory than Node v24.22.3. **Blood loses or ties:** no time or memory result here.

`session-200mb.jsonl`, 209,721,560 bytes, 30 runs each after 3 warm-up runs:

| Implementation | Median | Min | Max | Throughput | Peak memory |
|---|---|---|---|---|---|
| Blood (native) | 427.2 ms | 420.1 | 456.5 | 491 MB/s | 4.7 MB |
| Node v20.19.4 twin | 1340.9 ms | 1296.8 | 1397.5 | 156 MB/s | 94.5 MB |
| Node v24.22.3 twin | 1171.0 ms | 1143.3 | 1317.4 | 179 MB/s | 138.2 MB |

**Blood wins:** 3.14x faster than Node v20.19.4 (median time); 20.2x less peak memory than Node v20.19.4; 2.74x faster than Node v24.22.3 (median time); 29.6x less peak memory than Node v24.22.3. **Blood loses or ties:** no time or memory result here.

### Startup

Median on an empty file: Blood (native) 4.6 ms, Node v20.19.4 twin 36.4 ms, Node v24.22.3 twin 41.2 ms. This is part of every time above. **Blood wins:** 7.84x faster than Node v20.19.4 (median time); 21.8x less peak memory than Node v20.19.4; 8.89x faster than Node v24.22.3 (median time); 28.5x less peak memory than Node v24.22.3. **Blood loses or ties:** no time or memory result here.

### Size

| Artifact | Bytes | Also needed to run |
|---|---|---|
| `build/ledger` | 450,947 | nothing beyond system libraries |
| `twin/dist/analyze.mjs` | 7,677 | the Node runtime (installed separately, not counted) and `tools/pricing.json` |

The Blood binary has the rates compiled in; the twin reads them at run time.

### Developer experience

- Blood source now: 596 lines (416 without tests). The first agent build was 354 lines (235 without tests), in 10 commits (`git rev-list --count cb340b5..05f9f29`).
- Node twin: 235 lines of TypeScript plus a 21-line type shim.
- Dead end in the Blood build: `std.json.Cursor.field` returns the first of two duplicate keys, Python keeps the last. The session found this by probing (commit 0f3d156) and switched to `std.json.Doc.get`.
- The twin has its own trap: `JSON.parse` cannot tell `1.0` from `1`, so lines that may hold a non-integer are parsed a second time. It also splits on `\n` itself because `readline` breaks on U+2028.
- Turns-to-green and stuck-event counts were not recorded in the Task 2 notes, so they are not reported.
- Not a like-for-like DX test: the twin was written afterwards, with the oracle, the Blood solution and its hostile-input cases already available.

### Limits

- The 200 MB corpus is the 20 MB file repeated, so from the second copy on every message.id and tool_use id is a repeat. Under contract v2 that file therefore sums to the same tokens and tool calls as the 20 MB file, and it measures throughput on repeated ids. It is not a 200 MB file of distinct messages.
- One machine, one synthetic corpus shape, only the Node versions named above. Other versions, line sizes and hardware can change the ranking.
- The twin loses precision on token values or totals above 2^53; the Blood build's limit is 2^63. Neither occurs in the fixtures.

## WASM build

Measured again 2026-12-31 on the machine above, on mains power. `web/ledger.wasm` is 281,949 bytes,
built with Blood 0.0.28 (`--target wasm32-unknown-unknown`), NDK clang and wasm-ld 18.0.1, and
rebuilding it from the same commit gives the same bytes. It has no imports, so it has no way to
reach the network or the file system.

On all fifteen fixture files its output is byte-identical to the native binary's, and on the
fourteen in `compare.py` it matches `tools/oracle.py`.

`fixtures/session-20mb.jsonl`, 20,972,156 bytes, 30 runs, in-process (`node tools/test_wasm.mjs`).

| Runtime | 2026-12-31 median (min, max), mains, contract v2 | 2026-12-30 median, battery | 2026-12-28 median, Blood 0.0.25, contract v1 | Wasm linear memory (now) |
|---|---|---|---|---|
| Node v20.19.4 (V8) | 66.1 ms (64.3, 73.5) | 66.7 ms | 61.7 ms | 26.3 MB |
| Node v24.22.3 (V8) | 62.9 ms (59.6, 128.7) | 60.0 ms | 58.3 ms | 26.3 MB |

- In-process: new instance, copy the input in, analyze, decode and `JSON.parse`. The module is
  already compiled and the file already read.
- Whole-process times were not measured again. On 2026-12-28 (0.0.25, contract v1) they were
  117.6 ms on Node v20.19.4 and 116.3 ms on Node v24.22.3, against 44.9 ms for the native binary
  in the same run, and peak memory was about 103 to 109 MB. **WASM loses to native** on time and memory.
- The WASM build holds the whole file in memory. The native binary streams it.
- Browser: one run in headless Google Chrome 159.0.8154.113 on 2026-12-28 (0.0.25 build) showed
  66 ms for the 20 MB file, and no network request was made after the file was chosen. Not repeated
  for the 0.0.28 build.

### Largest input (`node tools/test_wasm.mjs --limit`)

Measured 2026-12-28 on the 0.0.25 build, not repeated. The 20 MB fixture repeated. The largest size that worked was 2,097,215,600 bytes (2,099.4 MB of
linear memory), on both Node v20.19.4 and v24.22.3. The next size tried, 2,621,519,500 bytes,
failed to allocate. Sizes in between were not tried. Browsers have their own, possibly lower,
limits on file and memory size; those were not measured.

