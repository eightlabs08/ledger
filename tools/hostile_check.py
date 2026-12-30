"""Differential check: ./build/ledger against tools/oracle.py on hostile input.

Scratch files go in build/. Cases in KNOWN diverge on purpose (see BUILDING.md).

Usage: python3 -I tools/hostile_check.py
LEDGER_CMD="node tools/wasm_cli.mjs" checks the WASM build instead.
"""
import json, os, shlex, subprocess, sys, pathlib
root = pathlib.Path(__file__).resolve().parent.parent
command = shlex.split(os.environ.get("LEDGER_CMD", str(root / "build" / "ledger")))
sys.path.insert(0, str(root / "tools"))
import oracle
from importlib import util
spec = util.spec_from_file_location("compare", root / "compare.py"); cmp = util.module_from_spec(spec); spec.loader.exec_module(cmp)
u = b'{"message":{"model":"claude-opus-5-6","usage":{"input_tokens":%s}}}'
def r(i, model, n): return b'{"message":{"id":%s,"model":"%s","usage":{"input_tokens":%s}}}' % (i, model, n)
def m(model): return json.dumps({"message":{"model":model,"usage":{"input_tokens":1},"content":[{"type":"tool_use","name":model}]}}).encode()
cases = {
 "bom": b"\xef\xbb\xbf{}\n{}", "crlf": b"{}\r\n\r\n{}\r\n", "bad_utf8": b'{"a":"\x80"}\n{}', "formfeed": b"\x0c\n\x0b{}\n{}\x0c\n{}",
 "nul": b"{}\x00\n\x00\n{}", "nan": b'{"a":NaN}\n{"a":-Infinity}\n{"a":1e999}',
 "numbers": b"\n".join(u % v for v in [b"-0", b"-5", b"1E3", b"1.0", b"007", b"null", b"[1]", b"{}", b"9223372036854775807" ]),
 "deep": b"[" * 500 + b"]" * 500, "unicode": m("caf\u00e9 \u65e5\u672c \"q\" \\ \n \t \x01 \U0001F600") + b"\n" + m(""),
 "shapes": b'{"message":[]}\n{"message":{"usage":[],"content":{}}}\n[{"message":{}}]\nnull\n"s"\n{"message":{"content":[null,[],{"type":["tool_use"],"name":"x"}]}}',
 "dup": b'{"message":{"usage":{"input_tokens":1}},"message":{"model":"z","usage":{"input_tokens":2}}}',
 "cr_only": b"{}\r{}", "no_trailing": b"{}\n{}", "only_newlines": b"\n\n\n",
 "huge_line": b'{"a":"' + b"x" * 3_000_000 + b'"}\n' + u % b"1",
 "repeated_ids": b"\n".join([r(b'"msg_a"', b"claude-sonnet-5-6", b"9"), r(b'""', b"a", b"2"), r(b'"m\\u0073g_a"', b"claude-opus-5-6", b"4.0"), r(b'""', b"b", b"5"), r(b"1", b"b", b"1"), r(b"1", b"b", b"1")]),
 "dup_id_key": b'{"message":{"id":"x","id":"y","usage":{"input_tokens":1}}}\n{"message":{"id":"y","usage":{"input_tokens":2}}}',
 "many_ids": b"\n".join(r(b'"msg_%d"' % (i % 5000), b"claude-opus-5-6" if i % 3 else b"claude-sonnet-5-6", b"%d" % i) for i in range(20000)),
 "repeated_tool_ids": b"\n".join(json.dumps({"type": k, "message": {"content": [{"type": "tool_use", "name": "n%d" % (i % 7), "id": "toolu_%d" % (i % 5000)}, {"type": "tool_use", "name": "bare", "id": i}, {"type": "tool_use", "name": "nul", "id": "a\x00"}, {"type": "tool_use", "name": "nul", "id": "a"}]}}).encode() for k in ("assistant", "api-request-blob") for i in range(6000)),
 "unpriced_order": b"\n".join(m(x) for x in ["\U0001F600", "\uFF21", "ab", "a", "B", "a\x00", ""]),
 "bigint_tok": u % b"99999999999999999999",
 "lone_surrogate_model": b'{"message":{"model":"\\ud800","usage":{}}}',
}
KNOWN = {"bigint_tok", "lone_surrogate_model"}
(root / "build").mkdir(exist_ok=True)
unexpected = 0
for name, data in cases.items():
    p = root / "build" / f"d-{name}.jsonl"; p.write_bytes(data)
    exp = oracle.summarize(str(p), cmp.PRICING)
    try:
        r = subprocess.run(command + [str(p)], capture_output=True, timeout=60)
        if r.returncode:
            probs = [f"  exit {r.returncode}: {r.stderr[:300]!r}"]
        else:
            probs = cmp.diff(exp, json.loads(r.stdout.decode("utf-8")))
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        probs = [f"  {type(e).__name__}: {e}"]
    status = "ok   " if not probs else "known" if name in KNOWN else "FAIL "
    unexpected += status == "FAIL "
    print(status, name)
    if status == "FAIL ":
        print(*probs, sep="\n")
print(f"{unexpected} unexpected divergence(s) in {len(cases)} cases")
sys.exit(1 if unexpected else 0)
