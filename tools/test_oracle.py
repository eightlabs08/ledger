"""Pins summary contract v1. Every later implementation must match oracle.py numerically.

Run: python3 -m pytest tools/test_oracle.py -v
All data here is synthetic.
"""
import json
from pathlib import Path

import pytest

import gen_sessions
import oracle

TOOLS = Path(__file__).resolve().parent
FIXTURES = TOOLS.parent / "fixtures"

# $/1M tokens. Source and access date are recorded in pricing.json.
PRICING = {
    "models": {
        "claude-opus-5-6": {"input_tokens": 4.0, "output_tokens": 20.0,
                            "cache_read_input_tokens": 0.20, "cache_creation_input_tokens": 5.0},
        "claude-sonnet-5-6": {"input_tokens": 2.0, "output_tokens": 10.0,
                              "cache_read_input_tokens": 0.10, "cache_creation_input_tokens": 2.5},
    }
}


def tokens(inp, out, read, create, **extra):
    return {"input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": read,
            "cache_creation_input_tokens": create, **extra}


def assistant(model, usage, *tools):
    content = [{"type": "text", "text": 'not a call: {"type":"tool_use","name":"Fake"}'}]
    content += [{"type": "tool_use", "id": f"t{i}", "name": n, "input": {}}
                for i, n in enumerate(tools)]
    return json.dumps({"type": "assistant",
                       "message": {"model": model, "content": content, "usage": usage}})


def write(tmp_path, lines):
    path = tmp_path / "s.jsonl"
    path.write_bytes(b"".join(
        (line if isinstance(line, bytes) else line.encode()) + b"\n" for line in lines))
    return path


def test_hand_built_session_matches_contract_exactly(tmp_path):
    path = write(tmp_path, [
        json.dumps({"type": "user", "message": {"role": "user", "content": "hi"}}),
        assistant("claude-opus-5-6", tokens(1000, 200, 5000, 400), "Read", "Bash"),
        json.dumps({"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t0", "content": "ok"}]}}),
        assistant("claude-sonnet-5-6",
                  {"input_tokens": 300, "output_tokens": 50, "cache_read_input_tokens": 1000},
                  "Read"),
        '{"type":"assistant","message":{"model":"claude-opus-5-6","usage":{"input_tokens":999999',
        "",
        assistant("claude-opus-5-6", {"input_tokens": 10, "output_tokens": 20}, "Edit"),
    ])

    result = oracle.summarize(path, PRICING)

    # opus:   1010*4 + 220*20 + 5000*0.2 + 400*5 = 11440 micro-dollars
    # sonnet:  300*2 +  50*10 + 1000*0.1 +   0   =  1200 micro-dollars
    assert result.pop("cost_usd") == pytest.approx(0.01264, abs=1e-6)
    assert result == {
        "lines": 5,
        "totals": tokens(1310, 270, 6000, 400),
        "by_model": {
            "claude-opus-5-6": tokens(1010, 220, 5000, 400, messages=2),
            "claude-sonnet-5-6": tokens(300, 50, 1000, 0, messages=1),
        },
        "by_tool": {"Read": 2, "Bash": 1, "Edit": 1},
    }


def test_unknown_model_is_listed_but_costs_nothing(tmp_path):
    path = write(tmp_path, [assistant("local-qwen", tokens(7, 8, 9, 10))])
    result = oracle.summarize(path, PRICING)
    assert result["by_model"] == {"local-qwen": tokens(7, 8, 9, 10, messages=1)}
    assert result["totals"] == tokens(7, 8, 9, 10)
    assert result["cost_usd"] == 0


def test_empty_file(tmp_path):
    result = oracle.summarize(write(tmp_path, []), PRICING)
    assert result == {"lines": 0, "totals": tokens(0, 0, 0, 0), "by_model": {},
                      "by_tool": {}, "cost_usd": 0}


def test_odd_but_parseable_and_unparseable_lines(tmp_path):
    path = write(tmp_path, [
        "   ",                                  # blank, not counted
        "[1, 2]",                               # valid JSON, counted, contributes nothing
        '{"message": "a string"}',              # counted
        '{"x": NaN}',                           # not valid JSON, skipped
        b'{"x": "\xff"}',                       # not valid UTF-8, skipped
        json.dumps({"message": {"usage": {"input_tokens": 5, "output_tokens": None}}}),
        json.dumps({"message": {"model": "claude-opus-5-6"}}),  # no usage, no message counted
    ])
    result = oracle.summarize(path, PRICING)
    assert result["lines"] == 4
    assert result["totals"] == tokens(5, 0, 0, 0)  # usage without a model still totals
    assert result["by_model"] == {}


def test_shipped_pricing_is_cited_and_matches_pinned_rates():
    pricing = json.loads((TOOLS / "pricing.json").read_text())
    assert pricing["_source"].startswith("https://platform.claude.com/")
    assert pricing["_accessed"]
    for model, rates in PRICING["models"].items():
        assert pricing["models"][model] == rates
    assert "claude-haiku-4-5-20251001" in pricing["models"]
    assert "local-qwen" not in pricing["models"]


def test_generator_is_deterministic_and_reaches_target(tmp_path):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    gen_sessions.generate(a, 50_000, seed=1)
    gen_sessions.generate(b, 50_000, seed=1)
    gen_sessions.generate(c, 50_000, seed=2)
    assert a.read_bytes() == b.read_bytes()
    assert a.read_bytes() != c.read_bytes()
    assert 50_000 <= a.stat().st_size < 60_000


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_generator_covers_every_contract_path(tmp_path, seed):
    path = tmp_path / "g.jsonl"
    gen_sessions.generate(path, 20_000, seed=seed)
    pricing = json.loads((TOOLS / "pricing.json").read_text())
    result = oracle.summarize(path, pricing)

    non_empty = [line for line in path.read_bytes().split(b"\n") if line.strip()]
    assert result["lines"] < len(non_empty)  # at least one malformed line
    assert set(result["by_model"]) == {"claude-opus-5-6", "claude-sonnet-5-6",
                                       "claude-haiku-4-5-20251001", "local-qwen"}
    assert sum(m["messages"] for m in result["by_model"].values()) < result["lines"]
    assert len(result["by_tool"]) >= 3
    assert "Fake" not in result["by_tool"]
    assert result["cost_usd"] > 0


def test_committed_sample_reproduces_from_seed_and_matches_golden(tmp_path):
    seeds = json.loads((FIXTURES / "seeds.json").read_text())["session-sample.jsonl"]
    again = tmp_path / "again.jsonl"
    gen_sessions.generate(again, seeds["target_bytes"], seeds["seed"])
    sample = FIXTURES / "session-sample.jsonl"
    assert again.read_bytes() == sample.read_bytes()

    pricing = json.loads((TOOLS / "pricing.json").read_text())
    golden = json.loads((FIXTURES / "golden-sample.json").read_text())
    result = oracle.summarize(sample, pricing)
    assert result.pop("cost_usd") == pytest.approx(golden.pop("cost_usd"), abs=1e-6)
    assert result == golden
