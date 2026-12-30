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


def _call(name=None, tool_id=None, kind="tool_use"):
    """A content block. A None name or id is left out."""
    block = {"type": kind, "input": {}}
    if name is not None:
        block["name"] = name
    if tool_id is not None:
        block["id"] = tool_id
    return block


def _with_content(kind, content, message_id=None, usage=None):
    message = {"role": "assistant", "content": content}
    if message_id is not None:
        message.update(id=message_id, model="claude-opus-5-6", usage=usage)
    return _line({"type": kind, "message": message}) + "\n"


def _blob(*content):
    """A line newer Claude Code versions write: it echoes blocks of the request, without usage."""
    return _with_content("api-request-blob", list(content))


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

    # 12. api-request-blob lines echo tool_use blocks, with the same id. toolu_early is
    #     echoed before its assistant line, toolu_read twice, and toolu_only appears on
    #     blob lines alone. Each id is one call: Bash 1, Grep 1, Read 2, Write 1.
    read, bash = _call("Read", "toolu_read"), _call("Bash", "toolu_bash")
    early, only = _call("Write", "toolu_early"), _call("Grep", "toolu_only")
    write("edge-tool-echo.jsonl", [
        _blob(early),
        _with_content("assistant", [_call(kind="text")], "msg_a", one),
        _with_content("assistant", [read], "msg_a", one),
        _with_content("assistant", [bash], "msg_a", one),
        _blob({"type": "text", "text": "ok"}, read, bash),
        _with_content("assistant", [early], "msg_b", two),
        _blob(read, early),
        _with_content("assistant", [_call("Read", "toolu_read_2")], "msg_b", two),
        _blob(only),
        _blob(only),
    ])

    # 13. Which blocks are the same call. No string id: every block counts (Read 2,
    #     Bash 2). One id, one call: "" (Edit), twice in one line (Grep), written with an
    #     escape (Glob), after a block with no name (Write) or a text block (Agent). The
    #     first named block gives the name (Task, not Skill). Tool ids are not message
    #     ids (WebFetch). Any line type may echo (Monitor).
    twice = _call("Grep", "toolu_twice")
    write("edge-tool-id.jsonl", [
        _with_content("assistant", [_call("Read")]),
        _with_content("assistant", [_call("Read")]),
        _with_content("assistant", [_call("Bash", 7)]),
        _with_content("assistant", [_call("Bash", 7)]),
        _with_content("assistant", [_call("Edit", "")]),
        _blob(_call("Edit", "")),
        _with_content("assistant", [twice, twice]),
        _with_content("assistant", [_call("Glob", "toolu_A")]),
        _blob(_call("Glob", "toolu_A")).replace("toolu_A", "toolu_\\u0041"),
        _with_content("assistant", [_call(tool_id="toolu_late_name")]),
        _with_content("assistant", [_call("Write", "toolu_late_name")]),
        _with_content("assistant", [_call(tool_id="toolu_text", kind="text")]),
        _with_content("assistant", [_call("Agent", "toolu_text")]),
        _with_content("assistant", [_call("Task", "toolu_renamed")]),
        _blob(_call("Skill", "toolu_renamed")),
        _with_content("assistant", [_call("WebFetch", "msg_a")], "msg_a", one),
        _with_content("assistant", [_call("Monitor", "toolu_future")]),
        _with_content("some-later-line-type", [_call("Monitor", "toolu_future")]),
    ])

    for p in sorted(FIX.glob("edge-*.jsonl")):
        print(f"{p.name}: {p.stat().st_size} bytes")


if __name__ == "__main__":
    main()
