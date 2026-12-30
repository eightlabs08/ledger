# Ledger

Ledger reads a Claude Code `.jsonl` session file and reports tokens, estimated cost, usage by model and calls by tool. It is written in [Blood](https://github.com/anomalyco/blood) and ships as a native binary and as a WebAssembly build that runs in your browser. In the browser your session file is processed on your device and never uploaded.

Claude Code built it live in Blood 0.0.25, a pre-alpha language. Blood is made by its own authors and is credited here as a reference only. Ledger is by Eight Labs.

## Privacy and data

- All development and testing used synthetic sessions from `tools/gen_sessions.py` and hand-made edge files. No real session data is in this repository.
- The tool reads only the file you give it. It does not search `~/.claude` or anywhere else.
- The browser page reads the file inside the tab. The only thing the page fetches is its own `ledger.wasm`, its content security policy blocks other origins, and the WASM module has no imports. In one headless Chrome run, no network request was made after the file was chosen.

## What the summary contains

Contract v1 is one JSON object. `tools/oracle.py` is the reference and every build has to match it, with integers exact and cost within 0.000001.

| Key | Meaning |
|---|---|
| `lines` | Count of valid lines |
| `totals` | `input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens` |
| `by_model` | The same four counts for each model, plus `messages` |
| `by_tool` | Number of `tool_use` calls for each tool name |
| `cost_usd` | Estimated cost in US dollars |

A line counts when it is not blank, is valid UTF-8 and is strict JSON. Anything else is skipped.

### Known limits

- Every line is added up. A real log that repeats one message (same `message.id`) is counted more than once, so totals and cost can be too high. Removing repeats is future work.
- Rates are list prices per million tokens, taken from the [official pricing page](https://platform.claude.com/docs/en/about-claude/pricing) on 2026-12-28. They are stored in `tools/pricing.json`.
- Priced models are `claude-opus-5-6`, `claude-sonnet-5-6`, `claude-haiku-4-5-20251001` and `claude-haiku-4-5`. Every other model counts its tokens but costs zero. That includes Claude Haiku 5.5, whose rate depends on prompt length.
- Cache writes use the 5 minute rate. One hour cache writes cost more, so they are under-estimated.

## Get it

```sh
git clone https://github.com/eightlabs08/ledger
cd ledger
```

You need

- Blood 0.0.25, the only version tested
- Clang 16 or newer
- Node 20 or newer, for the Node twin and the WASM checks
- Python 3 with pytest, for the tests

The native build was tested on one machine, an Apple silicon Mac with Apple clang 21.

Blood's own README gives this install method. It fetches the latest release, which may be newer than 0.0.25. Read the script before you run it.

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

These are our own measurements from 2026-12-28 on one Apple M3 Max, on battery power, with synthetic input. Times are medians of 30 runs for the whole process (startup, reading, parsing and adding up), with the file already in the page cache. Every output was checked against the reference before timing. The Node twin does the same job in TypeScript. MB means one million bytes, and the larger file is the smaller one repeated 10 times. [BENCHMARKS.md](BENCHMARKS.md) has the minimum and maximum times and the method.

| Input | Build | Median time | Peak memory |
|---|---|---|---|
| 20 MB | Blood native | 45.3 ms | 2.0 MB |
| 20 MB | Node v20.19.4 twin | 176.2 ms | 49.2 MB |
| 20 MB | Node v24.22.3 twin | 156.0 ms | 61.5 MB |
| 200 MB | Blood native | 405.0 ms | 2.0 MB |
| 200 MB | Node v20.19.4 twin | 1247.4 ms | 53.8 MB |
| 200 MB | Node v24.22.3 twin | 1062.0 ms | 68.2 MB |

| Blood native compared with | 20 MB | 200 MB |
|---|---|---|
| Node v20.19.4 | 3.89x faster | 3.08x faster |
| Node v24.22.3 | 3.44x faster | 2.62x faster |

### Where Blood loses

- The shipped artifact is bigger, 434,899 bytes against 5,994 for the twin's script. The Node runtime that script needs is not counted.
- It took more code, about 235 lines without tests against 215 for the twin.

The developer experience comparison is not like for like. The twin was written afterwards, with the reference, the Blood solution and its hard cases already in hand.

### WASM

On the 20 MB file the WASM build took a median of 61.7 ms inside Node v20.19.4 and 58.3 ms inside Node v24.22.3. That timing covers the analysis only, with the module compiled and the file already read, so do not compare it with the table above. Timed as a whole process it took 117.6 ms on Node v20.19.4, against 44.9 ms for the native binary in the same run. WASM is slower than native and uses more memory, because it holds the whole file while native streams it. One headless Chrome 159 run showed 66 ms. Browser file size limits were not measured.

## How it was built

The git history is kept whole, dead ends included. Read it with `git log --reverse`. The author name on every commit was set to Eight Labs once before publishing, which changed the commit IDs; the content and order of the commits did not change.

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

## Where Ledger differs from the reference

None of these occur in the synthetic files.

- A token value outside the signed 64 bit range counts as zero.
- Totals past that range stop the program with an overflow trap.
- A lone UTF-16 surrogate escape in a model or tool name becomes a replacement character.
- A line with an integer over 4300 digits is counted, while the reference skips it.
- A line nested deeper than 100000 levels is skipped.
- A file crafted to collide hashes in model or tool names could make a run slow.
- The Node twin loses precision above 2^53 on token values and totals.

## License

MIT, copyright 2026 Eight Labs. See [LICENSE](LICENSE).
