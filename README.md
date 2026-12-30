# Ledger

Ledger reads a Claude Code `.jsonl` session file and reports tokens, estimated cost, usage by model and calls by tool. It is written in [Blood](https://github.com/anomalyco/blood) and ships as a native binary and as a WebAssembly build that runs in your browser. In the browser your session file is processed on your device and never uploaded.

Claude Code built it live in Blood 0.0.25, a pre-alpha language, and on 2026-12-30 moved it to Blood 0.0.28 and fixed two bugs in a second recorded session. Blood is made by its own authors and is credited here as a reference only. Ledger is by Eight Labs.

## Privacy and data

- All development and testing used synthetic sessions from `tools/gen_sessions.py` and hand-made edge files. No real session data is in this repository.
- The tool reads only the file you give it. It does not search `~/.claude` or anywhere else.
- The browser page reads the file inside the tab. The only thing the page fetches is its own `ledger.wasm`, its content security policy blocks other origins, and the WASM module has no imports. In one headless Chrome run, no network request was made after the file was chosen.

## What the summary contains

Contract v2 is one JSON object. `tools/oracle.py` is the reference and every build has to match it, with integers exact and cost within 0.000001.

| Key | Meaning |
|---|---|
| `lines` | Count of valid lines |
| `totals` | `input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens` |
| `by_model` | The same four counts for each model, plus `messages` (distinct messages, not lines) |
| `by_tool` | Number of tool calls for each tool name, one per `tool_use` id |
| `cost_usd` | Estimated cost in US dollars |
| `unpriced_models` | Sorted names of models that have tokens but no rate, so their cost is missing from `cost_usd` |

A line counts when it is not blank, is valid UTF-8 and is strict JSON. Anything else is skipped.

Claude Code writes one line per content block and repeats the response's `message.usage` on each of them. Ledger counts usage once per `message.id`; if the repeats of one id ever differ, the last line wins. A usage line with no `message.id` counts on its own. `lines` stays per line.

Newer Claude Code versions also write `api-request-blob` lines that echo `tool_use` blocks already written on another line, with the same id. Ledger counts each `tool_use` id once per file, whatever the line type, so an echo adds nothing and a call is still counted if only an echo holds it. A block with no string id counts every time.

### Known limits

- Until 2026-12-30 every line was added up, so real logs were overcounted. On Ledger's own 12 build logs, 402 lines carried usage but only 161 message ids were distinct, and output tokens came to 551,594 instead of 210,176. Contract v2 fixed this.
- Until 2026-12-31 an echoed `tool_use` block was counted again. On one real session log `by_tool` came to 113 calls instead of 61.
- Rates are list prices per million tokens, taken from the [official pricing page](https://platform.claude.com/docs/en/about-claude/pricing) on 2026-12-30. They are stored in `tools/pricing.json`.
- Priced models are `claude-opus-5-6`, `claude-opus-5-5`, `claude-opus-4-8`, `claude-sonnet-5-6`, `claude-sonnet-5-5`, `claude-haiku-4-5-20251001` and `claude-haiku-4-5`. Any other model with tokens is named in `unpriced_models`, and the native binary prints a warning to standard error. That includes Claude Haiku 5.5, whose rate depends on prompt length.
- Cache writes use the 5 minute rate. One hour cache writes cost more, so they are under-estimated. Fast mode and US-only inference are not modelled either.
- A message whose last line has no model counts in `totals` but costs nothing and has no name to list.
- Keeping one entry per message id costs memory. Native peak memory on the 20 MB sample went from 2.0 MB to 3.7 MB. Keeping the `tool_use` ids as well takes it to 4.7 MB (benchmark of 2026-12-31).

## Get it

```sh
git clone https://github.com/eightlabs08/ledger
cd ledger
```

You need

- Blood 0.0.28. `native/package.blood` pins it; install it with `blood toolchain install 0.0.28` if you have another version
- Clang 16 or newer
- Node 20 or newer, for the Node twin and the WASM checks
- Python 3 with pytest, for the tests

The native build was tested on one machine, an Apple silicon Mac with Apple clang 21.

Blood's own README gives this install method. It fetches the latest release, which may be newer than 0.0.28. Read the script before you run it. After installing, `blood toolchain install 0.0.28` fetches the tested version alongside it.

```sh
curl -fsSLO https://github.com/anomalyco/blood/raw/HEAD/tools/install/install.sh
less install.sh
sh install.sh
```

## Build and run

Run these from the repository root.

<!-- release-test -->
```sh
export PATH="$HOME/.blood/bin:$PATH"
export BLOOD_CC=/usr/bin/clang   # needed only if the default compiler fails to link

(cd native && blood build -o ../build/ledger)
(cd twin && npm ci && npm run build)
```

Then point either build at a session file. The sample here is synthetic.

<!-- release-test -->
```sh
./build/ledger fixtures/session-sample.jsonl
node twin/dist/analyze.mjs fixtures/session-sample.jsonl
```

The summary goes to standard output and errors go to standard error. The native binary exits 0 on success, 1 if it cannot read the file and 2 on wrong usage.

## Run the tests

The 20 MB fixture is not stored in git, so generate it first.

<!-- release-test -->
```sh
python3 -I tools/gen_sessions.py fixtures/session-20mb.jsonl --bytes 20971520 --seed 20261228
(cd native && blood test --all-reaching && blood check && blood lint)
python3 -I compare.py
python3 -I tools/hostile_check.py
python3 -m pytest tools/
node tools/test_wasm.mjs
LEDGER_CMD="node tools/wasm_cli.mjs" python3 -I tools/hostile_check.py
```

## Browser tool

A built `web/ledger.wasm` is committed, so you can use the page without rebuilding anything.

```sh
python3 -I -m http.server -d web 8000
```

Open http://localhost:8000 and drop a `.jsonl` file on the page. Opening `index.html` directly as a file does not work.

### Rebuilding the WASM file

This step is optional. It needs a clang that can target wasm32 (Apple clang cannot) and a `wasm-ld` of the same LLVM major version or newer.

The committed file was built with the clang and `wasm-ld` 18.0.1 from Android NDK 27.0.12077973. We first tried `brew install lld`, and it failed on our machine while Homebrew was bootstrapping cmake, so that route is untested.

<!-- wasm-rebuild -->
```sh
tools/build_wasm.sh
```

With `BLOOD_WASM_LD` unset the script looks for an installed Android NDK. To use another toolchain, set both `BLOOD_WASM_LD` and `BLOOD_CC`. [BUILDING.md](BUILDING.md) has more detail.

## Benchmarks

These are our own measurements from 2026-12-31 on one Apple M3 Max, on mains power, with synthetic input, after the move to Blood 0.0.28 and all three fixes. Times are medians of 30 runs for the whole process (startup, reading, parsing and adding up), with the file already in the page cache. Every output was checked against the reference before timing. The Node twin does the same job in TypeScript. MB means one million bytes, and the larger file is the smaller one repeated 10 times, so under the current rules every message id and tool_use id in its last nine copies is a repeat. [BENCHMARKS.md](BENCHMARKS.md) has the minimum and maximum times, the method and the first measurement from 2026-12-28.

| Input | Build | Median time | Peak memory |
|---|---|---|---|
| 20 MB | Blood native | 46.8 ms | 4.7 MB |
| 20 MB | Node v20.19.4 twin | 183.6 ms | 58.4 MB |
| 20 MB | Node v24.22.3 twin | 168.9 ms | 71.9 MB |
| 200 MB | Blood native | 427.2 ms | 4.7 MB |
| 200 MB | Node v20.19.4 twin | 1340.9 ms | 94.5 MB |
| 200 MB | Node v24.22.3 twin | 1171.0 ms | 138.2 MB |

| Blood native compared with | 20 MB | 200 MB |
|---|---|---|
| Node v20.19.4 | 3.92x faster | 3.14x faster |
| Node v24.22.3 | 3.61x faster | 2.74x faster |

On 2026-12-30, on battery and before the `by_tool` fix, the same benchmark gave 48.1 ms and 3.7 MB for Blood on the 20 MB file and the same 3.61x against Node v24.22.3; BENCHMARKS.md has both runs side by side. On 2026-12-28, on Blood 0.0.25 before any fix, it gave 45.3 ms and 2.0 MB, and 3.44x faster than Node v24.22.3. The runs were on different days with different code, so small differences between them are not meaningful.

### Where Blood loses

- The shipped artifact is bigger, 450,947 bytes against 7,677 for the twin's script. The Node runtime that script needs is not counted.
- It takes more code, 416 lines without tests against 256 for the twin (235 lines of TypeScript and a 21 line type shim).

The developer experience comparison is not like for like. The twin was written afterwards, with the reference, the Blood solution and its hard cases already in hand.

### WASM

On the 20 MB file the WASM build (281,949 bytes) took a median of 66.1 ms inside Node v20.19.4 and 62.9 ms inside Node v24.22.3 (2026-12-31, mains power, Blood 0.0.28). That timing covers the analysis only, with the module compiled and the file already read, so do not compare it with the table above. Timed as a whole process on 2026-12-28 (Blood 0.0.25) it took 117.6 ms on Node v20.19.4, against 44.9 ms for the native binary in the same run. WASM is slower than native and uses more memory, because it holds the whole file while native streams it. One headless Chrome 159 run of the 0.0.25 build showed 66 ms. Browser file size limits were not measured.

## How it was built

The git history is kept whole, dead ends included. Read it with `git log --reverse`. The author name on every commit was set to Eight Labs once before publishing, which changed the commit IDs; the content and order of the commits did not change.

Commits from 2026-12-30 call the intermediate steps of contract v2 "v2" and "v3".

The target came first. A synthetic data generator, a Python reference and a failing acceptance test were written before any Blood code, and Claude Code then built the analyzer against them.

| Commit | What happened |
|---|---|
| `771aab8` | Synthetic session generator and the contract v1 reference |
| `cb340b5` | Acceptance test and edge files, failing because no binary existed yet |
| `a40c4f7` | Blood project scaffolded with `blood new` |
| `0f3d156` | Dead end found. `std.json` `Cursor` returns the first of two duplicate keys, the reference keeps the last |
| `4cbd23f` | Probe shows `std.json.Doc` keeps the last key, so the build switched to it |
| `501da42` | Nesting depth probe, the default cap of 128 raised to 100000 |
| `80dccba` | Failing Blood tests for the contract rules |
| `9ba53e7` | Blood analyzer passes all six acceptance files |
| `621bc66` | Hostile input comparison with the reference, and clearer file errors |
| `43a1778` | Node twin |
| `1ac898f` | First benchmark against the twin |
| `1fb262d` | Fix for the twin, which crashed on very long lines holding decimal numbers |
| `017e352` | Benchmark redone to name both Node versions and state where Blood loses |
| `8fccc09` | Failing WASM test |
| `7465373` | WASM build and browser page |
| `fe920b4` | Second session, 2026-12-30. Package pinned to Blood 0.0.28; every check passed with no code change |
| `8e54e17` | WASM rebuilt on 0.0.28. The first try in the session timed out probing the compiler; the retry worked |
| `4763267` | Failing tests for counting usage once per message id (red) |
| `6f85cb1` | Blood analyzer counts usage once per message id |
| `43f1a9f` | Node twin does the same |
| `3e845a5` | WASM rebuilt for contract v2 |
| `21d48e0` | Browser page note corrected |
| `fde548e` | Failing tests for the new rates and `unpriced_models` (red) |
| `0c81dc4` | Blood analyzer prices Opus 4.8, Opus 5.5 and Sonnet 5.5 and names unpriced models |
| `74eb409` | Node twin does the same |
| `9433c89` | WASM rebuilt for contract v2 |
| `ae6f52d` | Browser page names models it has no rate for |
| `519f852` | Benchmark script cites the published commit IDs |
| `849baab` | Benchmarks and build notes for 0.0.28 |
| `add5006` | README for 0.0.28 and the second session's commits |
| `acc96e9` | Third session, 2026-12-31. Failing tests for counting each `tool_use` id once, because newer logs echo tool calls on `api-request-blob` lines (red) |
| `207aa40` | Blood analyzer counts each `tool_use` id once |
| `f18f620` | Node twin does the same |
| `3fb843b` | WASM rebuilt with the `by_tool` fix |
| `73f77d9` | README and build notes for the `by_tool` fix |
| `a3cc998` | The current contract renamed from v3 to v2, since no v2 was ever released |

## Where Ledger differs from the reference

None of these occur in the synthetic files.

- Message ids, or `tool_use` ids, that differ only in invalid UTF-16 surrogate escapes are merged into one id.
- A token value outside the signed 64 bit range counts as zero.
- Totals past that range stop the program with an overflow trap.
- A lone UTF-16 surrogate escape in a model or tool name becomes a replacement character.
- A line with an integer over 4300 digits is counted, while the reference skips it.
- A line nested deeper than 100000 levels is skipped.
- A file crafted to collide hashes in model or tool names could make a run slow.
- The Node twin loses precision above 2^53 on token values and totals.

## License

MIT, copyright 2026 Eight Labs. See [LICENSE](LICENSE).
