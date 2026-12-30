"""Pins summary contract v3. Every later implementation must match oracle.py numerically.

Run: python3 -m pytest tools/test_oracle.py -v
All data here is synthetic.
"""
import itertools
import json
from pathlib import Path

import pytest

import compare_loader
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
        "claude-opus-5-5": {"input_tokens": 4.0, "output_tokens": 20.0,
                            "cache_read_input_tokens": 0.20, "cache_creation_input_tokens": 5.0},
        "claude-opus-4-8": {"input_tokens": 5.0, "output_tokens": 25.0,
                            "cache_read_input_tokens": 0.50, "cache_creation_input_tokens": 6.25},
        "claude-sonnet-5-5": {"input_tokens": 2.0, "output_tokens": 10.0,
                              "cache_read_input_tokens": 0.10, "cache_creation_input_tokens": 2.5},
    }
}


def tokens(inp, out, read, create, **extra):
    return {"input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": read,
            "cache_creation_input_tokens": create, **extra}


TOOL_IDS = itertools.count()  # each call has its own id, as in a real log


def assistant(model, usage, *tools):
    content = [{"type": "text", "text": 'not a call: {"type":"tool_use","name":"Fake"}'}]
    content += [{"type": "tool_use", "id": f"t{next(TOOL_IDS)}", "name": n, "input": {}}
                for n in tools]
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
        "unpriced_models": [],
    }


def test_unknown_model_is_listed_but_costs_nothing(tmp_path):
    path = write(tmp_path, [assistant("local-qwen", tokens(7, 8, 9, 10))])
    result = oracle.summarize(path, PRICING)
    assert result["by_model"] == {"local-qwen": tokens(7, 8, 9, 10, messages=1)}
    assert result["totals"] == tokens(7, 8, 9, 10)
    assert result["cost_usd"] == 0
    assert result["unpriced_models"] == ["local-qwen"]


def test_empty_file(tmp_path):
    result = oracle.summarize(write(tmp_path, []), PRICING)
    assert result == {"lines": 0, "totals": tokens(0, 0, 0, 0), "by_model": {},
                      "by_tool": {}, "cost_usd": 0, "unpriced_models": []}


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


def response(message_id, model, usage, *tools):
    record = json.loads(assistant(model, usage, *tools))
    record["message"]["id"] = message_id
    if model is None:
        del record["message"]["model"]
    return json.dumps(record)


def test_repeated_message_id_counts_usage_once_but_lines_and_tools_each_time(tmp_path):
    usage = tokens(1000, 200, 5000, 400)
    result = oracle.summarize(write(tmp_path, [
        response("a", "claude-opus-5-6", usage),
        response("a", "claude-opus-5-6", usage, "Read"),
        response("a", "claude-opus-5-6", usage, "Read"),
    ]), PRICING)
    assert result["lines"] == 3
    assert result["by_tool"] == {"Read": 2}
    assert result["totals"] == usage
    assert result["by_model"] == {"claude-opus-5-6": {**usage, "messages": 1}}
    assert result["cost_usd"] == pytest.approx(0.011, abs=1e-6)


def test_last_line_of_an_id_wins_for_usage_and_model(tmp_path):
    result = oracle.summarize(write(tmp_path, [
        response("a", "claude-sonnet-5-6", tokens(9, 9, 9, 9)),
        response("b", "claude-opus-5-6", tokens(1, 1, 1, 1)),
        response("a", "claude-opus-5-6", tokens(2, 3, 4, 5)),
    ]), PRICING)
    assert result["totals"] == tokens(3, 4, 5, 6)
    assert result["by_model"] == {"claude-opus-5-6": tokens(3, 4, 5, 6, messages=2)}


def test_a_last_line_without_a_model_leaves_the_id_in_totals_only(tmp_path):
    result = oracle.summarize(write(tmp_path, [
        response("a", "claude-opus-5-6", tokens(1, 2, 3, 4)),
        response("a", None, tokens(1, 2, 3, 4)),
    ]), PRICING)
    assert result["totals"] == tokens(1, 2, 3, 4)
    assert result["by_model"] == {}
    assert result["cost_usd"] == 0


def test_a_repeat_without_usage_does_not_replace_anything(tmp_path):
    result = oracle.summarize(write(tmp_path, [
        response("a", "claude-opus-5-6", tokens(1, 2, 3, 4)),
        json.dumps({"message": {"id": "a", "model": "claude-sonnet-5-6"}}),
    ]), PRICING)
    assert result["by_model"] == {"claude-opus-5-6": tokens(1, 2, 3, 4, messages=1)}


