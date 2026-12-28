"""Deterministic synthetic Claude Code style .jsonl sessions. No real data.

The same (target_bytes, seed) always produces the same bytes. Model IDs are the
real ones listed in pricing.json plus one unknown local model that must cost 0.

Usage: python3 -I tools/gen_sessions.py OUT.jsonl --bytes N --seed S
"""
import argparse
import json
import random

MODELS = ("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-4-5-20251001", "local-qwen")
MODEL_WEIGHTS = (45, 35, 15, 5)
TOOLS = ("Read", "Edit", "Bash", "Grep", "Write", "Glob", "Agent", "mcp__docs__search")
WORDS = ("parse", "token", "ledger", "cache", "stream", "build", "test", "fix",
         "café", "naïve", "→", "日本", '"quoted"', "back\\slash", "line\nbreak",
         "{brace}", "[bracket]", '"usage":{"input_tokens":1}',
         '{"type":"tool_use","name":"Fake"}')


def _text(rng, low, high):
    return " ".join(rng.choice(WORDS) for _ in range(rng.randint(low, high)))


def _encode(record):
    return json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _envelope(rng, index, kind, message):
    return {"type": kind, "uuid": f"{rng.getrandbits(64):016x}", "sessionId": "synthetic",
            "timestamp": f"2026-01-01T{index // 3600 % 24:02}:{index // 60 % 60:02}:{index % 60:02}Z",
            "message": message}


def _usage(rng):
    usage = {"input_tokens": rng.randint(1, 4000), "output_tokens": rng.randint(1, 2000),
             "cache_read_input_tokens": rng.randint(0, 150_000),
             "cache_creation_input_tokens": rng.randint(0, 8000)}
    # Some lines omit a field; a missing field counts as 0.
    if rng.random() < 0.15:
        del usage[rng.choice(sorted(usage))]
    return usage


def _assistant(rng, index, model=None, tool_count=None):
    if tool_count is None:
        tool_count = rng.choices((0, 1, 2, 3), (35, 45, 15, 5))[0]
    content = [{"type": "text", "text": _text(rng, 5, 60)}]
    content += [{"type": "tool_use", "id": f"toolu_{index}_{i}", "name": rng.choice(TOOLS),
                 "input": {"command": _text(rng, 2, 12)}} for i in range(tool_count)]
    return _encode(_envelope(rng, index, "assistant", {
        "id": f"msg_{index}", "role": "assistant",
        "model": model or rng.choices(MODELS, MODEL_WEIGHTS)[0],
        "content": content, "usage": _usage(rng)}))


def _user(rng, index):
    return _encode(_envelope(rng, index, "user",
                             {"role": "user", "content": _text(rng, 3, 40)}))


def _tool_result(rng, index):
    return _encode(_envelope(rng, index, "user", {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": f"toolu_{index - 1}_0",
         "content": _text(rng, 20, 200)}]}))


def _system(rng, index):
    return _encode({"type": "system", "subtype": "note", "content": _text(rng, 3, 15)})


def _truncated(rng, index):
    """A record cut off mid write. The closing brace is always lost."""
    whole = _assistant(rng, index)
    cut = whole[:rng.randint(1, len(whole) - 1)]
    return cut.decode("utf-8", errors="ignore").encode("utf-8")


def _lines(rng):
    """Endless stream. The opening lines guarantee every contract path appears."""
    yield _user(rng, 0)
    for index, model in enumerate(MODELS, start=1):
        yield _assistant(rng, index, model=model, tool_count=3)
    yield _tool_result(rng, 5)
    yield _system(rng, 6)
    yield _truncated(rng, 7)
    yield b""

    makers = (_assistant, _user, _tool_result, _system, _truncated)
    weights = (50, 14, 32, 3.5, 0.5)
    index = 8
    while True:
        yield rng.choices(makers, weights)[0](rng, index)
        index += 1


def generate(path, target_bytes, seed):
    """Write whole lines to path until it holds at least target_bytes."""
    written = 0
    with open(path, "wb") as handle:
        for line in _lines(random.Random(seed)):
            written += handle.write(line + b"\n")
            if written >= target_bytes:
                break


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out")
    parser.add_argument("--bytes", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    generate(args.out, args.bytes, args.seed)


if __name__ == "__main__":
    main()
