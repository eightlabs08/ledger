"""The native binary must say on stderr which models it could not price.

Run: python3 -m pytest tools/test_warning.py (after building build/ledger).
"""
import json
import subprocess

import compare_loader

compare = compare_loader.compare


def run(path):
    return subprocess.run([compare.LEDGER_CMD, str(path)], capture_output=True, check=True)


def session(tmp_path, *models):
    path = tmp_path / "s.jsonl"
    path.write_text("".join(json.dumps(
        {"message": {"model": m, "usage": {"input_tokens": 1}}}) + "\n" for m in models))
    return path


def test_one_line_names_every_unpriced_model(tmp_path):
    proc = run(session(tmp_path, "zeta", "claude-opus-5-6", "alpha"))
    assert proc.stderr == b"ledger: warning: no rate for alpha, zeta; cost_usd leaves them out\n"
    assert json.loads(proc.stdout)["unpriced_models"] == ["alpha", "zeta"]


def test_silent_when_every_model_is_priced(tmp_path):
    assert run(session(tmp_path, "claude-opus-4-8")).stderr == b""


def test_control_characters_in_a_name_cannot_add_lines_or_escape_codes(tmp_path):
    proc = run(session(tmp_path, "a\nb\x1b[31m\x7f\x9bc"))
    assert proc.stderr == b"ledger: warning: no rate for a?b?[31m??c; cost_usd leaves them out\n"
