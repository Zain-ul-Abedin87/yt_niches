"""Phase A tools: requirements check in doctor (A9) and the non-destructive restore test (A10)."""
from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys

from backend.app.config import REPO_ROOT
from backend.app.migrate import upgrade_to_head
from backend.app.services.doctor import PIP_FIX, _parse_requirements, check_requirements
from backend.app.services.restore_test import format_report, newest_backup, run_restore_test


# ---- A9: requirements ---------------------------------------------------------------
def test_parse_requirements_reads_pins_and_skips_options():
    text = "# c\n-r other.txt\nfastapi==0.168.0  # web\nhttpx\n--index-url https://x.invalid/simple\n./local\n"
    assert [(n, v) for n, v, _ in _parse_requirements(text)] == [("fastapi", "0.168.0"), ("httpx", None)]


def test_repo_requirements_all_pass_here():
    c = check_requirements(REPO_ROOT / "requirements.txt")
    assert len(c) == 1 and c[0].status == "PASS", c


def test_missing_and_mismatched_packages_name_the_windows_fix(tmp_path):
    req = tmp_path / "requirements.txt"
    req.write_text("pytest==0.0.1\nsurely-not-installed-yti-pkg==1.0\nhttpx\n", encoding="utf-8")
    c = {x.name: x for x in check_requirements(req)}
    assert c["Package pytest"].status == "FAIL" and "requirements.txt pins 0.0.1" in c["Package pytest"].detail
    assert c["Package surely-not-installed-yti-pkg"].status == "FAIL"
    assert "not installed" in c["Package surely-not-installed-yti-pkg"].detail
    assert all(x.fix == PIP_FIX for x in c.values())
    assert PIP_FIX == r".venv\Scripts\python -m pip install -r requirements.txt"
    assert "Package httpx" not in c  # installed and importable: only problems are listed


def test_installed_but_broken_import_is_reported(tmp_path):
    from importlib.metadata import version
    req = tmp_path / "requirements.txt"
    req.write_text(f"httpx=={version('httpx')}\n", encoding="utf-8")

    def broken(mod):
        raise ImportError("DLL load failed")
    c = check_requirements(req, importer=broken)
    assert c[0].status == "FAIL" and "can't be imported" in c[0].detail and "--force-reinstall" in c[0].fix


def test_unreadable_requirements_file(tmp_path):
    assert check_requirements(tmp_path / "nope.txt")[0].status == "FAIL"


# ---- A10: restore test --------------------------------------------------------------
def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _make_db(path):
    upgrade_to_head(f"sqlite:///{path}")
    con = sqlite3.connect(path)
    con.execute("INSERT INTO research_groups (slug, name, created_by, created_at) VALUES ('t', 'T', 'user', '2026-12-01')")
    con.commit()
    con.close()


def test_restore_test_passes_and_never_writes(tmp_path):
    live = tmp_path / "live.db"
    _make_db(live)
    bdir = tmp_path / "backups"
    bdir.mkdir()
    backup = bdir / "yti-20261216-010000.db"
    shutil.copyfile(live, backup)
    con = sqlite3.connect(live)  # live moves on after the backup
    con.execute("INSERT INTO research_groups (slug, name, created_by, created_at) VALUES ('u', 'U', 'user', '2026-12-02')")
    con.commit()
    con.close()
    before = {p: (_sha(p), p.stat().st_mtime_ns) for p in (live, backup)}
    rep = run_restore_test(None, live, REPO_ROOT, backup_dir=bdir)
    assert rep.backup == backup and rep.passed, format_report(rep)
    st = {c.name: c.status for c in rep.checks}
    assert st["Integrity"] == "PASS" and st["Migration revision"] == "PASS" and st["Backup unchanged"] == "PASS"
    assert st["Live database comparison"] == "PASS"
    counts = {t: (b, l) for t, b, l in rep.counts}
    assert counts["research_groups"][1] == counts["research_groups"][0] + 1
    assert {p: (_sha(p), p.stat().st_mtime_ns) for p in (live, backup)} == before
    assert sorted(x.name for x in bdir.iterdir()) == [backup.name]  # no -journal/-wal left next to it
    assert "RESULT: PASS" in format_report(rep)[-1]


def test_restore_test_skips_missing_live_db_without_creating_it(tmp_path):
    b = tmp_path / "yti-1.db"
    _make_db(b)
    live = tmp_path / "absent.db"
    rep = run_restore_test(b, live, REPO_ROOT)
    assert rep.passed and not live.exists()
    assert {c.name: c.status for c in rep.checks}["Live database comparison"] == "SKIP"


def test_restore_test_failures(tmp_path):
    assert not run_restore_test(None, None, REPO_ROOT, backup_dir=tmp_path).passed  # no backup at all
    junk = tmp_path / "yti-junk.db"
    junk.write_bytes(b"not a database" * 100)
    rep = run_restore_test(junk, None, REPO_ROOT)
    assert not rep.passed and junk.read_bytes() == b"not a database" * 100
    old = tmp_path / "yti-old.db"
    _make_db(old)
    con = sqlite3.connect(old)
    con.execute("UPDATE alembic_version SET version_num = 'zzz_unknown'")
    con.commit()
    con.close()
    rep = run_restore_test(old, None, REPO_ROOT)
    assert {c.name: c.status for c in rep.checks}["Migration revision"] == "FAIL" and not rep.passed
    live = tmp_path / "live.db"
    _make_db(live)
    assert not run_restore_test(live, live, REPO_ROOT).passed  # the live file is not a backup


def test_newest_backup_by_mtime(tmp_path):
    a, b = tmp_path / "yti-a.db", tmp_path / "yti-b.db"
    a.write_bytes(b"x")
    b.write_bytes(b"x")
    os.utime(a, (1_000_000, 1_000_000))
    (tmp_path / "other.db").write_bytes(b"x")
    assert newest_backup(tmp_path) == b and newest_backup(tmp_path / "none") is None


def test_cli_restore_test_runs_before_migrations(tmp_path):
    b = tmp_path / "yti-1.db"
    _make_db(b)
    live = tmp_path / "never.db"
    env = dict(os.environ, YTI_DATABASE_URL=f"sqlite:///{live}", YTI_BACKUP_DIR=str(tmp_path))
    r = subprocess.run([sys.executable, "-m", "backend.app.cli", "restore-test"], cwd=REPO_ROOT, env=env,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "RESULT: PASS" in r.stdout and not live.exists()
    r = subprocess.run([sys.executable, "-m", "backend.app.cli", "restore-test", "--backup",
                        str(tmp_path / "missing.db")], cwd=REPO_ROOT, env=env, capture_output=True, text=True)
    assert r.returncode == 1 and "RESULT: FAIL" in r.stdout and not live.exists()
