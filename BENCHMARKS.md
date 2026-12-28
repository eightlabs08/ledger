# Benchmarks: Blood native analyzer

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

Measured 2026-12-28. arm64 Node, Darwin 26.6.2, Apple M3 Max, on battery power.

Method: `/usr/bin/python3 -I tools/bench.py`. Every output is checked against `tools/oracle.py` before timing. Times are whole-process wall time (startup, reading, parsing, aggregating), stdout discarded, file in the page cache, implementations run in alternating order. Each program runs its own code on one thread and streams the file in 64 KiB reads; Node's runtime may use extra threads for GC, JIT and file I/O. MB is 10^6 bytes. The larger corpus is the 20 MB file repeated 10 times. All input is synthetic.

### Headline

- `session-20mb.jsonl`. **Blood wins:** 3.89x faster than Node v20.19.4 (median time); 24.0x less peak memory than Node v20.19.4; 3.44x faster than Node v24.22.3 (median time); 30.0x less peak memory than Node v24.22.3. **Blood loses or ties:** no time or memory result here.
- `session-200mb.jsonl`. **Blood wins:** 3.08x faster than Node v20.19.4 (median time); 26.2x less peak memory than Node v20.19.4; 2.62x faster than Node v24.22.3 (median time); 33.3x less peak memory than Node v24.22.3. **Blood loses or ties:** no time or memory result here.
- **Blood also loses on:** shipped artifact size (434,899 bytes against 5,994; the Node runtime the bundle needs is not counted); lines of code (235 without tests against 215).

`session-20mb.jsonl`, 20,972,156 bytes, 30 runs each after 3 warm-up runs:

| Implementation | Median | Min | Max | Throughput | Peak memory |
|---|---|---|---|---|---|
| Blood (native) | 45.3 ms | 44.4 | 48.1 | 463 MB/s | 2.0 MB |
| Node v20.19.4 twin | 176.2 ms | 167.2 | 192.7 | 119 MB/s | 49.2 MB |
| Node v24.22.3 twin | 156.0 ms | 150.9 | 168.3 | 134 MB/s | 61.5 MB |

**Blood wins:** 3.89x faster than Node v20.19.4 (median time); 24.0x less peak memory than Node v20.19.4; 3.44x faster than Node v24.22.3 (median time); 30.0x less peak memory than Node v24.22.3. **Blood loses or ties:** no time or memory result here.

`session-200mb.jsonl`, 209,721,560 bytes, 30 runs each after 3 warm-up runs:

| Implementation | Median | Min | Max | Throughput | Peak memory |
|---|---|---|---|---|---|
| Blood (native) | 405.0 ms | 402.0 | 414.3 | 518 MB/s | 2.0 MB |
| Node v20.19.4 twin | 1247.4 ms | 1229.5 | 1300.8 | 168 MB/s | 53.8 MB |
| Node v24.22.3 twin | 1062.0 ms | 1036.2 | 1109.4 | 197 MB/s | 68.2 MB |

**Blood wins:** 3.08x faster than Node v20.19.4 (median time); 26.2x less peak memory than Node v20.19.4; 2.62x faster than Node v24.22.3 (median time); 33.3x less peak memory than Node v24.22.3. **Blood loses or ties:** no time or memory result here.

### Startup

Median on an empty file: Blood (native) 4.4 ms, Node v20.19.4 twin 37.6 ms, Node v24.22.3 twin 43.7 ms. This is part of every time above. **Blood wins:** 8.63x faster than Node v20.19.4 (median time); 22.6x less peak memory than Node v20.19.4; 10.03x faster than Node v24.22.3 (median time); 29.7x less peak memory than Node v24.22.3. **Blood loses or ties:** no time or memory result here.

### Size

| Artifact | Bytes | Also needed to run |
|---|---|---|
| `build/ledger` | 434,899 | nothing beyond system libraries |
| `twin/dist/analyze.mjs` | 5,994 | the Node runtime (installed separately, not counted) and `tools/pricing.json` |

The Blood binary has the rates compiled in; the twin reads them at run time.

### Developer experience

- Agent-written Blood: 354 lines (235 without tests), in 10 commits (`git rev-list --count 8073ea7..efa172b`).
- Node twin: 194 lines of TypeScript plus a 21-line type shim.
- Dead end in the Blood build: `std.json.Cursor.field` returns the first of two duplicate keys, Python keeps the last. The session found this by probing (commit da97ebb) and switched to `std.json.Doc.get`.
- The twin has its own trap: `JSON.parse` cannot tell `1.0` from `1`, so lines that may hold a non-integer are parsed a second time. It also splits on `\n` itself because `readline` breaks on U+2028.
- Turns-to-green and stuck-event counts were not recorded in the Task 2 notes, so they are not reported.
- Not a like-for-like DX test: the twin was written afterwards, with the oracle, the Blood solution and its hostile-input cases already available.

### Limits

- One machine, one synthetic corpus shape, only the Node versions named above. Other versions, line sizes and hardware can change the ranking.
- The twin loses precision on token values or totals above 2^53; the Blood build's limit is 2^63. Neither occurs in the fixtures.
