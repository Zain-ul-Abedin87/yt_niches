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


def _py(code: str) -> list[str]:
    return [sys.executable, "-c", code]


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_bad_bytes_raise_to_the_caller(stream):
    # Windows run of 5dcf255: with text=True the error was raised in subprocess's reader thread,
    # so pytest.raises saw nothing. Bytes are now decoded in the calling thread.
    code = f"import sys; sys.{stream}.buffer.write(b'\\xff\\xfe bad'); sys.{stream}.flush()"
    with pytest.raises(UnicodeDecodeError):
        run_utf8(_py(code))


def test_no_reader_thread_exception(recwarn):
    import threading
    seen = []
    old_hook = threading.excepthook
    threading.excepthook = lambda args: seen.append(args.exc_type)
    try:
        with pytest.raises(UnicodeDecodeError):
            run_utf8(_py("import sys; sys.stdout.buffer.write(b'\\xff'); sys.stderr.buffer.write(b'\\xff')"))
    finally:
        threading.excepthook = old_hook
    assert seen == []


def test_valid_unicode_both_streams():
    r = run_utf8(_py("import sys; print('AT \\u00b7 de \\u00e4\\u00f6\\u00fc \\U0001f3a3'); "
                     "print('fehler \\u00b7 \\u00df', file=sys.stderr)"))
    assert r.returncode == 0
    assert r.stdout == "AT \u00b7 de \u00e4\u00f6\u00fc \U0001f3a3\n"
    assert r.stderr == "fehler \u00b7 \u00df\n"


def test_empty_output_is_empty_text():
    r = run_utf8(_py("pass"))
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")
    assert isinstance(r.stdout, str) and isinstance(r.stderr, str)


def test_crlf_and_cr_become_lf_like_text_mode():
    code = "import sys; sys.stdout.buffer.write(b'a\\r\\nb\\rc\\n'); sys.stderr.buffer.write(b'x\\r\\ny')"
    r = run_utf8(_py(code))
    assert r.stdout == "a\nb\nc\n" and r.stderr == "x\ny"


def test_nonzero_exit_code_and_output_kept():
    r = run_utf8(_py("import sys; print('out \\u00b7'); print('err \\u00b7', file=sys.stderr); sys.exit(3)"))
    assert r.returncode == 3 and r.stdout == "out \u00b7\n" and r.stderr == "err \u00b7\n"
    assert isinstance(r, subprocess.CompletedProcess) and r.args[0] == sys.executable


def test_timeout_still_raises():
    with pytest.raises(subprocess.TimeoutExpired):
        run_utf8(_py("import time; time.sleep(30)"), timeout=1)


def test_cwd_and_env_are_passed(tmp_path):
    r = run_utf8(_py("import os; print(os.getcwd()); print(os.environ['YTI_ENC_PROBE']); "
                     "print(os.environ['PYTHONIOENCODING'])"),
                 cwd=tmp_path, env=dict(os.environ, YTI_ENC_PROBE="probe \u00b7"))
    lines = r.stdout.splitlines()
    assert Path(lines[0]).resolve() == tmp_path.resolve()
    assert lines[1:] == ["probe \u00b7", "utf-8"]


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


def test_helper_does_not_decode_inside_subprocess():
    """The helper must capture bytes: text=True would move decoding back into the reader threads."""
    helper = TESTS / "subprocess_utf8.py"
    calls = [n for n in ast.walk(ast.parse(helper.read_text(encoding="utf-8")))
             if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "run"]
    assert calls and all({k.arg for k in c.keywords}.isdisjoint({"text", "encoding", "universal_newlines", "errors"})
                         for c in calls)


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
