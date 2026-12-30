"""Reference implementation of summary contract v3.

Every other analyzer (Blood, Node/TS, WASM) must match this output: all integers
exactly, cost_usd within 1e-6. Rates come from pricing.json, which records the
official pricing page it was taken from and the access date.

Line rules: lines are split on "\n" only. A line counts when it is not blank, is
valid UTF-8 and is strict JSON (no NaN or Infinity). Anything else is skipped.

Usage counts once per message.id. Claude Code writes one line per content block
and repeats the response's message.usage on each, so a later usage line with the
same id replaces the earlier one: the last line wins, for usage and model. If that
line has no string model, the id counts in totals only. A usage line without a
string message.id counts on its own. by_model.messages counts messages, not lines.
lines stays per line.

by_tool counts calls, not blocks. Newer Claude Code versions echo tool_use blocks on
"api-request-blob" lines, before or after the line that first held them. So each
string tool_use id counts once per file, whatever the line type, under the name of
its first block that has a string name. A block without a string id counts every time.

unpriced_models lists, sorted by code point, every model in by_model that has a
non-zero token count and no rate: its tokens are missing from cost_usd. It is
always present, and empty when every such model is priced.

Usage: python3 -I tools/oracle.py SESSION.jsonl [pricing.json]
"""
import json
import sys
from pathlib import Path

TOKEN_FIELDS = ("input_tokens", "output_tokens",
                "cache_read_input_tokens", "cache_creation_input_tokens")
DEFAULT_PRICING = Path(__file__).resolve().parent / "pricing.json"


def _reject_constant(value):
    raise ValueError(f"not strict JSON: {value}")


def _records(path):
    """Yield each parsed line, one at a time."""
    with open(path, "rb") as handle:
        for raw in handle:
            if not raw.strip():
                continue
            try:
                yield json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
            except ValueError:  # covers JSONDecodeError and UnicodeDecodeError
                continue


def _count(value):
    return value if type(value) is int else 0


def _cost(by_model, rates_by_model):
    micro_dollars = sum(
        counts[field] * rates_by_model[model][field]
        for model, counts in by_model.items() if model in rates_by_model
        for field in TOKEN_FIELDS)
    return micro_dollars / 1_000_000


def summarize(path, pricing):
    """Return the contract v3 dict for the .jsonl session at path."""
    lines = 0
    totals = dict.fromkeys(TOKEN_FIELDS, 0)
    by_model = {}
    by_tool = {}
    latest = {}  # message.id -> (counts, model) from its last usage line
    calls = set()  # tool_use ids already counted

    def add(counts, model):
        for field in TOKEN_FIELDS:
            totals[field] += counts[field]
        if isinstance(model, str):
            entry = by_model.setdefault(model, {**dict.fromkeys(TOKEN_FIELDS, 0), "messages": 0})
            for field in TOKEN_FIELDS:
                entry[field] += counts[field]
            entry["messages"] += 1

    # The accumulators are updated in place. Memory grows with the number of message and tool ids only.
    for record in _records(path):
        lines += 1
        message = record.get("message") if isinstance(record, dict) else None
        if not isinstance(message, dict):
            continue

        content = message.get("content")
        for block in content if isinstance(content, list) else ():
            if isinstance(block, dict) and block.get("type") == "tool_use":
                name = block.get("name")
                if not isinstance(name, str):
                    continue
                call_id = block.get("id")
                if isinstance(call_id, str):
                    if call_id in calls:
                        continue
                    calls.add(call_id)
                by_tool[name] = by_tool.get(name, 0) + 1

        usage = message.get("usage")
        if not isinstance(usage, dict):
            continue
        counts = {field: _count(usage.get(field)) for field in TOKEN_FIELDS}
        message_id = message.get("id")
        if isinstance(message_id, str):
            latest[message_id] = (counts, message.get("model"))
        else:
            add(counts, message.get("model"))

    for counts, model in latest.values():
        add(counts, model)

    unpriced = sorted(
        model for model, counts in by_model.items()
        if model not in pricing["models"] and any(counts[field] for field in TOKEN_FIELDS))
    return {"lines": lines, "totals": totals, "by_model": by_model, "by_tool": by_tool,
            "cost_usd": _cost(by_model, pricing["models"]), "unpriced_models": unpriced}


def main(argv):
    if not 2 <= len(argv) <= 3:
        print(__doc__, file=sys.stderr)
        return 2
    pricing_path = Path(argv[2]) if len(argv) == 3 else DEFAULT_PRICING
    try:
        pricing = json.loads(pricing_path.read_text(encoding="utf-8"))
        summary = summarize(argv[1], pricing)
    except (OSError, ValueError) as error:
        print(f"oracle: {error}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
