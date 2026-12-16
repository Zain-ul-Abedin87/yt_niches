"""scripts/check_legacy_niches.py must not change anything beside the owner's live database.

The live database is built the way it sits on his PC while the app runs: WAL mode, committed
transactions still in the -wal file (not yet checkpointed) and a -shm file. The script must
report that WAL data, and every original file must stay byte-for-byte the same, with no new
file appearing in the database's folder.
"""
from __future__ import annotations

import hashlib
import importlib.util
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from backend.app.config import REPO_ROOT
from backend.app.db import make_engine
from backend.app.migrate import upgrade_to_head
from backend.app.services import groups as G
from backend.app.services.discovery import add_query, get_or_create_niche
from backend.tests.subprocess_utf8 import run_utf8

SCRIPT = REPO_ROOT / "scripts" / "check_legacy_niches.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("check_legacy_niches", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _url(p: Path) -> str:
    return f"sqlite:///{p.as_posix()}"


def _files(folder: Path) -> dict[str, str]:
    """Every file in the folder with its SHA-256."""
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir()) if p.is_file()}


def _niche_rows_in_main_file_only(db: Path) -> int:
    """Read only the main database file (no WAL) from a copy: what immutable=1 would see."""
    probe = db.parent.parent / "probe"
    probe.mkdir()
    shutil.copyfile(db, probe / "p.db")
    con = sqlite3.connect((probe / "p.db").resolve().as_uri() + "?immutable=1", uri=True)
    try:
        return con.execute("SELECT count(*) FROM niches WHERE name IN ('firearms','survival')").fetchone()[0]
    except sqlite3.OperationalError:
        return 0
    finally:
        con.close()
        shutil.rmtree(probe)


def _live_db_with_wal_data(tmp_path: Path) -> Path:
    """A WAL-mode database whose legacy niches are committed but still only in the -wal file."""
    work = tmp_path / "work"
    work.mkdir()
    src = work / "yti.db"
    upgrade_to_head(_url(src))
    hold = sqlite3.connect(src)  # stands in for the running app: keeps the WAL from being checkpointed away
    hold.execute("PRAGMA journal_mode=WAL")  # as the app's own engine sets it
    hold.execute("PRAGMA wal_autocheckpoint=0")
    hold.execute("PRAGMA wal_checkpoint(TRUNCATE)")  # schema into the main file; what follows stays in the WAL
    hold.execute("SELECT count(*) FROM niches").fetchone()  # keep a read connection on the file
    eng = make_engine(_url(src))
    with eng.connect() as c:
        c.exec_driver_sql("PRAGMA wal_autocheckpoint=0")
    with Session(eng) as s:
        G.ensure_default_groups(s)
        get_or_create_niche(s, "firearms")
        get_or_create_niche(s, "survival")
        add_query(s, "old survival search", niche="survival")
        s.commit()
    eng.dispose()
    live = tmp_path / "live"
    live.mkdir()
    for suffix in ("", "-wal", "-shm"):
        shutil.copyfile(str(src) + suffix, str(live / "yti.db") + suffix)
    hold.close()
    return live / "yti.db"


def _run(db: Path, tmp_path: Path) -> subprocess.CompletedProcess:
    tmpbase = tmp_path / "tmpbase"
    tmpbase.mkdir(exist_ok=True)
    env = {**__import__("os").environ, "TMPDIR": str(tmpbase), "TEMP": str(tmpbase), "TMP": str(tmpbase)}
    return run_utf8([sys.executable, str(SCRIPT), str(db)], cwd=REPO_ROOT, env=env, timeout=None)


def test_live_db_fixture_really_has_committed_data_only_in_the_wal(tmp_path):
    db = _live_db_with_wal_data(tmp_path)
    assert Path(str(db) + "-wal").stat().st_size > 0 and Path(str(db) + "-shm").is_file()
    assert _niche_rows_in_main_file_only(db) == 0  # immutable=1 or the main file alone would miss them


