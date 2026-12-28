"""Write the five edge-case fixtures that compare.py checks the Blood binary against.

Deterministic: rerunning produces byte-identical files. The oracle (tools/oracle.py)
defines the correct summary for each; compare.py computes it live, so no golden files
are needed here.

Usage: python3 -I tools/gen_edge_fixtures.py
"""
import json
from pathlib import Path

FIX = Path(__file__).resolve().parent.parent / "fixtures"


def _line(obj):
    return json.dumps(obj, sort_keys=True)


def _assistant(model, usage, tools=()):
    content = [{"type": "text", "text": "ok"}]
    for name in tools:
        content.append({"type": "tool_use", "name": name, "input": {}})
    return {"type": "assistant", "message": {"model": model, "usage": usage, "content": content}}


def _usage(i, o, cr, cc):
    return {"input_tokens": i, "output_tokens": o,
            "cache_read_input_tokens": cr, "cache_creation_input_tokens": cc}


def write(name, lines):
    path = FIX / name
    path.write_bytes(("".join(lines)).encode("utf-8"))
    return path


def main():
    FIX.mkdir(exist_ok=True)

    # 1. Empty file: no bytes at all.
    write("edge-empty.jsonl", [])

    # 2. All lines malformed/truncated: nothing parses, lines must be 0.
    write("edge-all-malformed.jsonl", [
        '{"type":"assistant","message":{"model":"claude-opus-5-6","usage"\n',   # truncated
        "not json at all\n",
        '{"unterminated": "string\n',
        '{"a":1,}\n',                                                            # trailing comma
        '\x80\x81 invalid utf8 bytes as text\n'.encode("latin-1").decode("latin-1") + "\n",
    ])

    # 3. Only lines without message.usage: valid JSON, zero tokens, zero cost.
    write("edge-no-usage.jsonl", [
        _line({"type": "user", "message": {"role": "user", "content": "hi"}}) + "\n",
        _line({"type": "user", "message": {"role": "user",
               "content": [{"type": "tool_result", "content": "done"}]}}) + "\n",
        _line({"type": "system", "subtype": "init"}) + "\n",
        _line({"type": "summary", "summary": "a recap"}) + "\n",
    ])

    # 4. Unknown models: tokens counted in by_model, but cost 0 (not in pricing.json).
    write("edge-unknown-model.jsonl", [
        _line(_assistant("local-qwen-2.5", _usage(100, 200, 10, 5))) + "\n",
        _line(_assistant("mystery-model-x", _usage(7, 3, 0, 0))) + "\n",
        _line(_assistant("local-qwen-2.5", _usage(50, 60, 1, 2), tools=("Bash",))) + "\n",
    ])

    # 5. Multiple tool_use blocks in one assistant message: each counted once.
    write("edge-multi-tooluse.jsonl", [
        _line(_assistant("claude-opus-5-6", _usage(10, 20, 0, 0),
              tools=("Read", "Read", "Bash", "Edit"))) + "\n",
        _line(_assistant("claude-sonnet-5-6", _usage(5, 5, 0, 0),
              tools=("Grep", "Read"))) + "\n",
    ])

    for p in sorted(FIX.glob("edge-*.jsonl")):
        print(f"{p.name}: {p.stat().st_size} bytes")


if __name__ == "__main__":
    main()
