# Building the Ledger analyzer (Blood)

Needs Blood 0.0.25 and Clang 16+. Tested on macOS (Apple silicon) with Apple clang.

```sh
export PATH="$HOME/.blood/bin:$PATH"
export BLOOD_CC=/usr/bin/clang   # only if the default compiler fails to link

(cd native && blood build -o ../build/ledger)   # release build, the default
./build/ledger path/to/session.jsonl
```

The summary JSON goes to stdout, errors to stderr. Exit status: 0 ok, 1 cannot read
the file, 2 wrong usage. No wrapper script is involved: `./build/ledger` is the binary.

## Node twin

Same contract, same output. Needs Node 20+; `typescript` is its only dependency.

```sh
(cd twin && npm ci && npm run build)
node twin/dist/analyze.mjs path/to/session.jsonl

python3 -I compare.py                     # checks Blood and the twin
python3 -m pytest tools/                  # needs both built
/usr/bin/python3 -I tools/bench.py        # Node on PATH and Node 24; rewrites BENCHMARKS.md section
```

The twin loses precision above 2^53 on token values and totals.

## Browser build (WASM)

```sh
tools/build_wasm.sh                         # writes web/ledger.wasm
node tools/test_wasm.mjs                    # needs ./build/ledger and the 20 MB fixture
node tools/test_wasm.mjs --limit            # also finds the largest input (uses several GB)
LEDGER_CMD="node tools/wasm_cli.mjs" python3 -I tools/hostile_check.py
python3 -I -m http.server -d web 8000       # then open http://localhost:8000
```

The page has to be served over HTTP; opening `index.html` as a file does not work.

The build needs a clang with the wasm32 target (Apple clang has none) and a `wasm-ld` of the
same LLVM major version or newer. Set `BLOOD_WASM_LD` and `BLOOD_CC` to choose them. With
`BLOOD_WASM_LD` unset, the script uses an installed Android NDK (tested: NDK 27.0.12077973, LLVM 18.0.1).
LLVM 21 clang with that older `wasm-ld` fails to link.

## Test

```sh
(cd native && blood test --all-reaching && blood check && blood lint)

# Acceptance: the 20 MB fixture is git-ignored, so generate it first.
python3 -I tools/gen_sessions.py fixtures/session-20mb.jsonl --bytes 20971520 --seed 20261228
python3 -I compare.py
python3 -I tools/hostile_check.py
```

## Layout

- `native/main.blood`: arguments, chunked file reading, output.
- `native/wasm.blood`: the WASM export, over the same rules.
- `web/`: the page, `bridge.js` and the built `ledger.wasm`.
- `native/summary.blood`: the contract v1 rules, shared by both builds.
- `native/pricing.blood`: rates copied from `tools/pricing.json`. A test fails if they differ.
- `twin/analyze.ts`: the Node twin. It reads `tools/pricing.json` at run time.

## Why `std.json.Doc` rather than `std.json.Cursor`

`Cursor.field` returns the first of two duplicate keys; the reference (Python) keeps the
last. `Doc.get` keeps the last, so each line is parsed into one reused `Doc`. The depth
limit is raised from 128 to 100000 so that deep but valid lines are still counted.

## Known differences from `tools/oracle.py`

None of these occur in the synthetic fixtures.

- A token value outside the signed 64-bit range counts 0 (Python keeps the big integer).
- Totals past the signed 64-bit range stop the program with an overflow trap.
- A lone UTF-16 surrogate escape (`"\ud800"`) in a model or tool name becomes U+FFFD.
- Integers over 4300 digits: Python skips the line, this counts it.
- Nesting deeper than 100000 skips the line.
- Model and tool names are keys in Blood's unseeded `Map`, so a file crafted to collide
  hashes could make a run slow.
