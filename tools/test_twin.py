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
    "repeated_ids": b"\n".join(
        b'{"message":{"id":"%s","model":"%s","usage":{"input_tokens":%s}}}' % v for v in (
            (b"msg_a", b"claude-sonnet-5-6", b"9"), (b"__proto__", b"claude-opus-5-6", b"1"),
            (b"", b"claude-opus-5-6", b"2"), (b"m\\u0073g_a", b"claude-opus-5-6", b"4.0"),
            (b"__proto__", b"claude-opus-5-6", b"3"), (b"", b"claude-opus-5-6", b"5"))),
    # The second line echoes the first; "__proto__" and "" are ids like any other.
    "repeated_tool_ids": b"\n".join(
        b'{"type":"%s","message":{"content":[{"type":"tool_use","name":"a","id":"__proto__"},'
        b'{"type":"tool_use","name":"b","id":""},{"type":"tool_use","name":"c","id":"t\\u0031"},'
        b'{"type":"tool_use","name":"c","id":"t1"},{"type":"tool_use","name":"d","id":1.0},'
        b'{"type":"tool_use","name":"e"}]}}' % kind for kind in (b"assistant", b"api-request-blob")),
    # UTF-16 order would put U+1F600 before U+FF21; code point order does not.
    "unpriced_names_sort_by_code_point": "\n".join(
        '{"message":{"model":"%s","usage":{"input_tokens":1}}}' % m
        for m in ("\U0001F600", "\uFF21", "ab", "a", "B")).encode(),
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


def _long_string_line(content):
    return (b'{"message":{"model":"claude-opus-5-6","content":[{"type":"text","text":"' + content
            + b'"}],"usage":{"input_tokens":5,"output_tokens":1.0}},"ratio":2.5}')


LONG_LINES = {
    "plain": _long_string_line(b"x" * 12_500_000),
    "escapes": _long_string_line(b'\\"\\\\ 1.5 ' * 1_400_000),
    "whitespace_and_digits_after_colon": (
        b'{"a":' + b" " * 13_000_000 + b'1.' + b"1" * 13_000_000
        + b',"message":{"usage":{"input_tokens":2}}}'),
}


@pytest.mark.parametrize("name", LONG_LINES)
def test_twin_handles_very_long_lines_with_floats(name, tmp_path):
    assert len(LONG_LINES[name]) > 12_000_000
    path = tmp_path / "long.jsonl"
    path.write_bytes(LONG_LINES[name] + b"\n")
    expected = oracle.summarize(str(path), compare.PRICING)
    assert expected["lines"] == 1
    assert compare.diff(expected, compare.run_ledger(path, compare.TWIN_CMD)) == []
