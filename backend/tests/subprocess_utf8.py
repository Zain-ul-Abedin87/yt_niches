"""One encoding contract for every test that runs a child process and reads its text output.

The child (producer) is told to write UTF-8 with PYTHONIOENCODING=utf-8, and the test (consumer)
decodes UTF-8 with strict errors. Without this, Windows decodes with the ANSI code page (cp1252),
so a child that writes UTF-8 (for example because validate.ps1 sets PYTHONIOENCODING=utf-8 for the
whole run) turns "·" into "Â·". Output is captured as bytes and decoded in the calling thread, so a
bad byte raises UnicodeDecodeError to the caller on every platform. Nothing here hides a decoding error.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def utf8_env(env: dict | None = None) -> dict:
    full = dict(os.environ if env is None else env)
    full["PYTHONIOENCODING"] = "utf-8"
    return full


def decode_utf8(data: bytes | None) -> str:
    """Strict UTF-8, then the same newline handling as text=True (CRLF and lone CR become LF)."""
    if data is None:
        return ""
    return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


def run_utf8(cmd: list[str], *, env: dict | None = None, cwd: Path | str = REPO,
             timeout: float | None = 120) -> subprocess.CompletedProcess:
    """Capture raw bytes, then decode here, in the calling thread.

    With text=True, Windows decodes inside subprocess's background reader threads, so a bad byte
    raised UnicodeDecodeError in that thread and the caller never saw it. Decoding here makes a bad
    byte in stdout or stderr raise straight to the test.
    """
    raw = subprocess.run(cmd, cwd=cwd, env=utf8_env(env), capture_output=True, timeout=timeout)
    return subprocess.CompletedProcess(raw.args, raw.returncode, decode_utf8(raw.stdout), decode_utf8(raw.stderr))


def run_cli(*args: str, env: dict | None = None, cwd: Path | str = REPO,
            timeout: float | None = 120) -> subprocess.CompletedProcess:
    return run_utf8([sys.executable, "-m", "backend.app.cli", *args], env=env, cwd=cwd, timeout=timeout)
