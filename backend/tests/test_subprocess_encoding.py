"""Regression tests for the Windows failure in test_side_by_side_cli (16 Dec 2026, commit 0294bbe).

validate.ps1 sets PYTHONIOENCODING=utf-8 for the whole run, so the CLI child wrote "·" as UTF-8,
while the test decoded with Windows' default cp1252 and saw "Â·". The contract now: the child is told
to write UTF-8 and the test decodes UTF-8, strictly, whatever the machine or the inherited setting.
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from backend.tests.subprocess_utf8 import REPO, run_cli, run_utf8, utf8_env

TESTS = Path(__file__).resolve().parent
SEP = "·"  # the middle dot the CLI puts between query parts


@pytest.mark.parametrize("inherited", [None, "utf-8", "cp1252", "latin-1"])
def test_cli_separator_survives_any_inherited_encoding(tmp_path, inherited):
    env = dict(os.environ, YTI_DATABASE_URL=f"sqlite:///{(tmp_path / 'e.db').as_posix()}", YTI_YOUTUBE_API_KEY="")
    env.pop("PYTHONIOENCODING", None)
    if inherited:
        env["PYTHONIOENCODING"] = inherited
    assert run_cli("init-db", env=env).returncode == 0
    assert run_cli("add-query", "Notfallrucksack", "--markets", "DE,AT", "--language", "de", env=env).returncode == 0
    r = run_cli("compare-queries", "1", "2", env=env)
    assert r.returncode == 0, r.stderr
    assert f"AT {SEP} de" in r.stdout and f"DE {SEP} de" in r.stdout
    assert "Â" not in r.stdout  # no "Â" from a UTF-8 / cp1252 mix-up


def test_child_writes_utf8_bytes_and_cp1252_decoding_would_break_them():
    code = "print('AT \\u00b7 de')"
    raw = subprocess.run([sys.executable, "-c", code], env=utf8_env(), capture_output=True, timeout=60).stdout
    assert "AT · de".encode("utf-8") in raw
    assert "AT Â· de" in raw.decode("cp1252")  # the exact symptom seen on Windows
    assert "AT · de" in run_utf8([sys.executable, "-c", code]).stdout


def test_strict_decoding_still_raises_on_bad_bytes():
    code = "import sys; sys.stdout.buffer.write(b'\\xff\\xfe bad'); sys.stdout.flush()"
    with pytest.raises(UnicodeDecodeError):
        run_utf8([sys.executable, "-c", code])


def _text_calls_without_encoding(path: Path) -> list[int]:
    bad = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
        if name not in {"run", "Popen", "check_output"}:
            continue
        kws = {k.arg: k.value for k in node.keywords}
        texty = any(isinstance(kws.get(k), ast.Constant) and kws[k].value is True for k in ("text", "universal_newlines"))
        if texty and "encoding" not in kws:
            bad.append(node.lineno)
    return bad


def test_every_test_subprocess_that_reads_text_names_its_encoding():
    offenders = {p.name: lines for p in sorted(TESTS.glob("*.py")) if (lines := _text_calls_without_encoding(p))}
    assert offenders == {}, f"use backend.tests.subprocess_utf8.run_cli/run_utf8 instead: {offenders}"


def test_validate_script_decodes_child_output_as_utf8():
    assert _text_calls_without_encoding(REPO / "scripts" / "validate.py") == []
    assert '$env:PYTHONIOENCODING = "utf-8"' in (REPO / "scripts" / "validate.ps1").read_text(encoding="utf-8")


def test_cli_tests_pass_when_decoding_like_windows_with_utf8_forced():
    """Rerun the two market CLI tests with Windows' cp1252 default and PYTHONIOENCODING=utf-8, as validate.ps1 does."""
    env = utf8_env()
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "backend.tests.winsim_encoding_plugin",
                        "backend/tests/test_markets.py::test_side_by_side_cli",
                        "backend/tests/test_markets.py::test_market_cli"],
                       cwd=REPO, env=env, capture_output=True, text=True, encoding="utf-8", timeout=600)
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]
    assert "2 passed" in r.stdout
