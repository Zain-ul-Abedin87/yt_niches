"""Find packages listed in requirements.txt that this Python environment doesn't have.

Used by conftest.py so a stale venv fails with a clear message instead of deep inside
test collection. Only real requirement lines count: pip options (-r, -c, -e, --index-url,
--hash, ...), bare URLs and local paths are skipped, and an environment marker that
doesn't apply here (e.g. ; sys_platform == "win32" on Linux) is respected.
"""
from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement  # pytest itself depends on packaging


def requirement_names(text: str) -> list[str]:
    """Distribution names from requirements-file text that apply to this environment."""
    names: list[str] = []
    logical = ""
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].rstrip() if not raw.lstrip().startswith("#") else ""
        if line.endswith("\\"):  # pip line continuation
            logical += line[:-1] + " "
            continue
        line = (logical + line).strip()
        logical = ""
        if not line or line.startswith("-"):  # pip options: -r -c -e --index-url --hash ...
            continue
        if "://" in line.split(" @ ", 1)[0] or line.startswith((".", "/", "\\")) or ":\\" in line[:3]:
            continue  # bare URL or local path: no name to check without installing it
        line = " ".join(t for t in line.split() if not t.startswith("--"))  # per-line options like --hash=
        try:
            req = Requirement(line)
        except InvalidRequirement:
            continue  # not a plain requirement; pip itself reports real syntax errors
        if req.marker is not None and not req.marker.evaluate():
            continue
        names.append(req.name)
    return names


def missing_requirements(req_file: Path) -> list[str]:
    missing = []
    for name in requirement_names(req_file.read_text(encoding="utf-8")):
        try:
            version(name)
        except PackageNotFoundError:
            missing.append(name)
    return missing