@pytest.mark.parametrize("message_id", [None, 7, ["a"]])
def test_without_a_string_id_every_line_counts(tmp_path, message_id):
    line = response(message_id, "claude-opus-5-6", tokens(1, 2, 3, 4))
    result = oracle.summarize(write(tmp_path, [line, line]), PRICING)
    assert result["by_model"] == {"claude-opus-5-6": tokens(2, 4, 6, 8, messages=2)}


@pytest.mark.parametrize("name, totals, messages", [
    ("identical", (1000, 200, 5000, 400), {"claude-opus-5-6": 1}),
    ("differs", (11, 27, 30, 40), {"claude-opus-5-6": 2}),
    ("interleaved", (1300, 250, 6000, 400), {"claude-opus-5-6": 1, "claude-sonnet-5-6": 1}),
    ("no-model", (1300, 250, 6000, 400), {"claude-sonnet-5-6": 1}),
    ("no-id", (5000, 1000, 25000, 2000), {"claude-opus-5-6": 5}),
])
def test_duplicate_fixtures_have_hand_computed_answers(name, totals, messages):
    result = oracle.summarize(FIXTURES / f"edge-dup-{name}.jsonl", PRICING)
    assert result["totals"] == tokens(*totals)
    assert {m: c["messages"] for m, c in result["by_model"].items()} == messages


def test_unpriced_models_are_sorted_and_need_tokens():
    result = oracle.summarize(FIXTURES / "edge-unpriced.jsonl", PRICING)
    assert result["unpriced_models"] == ["claude-haiku-5-5", "mystery-model", "zeta-model"]
    assert "<synthetic>" in result["by_model"]
    assert "retired-model" not in result["by_model"]
    # micro-dollars per 1000 of each kind: opus 4.8 36750, opus 5.5 29200,
    # sonnet 5.5 14600; plus 5 of each kind of opus 5.6, 146.
    assert result["cost_usd"] == pytest.approx(0.080696, abs=1e-6)


def test_compare_reports_a_wrong_or_missing_unpriced_list():
    expected = oracle.summarize(FIXTURES / "edge-unpriced.jsonl", PRICING)
    missing = {k: v for k, v in expected.items() if k != "unpriced_models"}
    for actual in (missing, {**expected, "unpriced_models": []}):
        assert compare_loader.compare.diff(expected, actual)


def calls(*blocks, kind="assistant"):
    """A line of the given type whose content is one tool_use block per (name, id)."""
    return json.dumps({"type": kind, "message": {"content": [
        {"type": "tool_use", "name": name, **({} if tool_id is None else {"id": tool_id})}
        for name, tool_id in blocks]}})


@pytest.mark.parametrize("echo_first", [False, True])
def test_an_echoed_tool_use_counts_once_whichever_line_comes_first(tmp_path, echo_first):
    lines = [calls(("Read", "a"), ("Bash", "b")),
             calls(("Read", "a"), ("Bash", "b"), kind="api-request-blob")]
    result = oracle.summarize(write(tmp_path, lines[::-1] if echo_first else lines), PRICING)
    assert result["by_tool"] == {"Read": 1, "Bash": 1}
    assert result["lines"] == 2


@pytest.mark.parametrize("tool_id", [None, 7, ["a"]])
def test_a_tool_use_without_a_string_id_counts_every_time(tmp_path, tool_id):
    line = calls(("Read", tool_id))
    result = oracle.summarize(write(tmp_path, [line, line]), PRICING)
    assert result["by_tool"] == {"Read": 2}


def test_the_first_named_block_of_an_id_names_the_call(tmp_path):
    result = oracle.summarize(write(tmp_path, [
        calls((3, "a")), calls(("Read", "a")), calls(("Edit", "a")),
    ]), PRICING)
    assert result["by_tool"] == {"Read": 1}


@pytest.mark.parametrize("name, by_tool, lines", [
    ("echo", {"Bash": 1, "Grep": 1, "Read": 2, "Write": 1}, 10),
    ("id", {"Agent": 1, "Bash": 2, "Edit": 1, "Glob": 1, "Grep": 1, "Monitor": 1,
            "Read": 2, "Task": 1, "WebFetch": 1, "Write": 1}, 18),
])
def test_tool_fixtures_have_hand_computed_answers(name, by_tool, lines):
    result = oracle.summarize(FIXTURES / f"edge-tool-{name}.jsonl", PRICING)
    assert result["by_tool"] == by_tool
    assert result["lines"] == lines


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
