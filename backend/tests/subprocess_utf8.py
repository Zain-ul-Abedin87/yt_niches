"""One encoding contract for every test that runs a child process and reads its text output.

The child (producer) is told to write UTF-8 with PYTHONIOENCODING=utf-8, and the test (consumer)
decodes UTF-8 with strict errors. Without this, Windows decodes with the ANSI code page (cp1252),
so a child that writes UTF-8 (for example because validate.ps1 sets PYTHONIOENCODING=utf-8 for the
whole run) turns "·" into "Â·". Nothing here hides a decoding error: a bad byte still raises.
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


def run_utf8(cmd: list[str], *, env: dict | None = None, cwd: Path | str = REPO,
             timeout: float | None = 120) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=utf8_env(env), capture_output=True, text=True,
                          encoding="utf-8", timeout=timeout)


def run_cli(*args: str, env: dict | None = None, cwd: Path | str = REPO,
            timeout: float | None = 120) -> subprocess.CompletedProcess:
    return run_utf8([sys.executable, "-m", "backend.app.cli", *args], env=env, cwd=cwd, timeout=timeout)
