"""P4: scripts/validate.py is read-only by default. Runs the real script as a subprocess on a throwaway
database that is one migration behind (like the owner's), then checks the file and the backup folder did not
change. No YouTube calls (no key is set), no pytest inside (--skip-tests)."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "validate.py"


def _md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def test_static_rules_no_restart_no_env_writes():
    src = SCRIPT.read_text(encoding="utf-8")
    ps1 = (ROOT / "scripts" / "validate.ps1").read_text(encoding="utf-8")
    # the live check is always called with --no-seed and never with --restart
    assert '["live-check", "--no-seed"]' in src
    assert not re.search(r'args\s*\+?=.*"--restart"', src) and "--restart" not in ps1.replace("restart the live", "")
    assert "-Restart" not in ps1.split("param(")[1]
    # .env is never opened or written
    assert not re.search(r"open\([^)]*\.env", src) and "write_text" not in src.split("def save")[0]
    assert "Set-Content" not in ps1 and "Out-File" not in ps1


@pytest.mark.skipif(shutil.which("git") is None, reason="git needed for stage 1")
def test_default_run_leaves_the_database_and_backups_untouched(tmp_path):
    db = tmp_path / "real.db"
    backups = tmp_path / "backups"
    backups.mkdir()
    env = dict(os.environ, YTI_DATABASE_URL=f"sqlite:///{db.as_posix()}", YTI_BACKUP_DIR=str(backups),
               YTI_YOUTUBE_API_KEY="", PYTHONIOENCODING="utf-8")
    alembic = [sys.executable, "-m", "alembic", "upgrade", "c2e4a6b8d0f1"]
    assert subprocess.run(alembic, cwd=ROOT, env=env, capture_output=True).returncode == 0
    src = sqlite3.connect(db)
    out = sqlite3.connect(backups / "yti-20261215-0900.db")
    src.backup(out)
    out.close()
    src.close()
    before_db, before_backups = _md5(db), sorted(p.name for p in backups.iterdir())

    p = subprocess.run([sys.executable, str(SCRIPT), "--skip-tests", "--no-save"], cwd=ROOT, env=env,
                       capture_output=True, text=True, encoding="utf-8", timeout=600)
    text = p.stdout
    assert "Mode: read-only" in text
    assert "[PASS] Migration rehearsal on the copy: Migrated the database from c2e4a6b8d0f1" in text
    assert "[PASS] User-data export (version 2)" in text
    assert "[PASS] Your database was not changed by stages 1-3" in text
    assert re.search(r"\[PASS\] \d+ pages load", text)
    assert "Stage 5" not in text and "Stage 6" not in text and "Stage 7" not in text
    assert _md5(db) == before_db
    assert sorted(x.name for x in backups.iterdir()) == before_backups
    with sqlite3.connect(db) as con:
        assert con.execute("select version_num from alembic_version").fetchone()[0] == "c2e4a6b8d0f1"
