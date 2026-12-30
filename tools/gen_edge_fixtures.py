"""Write the edge-case fixtures that compare.py checks the Blood binary against.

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


def _block(message_id, model, usage, tool=None):
    """One content block of a response, as Claude Code logs it: its own line, shared usage."""
    block = ({"type": "tool_use", "name": tool, "input": {}} if tool
             else {"type": "text", "text": "ok"})
    message = {"usage": usage, "content": [block]}
    if message_id is not None:
        message["id"] = message_id
    if model is not None:
        message["model"] = model
    return _line({"type": "assistant", "message": message}) + "\n"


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

    opus, sonnet = "claude-opus-5-6", "claude-sonnet-5-6"
    one, two = _usage(1000, 200, 5000, 400), _usage(300, 50, 1000, 0)

    # 6. One response over three lines with identical usage: counted once.
    write("edge-dup-identical.jsonl", [
        _block("msg_a", opus, one),
        _block("msg_a", opus, one, tool="Read"),
        _block("msg_a", opus, one, tool="Bash"),
    ])

    # 7. Repeats that differ: the last line wins, usage and model. msg_a moves from
    #    sonnet to opus, so sonnet keeps no message and must not be listed.
    write("edge-dup-differs.jsonl", [
        _block("msg_a", sonnet, _usage(9000, 9000, 9000, 9000)),
        _block("msg_a", opus, _usage(10, 20, 30, 40)),
        _block("msg_b", opus, _usage(1, 500, 0, 0)),
        _block("msg_b", opus, _usage(1, 7, 0, 0)),
    ])

    # 8. Two responses interleaved, as parallel subagents write them.
    write("edge-dup-interleaved.jsonl", [
        _block("msg_a", opus, one),
        _block("msg_b", sonnet, two, tool="Grep"),
        _block("msg_a", opus, one, tool="Read"),
        _block("msg_b", sonnet, two, tool="Grep"),
        _block("msg_a", opus, one, tool="Edit"),
    ])

    # 9. A repeat without a model. The last line wins: msg_a ends with no model (totals
    #    only), msg_b gains one.
    write("edge-dup-no-model.jsonl", [
        _block("msg_a", opus, one),
        _block("msg_a", None, one, tool="Read"),
        _block("msg_b", None, two),
        _block("msg_b", sonnet, two, tool="Bash"),
    ])

    # 10. No usable id (absent, or not a string): every line counts on its own.
    write("edge-dup-no-id.jsonl", [
        _block(None, opus, one),
        _block(None, opus, one),
        _block(7, opus, one),
        _block(7, opus, one),
        _block("msg_a", opus, one),
        _block("msg_a", opus, one),
    ])

    # 11. Priced and unpriced models. unpriced_models must hold claude-haiku-5-5,
    #     mystery-model and zeta-model, sorted. "<synthetic>" has no tokens, and
    #     "retired-model" loses its only message to a later line, so neither is listed.
    write("edge-unpriced.jsonl", [
        _block("u1", "zeta-model", _usage(1, 2, 3, 4)),
        _block("u2", "claude-opus-4-8", _usage(1000, 1000, 1000, 1000)),
        _block("u3", "claude-opus-5-5", _usage(1000, 1000, 1000, 1000)),
        _block("u4", "claude-sonnet-5-5", _usage(1000, 1000, 1000, 1000)),
        _block("u5", "mystery-model", _usage(0, 0, 9, 0)),
        _block("u6", "<synthetic>", _usage(0, 0, 0, 0)),
        _block("u7", "retired-model", _usage(5, 5, 5, 5)),
        _block("u7", "claude-opus-5-6", _usage(5, 5, 5, 5)),
        _block("u8", "claude-haiku-5-5", _usage(10, 10, 0, 0)),
    ])

    for p in sorted(FIX.glob("edge-*.jsonl")):
        print(f"{p.name}: {p.stat().st_size} bytes")


if __name__ == "__main__":
    main()
