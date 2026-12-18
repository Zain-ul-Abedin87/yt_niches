"""Which code and schema the running dashboard uses (owner Settings page only).

Read from .git and alembic_version without running git, so it works wherever the repo is checked out."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def code_version() -> str:
    """Branch and short commit of the checkout this process started from, or 'unknown'."""
    try:
        git = ROOT / ".git"
        if git.is_file():                       # a worktree: ".git" holds "gitdir: <path>"
            git = Path(git.read_text(encoding="utf-8").split(":", 1)[1].strip())
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref:"):
            return head[:7]                     # detached HEAD
        ref = head.split(" ", 1)[1]
        branch = ref.removeprefix("refs/heads/")
        common = git / (git / "commondir").read_text().strip() if (git / "commondir").exists() else git
        for base in (git, common):
            if (base / ref).exists():
                return f"{branch} @ {(base / ref).read_text().strip()[:7]}"
            packed = base / "packed-refs"
            if packed.exists():
                for line in packed.read_text().splitlines():
                    if line.endswith(" " + ref):
                        return f"{branch} @ {line[:7]}"
    except (OSError, IndexError):
        pass
    return "unknown"


def schema_version(session) -> str:
    try:
        return session.execute(text("select version_num from alembic_version")).scalar() or "none"
    except Exception:  # noqa: BLE001 - a fresh database without alembic
        return "none"
