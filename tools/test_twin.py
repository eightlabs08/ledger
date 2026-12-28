"""Twin vs oracle on inputs the fixtures do not cover (where JS and Python differ).

Run: python3 -m pytest tools/test_twin.py (after `npm run build` in twin/).
"""
import pytest

import compare_loader
import oracle

compare = compare_loader.compare

USAGE = b'{"message":{"model":"claude-opus-5-6","usage":{"input_tokens":%s}}}'

CASES = {
    "float_and_exponent_tokens": b"\n".join(
        USAGE % v for v in (b"1.0", b"1E3", b"100e-2", b"-0", b"-5", b"7", b'"9"', b"true", b"null")),
    "float_elsewhere": b'{"v":1.0,"message":{"model":"m","usage":{"input_tokens":3},'
                       b'"content":[{"type":"tool_use","name":"a: 1.0"}]}}',
    "unicode_line_separators": '{"message":{"content":[{"type":"tool_use","name":"a\u2028b\u2029"}]}}'.encode(),
    "cr_only_and_crlf": b"{}\r{}\n{}\r\n\r\n{}",
    "bom_and_bad_utf8": b'\xef\xbb\xbf{}\n{"a":"\x80"}\n{}',
    "not_strict_json": b'{"a":NaN}\n{"a":-Infinity}\n{}\x0c\n\x0c\n007',
    "duplicate_keys": b'{"message":{"usage":{"input_tokens":1}},'
                      b'"message":{"model":"z","usage":{"input_tokens":2}}}',
    "object_prototype_names": b'{"message":{"model":"__proto__","usage":{"input_tokens":1},'
                              b'"content":[{"type":"tool_use","name":"constructor"}]}}\n'
                              b'{"message":{"model":"toString","usage":{"input_tokens":1}}}',
    "line_longer_than_read_chunk": b'{"a":"' + b"x" * 200_000 + b'"}\n' + USAGE % b"1",
}


@pytest.mark.parametrize("name", CASES)
def test_twin_matches_oracle(name, tmp_path):
    path = tmp_path / f"{name}.jsonl"
    path.write_bytes(CASES[name])
    expected = oracle.summarize(str(path), compare.PRICING)
    assert compare.diff(expected, compare.run_ledger(path, compare.TWIN_CMD)) == []