def test_check_reports_wal_data_and_leaves_every_original_file_unchanged(tmp_path):
    db = _live_db_with_wal_data(tmp_path)
    before = _files(db.parent)
    assert set(before) == {"yti.db", "yti.db-wal", "yti.db-shm"}
    r = _run(db, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "niche 'firearms'" in r.stdout
    assert "niche 'survival'" in r.stdout and "searches=1 (no group: 1)" in r.stdout
    assert "Original database and its -wal/-shm files unchanged: yes" in r.stdout
    assert _files(db.parent) == before  # same files, same bytes: db, -wal and -shm; nothing new
    assert list((tmp_path / "tmpbase").iterdir()) == []  # the temporary copy was deleted


def test_check_creates_no_sidecar_next_to_a_checkpointed_db(tmp_path):
    """mode=ro would create an empty -wal and a -shm here; the snapshot read creates nothing."""
    folder = tmp_path / "live"
    folder.mkdir()
    db = folder / "yti.db"
    upgrade_to_head(_url(db))
    eng = make_engine(_url(db))
    with Session(eng) as s:
        get_or_create_niche(s, "firearms")
        s.commit()
    eng.dispose()  # last connection closes: WAL is checkpointed and removed
    before = _files(folder)
    assert set(before) == {"yti.db"}
    r = _run(db, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "niche 'firearms'" in r.stdout
    assert _files(folder) == before


def test_check_runs_only_select_statements_and_blocks_writes(tmp_path):
    mod = _load_script()
    db = _live_db_with_wal_data(tmp_path)
    before = _files(db.parent)
    snap_dir = tmp_path / "snap"
    snap_dir.mkdir()
    denied: list = []
    con = mod.open_snapshot(mod.take_snapshot(db, snap_dir), denied)
    statements: list[str] = []
    con.set_trace_callback(statements.append)
    try:
        lines = mod.collect(con)
        assert any("searches=1 (no group: 1)" in line for line in lines)
        assert statements and all(s.lstrip().upper().startswith("SELECT") for s in statements), statements
        assert denied == []
        for sql in ("INSERT INTO niches(name) VALUES ('x')", "UPDATE niches SET name='x'", "DELETE FROM niches",
                    "CREATE TABLE t(x)", "DROP TABLE niches", "ALTER TABLE niches ADD COLUMN z",
                    "PRAGMA journal_mode=DELETE", "ATTACH DATABASE ':memory:' AS other", "BEGIN IMMEDIATE"):
            with pytest.raises(sqlite3.DatabaseError):
                con.execute(sql)
        assert len(denied) >= 9  # every attempt above was refused by the authorizer
    finally:
        con.close()
    assert _files(db.parent) == before  # the attempts only ever reached the copy, and were refused there


def test_check_refuses_when_a_rollback_journal_exists(tmp_path):
    db = _live_db_with_wal_data(tmp_path)
    Path(str(db) + "-journal").write_bytes(b"unfinished")
    before = _files(db.parent)
    r = _run(db, tmp_path)
    assert r.returncode == 2 and "Check not run" in r.stdout
    assert _files(db.parent) == before


def test_check_refuses_a_database_that_changes_while_it_is_copied(tmp_path, monkeypatch):
    mod = _load_script()
    db = _live_db_with_wal_data(tmp_path)
    before = _files(db.parent)
    calls = iter(range(10_000))
    real = mod._fingerprint
    monkeypatch.setattr(mod, "_fingerprint", lambda p: {**real(p), "": f"changing-{next(calls)}"})
    snap_dir = tmp_path / "snap"
    snap_dir.mkdir()
    with pytest.raises(mod.SnapshotError, match="kept changing"):
        mod.take_snapshot(db, snap_dir)
    assert _files(db.parent) == before


def test_snapshot_folder_must_not_be_the_database_folder(tmp_path):
    mod = _load_script()
    db = _live_db_with_wal_data(tmp_path)
    before = _files(db.parent)
    with pytest.raises(mod.SnapshotError):
        mod.take_snapshot(db, db.parent)
    assert _files(db.parent) == before
