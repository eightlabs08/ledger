// `node tools/wasm_cli.mjs SESSION.jsonl`: the WASM build behind the native binary's interface,
// so that compare.py and hostile_check.py can run against it through LEDGER_CMD.
import { readFileSync } from "node:fs";

import { analyze, loadLedger } from "../web/bridge.js";

const module = await loadLedger(readFileSync(new URL("../web/ledger.wasm", import.meta.url)));
process.stdout.write(analyze(module, readFileSync(process.argv[2])).json);
