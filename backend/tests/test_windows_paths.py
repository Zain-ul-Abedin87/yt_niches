"""Path and console problems that show up on Windows installs (e.g. D:\\!Zain\\yt_niches).

Run on Linux here: the same characters break SQLite URIs and Alembic's config parser on
every OS. Windows-only behaviour (file locks, ANSI code page) is simulated."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from backend.app.db import make_engine
from backend.app.migrate import upgrade_to_head
from backend.app.models import DiscoveryQuery
from backend.app.services import backup as backup_mod
from backend.app.services.backup import backup_database
from backend.app.services.user_data import FILE_PREFIX, write_export

REPO = Path(__file__).resolve().parents[2]
ODD = "!Zain #1 %x"  # the owner's "!" plus "#" and "%", which Windows allows in folder names ("?" it doesn't)


def _odd_db(tmp_path) -> tuple[Path, str]:
    d = tmp_path / ODD
    d.mkdir()
    db = d / "yti.db"
    url = f"sqlite:///{db.as_posix()}"
    upgrade_to_head(url)  # failed with "invalid interpolation syntax" before the '%' escape
    eng = make_engine(url)
    with Session(eng) as s:
        s.add(DiscoveryQuery(query_text="lever action", region_code="US", relevance_language="en",
                             max_results=25, order="relevance", schedule="manual", enabled=True,
                             created_by="user"))
        s.commit()
    eng.dispose()
    return db, url


def test_backup_copies_the_real_database_from_a_path_with_special_characters(tmp_path):
    db, url = _odd_db(tmp_path)
    r = backup_database(url, db.parent / "backups")
    assert r.created and not r.errors
    copy = db.parent / "backups" / r.created
    assert sqlite3.connect(copy).execute("select count(*) from discovery_queries").fetchone() == (1,)
    # before the fix, the unencoded '#' made SQLite open and back up an empty stray file
    assert sorted(p.name for p in tmp_path.iterdir()) == [ODD]


def test_backup_reports_an_undeletable_old_backup_instead_of_crashing(tmp_path, monkeypatch):
    db, url = _odd_db(tmp_path)
    bdir = db.parent / "backups"
    backup_database(url, bdir, keep=1, now=__import__("datetime").datetime(2026, 1, 1))
    real_unlink = Path.unlink

    def locked(self, *a, **k):
        if self.name.startswith(backup_mod.PREFIX):
            raise PermissionError(32, "The process cannot access the file because it is being used")
        return real_unlink(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", locked)
    r = backup_database(url, bdir, keep=1)
    assert r.created and r.removed_old == []
    (name, err), = r.errors.items()
    assert name.startswith(backup_mod.PREFIX) and "could not delete" in err


def test_export_survives_an_undeletable_old_export(tmp_path, monkeypatch, session):
    from datetime import datetime
    out = tmp_path / ODD
    write_export(session, out, now=datetime(2026, 1, 1))
    monkeypatch.setattr(Path, "unlink", lambda self, *a, **k: (_ for _ in ()).throw(PermissionError("in use")))
    path, _, removed = write_export(session, out, keep=1, now=datetime(2026, 1, 2))
    assert path.exists() and removed == []
    assert len(list(out.glob(f"{FILE_PREFIX}*.json"))) == 2


def test_cli_output_survives_a_code_page_that_cannot_encode_emoji(tmp_path):
    env = dict(os.environ, YTI_DATABASE_URL=f"sqlite:///{(tmp_path / ODD).as_posix()}/yti.db",
               YTI_YOUTUBE_API_KEY="", PYTHONIOENCODING="cp1252")
    (tmp_path / ODD).mkdir()
    def cli(*a):
        return subprocess.run([sys.executable, "-m", "backend.app.cli", *a], cwd=REPO, env=env,
                              capture_output=True)
    assert cli("init-db").returncode == 0
    r = cli("add-query", "fishing \U0001f3a3 trip")
    assert r.returncode == 0, r.stderr.decode("cp1252", "replace")
    assert b"\\U0001f3a3" in r.stdout
    r = cli("backup", "--dir", str(tmp_path / ODD / "b"), "--export-dir", str(tmp_path / ODD / "e"))
    assert r.returncode == 0, r.stderr.decode("cp1252", "replace")
    exported = next((tmp_path / ODD / "e").glob("*.json")).read_text(encoding="utf-8")
    assert "fishing \U0001f3a3 trip" in exported  # the file itself keeps the real text (UTF-8)
    r = cli("import-user-data", str(next((tmp_path / ODD / "e").glob("*.json"))), "--dry-run")
    assert r.returncode == 0 and b"already present" in r.stdout
