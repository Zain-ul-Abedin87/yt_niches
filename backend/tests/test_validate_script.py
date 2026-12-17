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
    assert "[PASS] User-data export (version 3)" in text
    assert "[PASS] Your database was not changed by stages 1-3" in text
    assert re.search(r"\[PASS\] \d+ pages load", text)
    # 17 Dec release checklist: SHA-256 fingerprint before/after, read-only legacy check, retention preview
    fp = hashlib.sha256(db.read_bytes()).hexdigest()[:16]
    assert f"[INFO] SHA-256 of your database before: {fp}" in text
    assert f"[PASS] SHA-256 of your database after stages 1-4: {fp} (same as before)" in text
    assert "[PASS] Read-only legacy niche check" in text
    assert "[PASS] 30-day rule preview on a temporary copy" in text and "nothing was deleted" in text
    assert "[PASS] Backup clean-up preview" in text and "yti-20261215-0900.db" in text
    assert "Stage 5" not in text and "Stage 6" not in text and "Stage 7" not in text
    assert _md5(db) == before_db
    assert sorted(x.name for x in backups.iterdir()) == before_backups
    with sqlite3.connect(db) as con:
        assert con.execute("select version_num from alembic_version").fetchone()[0] == "c2e4a6b8d0f1"


# ---- 16 Dec 2026 Windows run follow-up: failure list, diagnostic log, pending setup, gating, redaction ----
def _load_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("yti_validate", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_redaction_removes_credentials():
    V = _load_module()
    text = ("key AIzaSyA1234567890abcdefghijklmnopqrstu and ya29.a0AfH6SMBxyz refresh 1//0gabcdefghijklmnopqrstuv "
            'secret GOCSPX-abc123 {"refresh_token": "1//abc-SECRET-xyz", "client_secret": "s3cr3tvalue"} '
            "YTI_YOUTUBE_API_KEY=plainvalue99")
    out = V.redact(text)
    for leaked in ("AIzaSyA1234567890", "ya29.a0AfH6", "1//0gabcdef", "GOCSPX-abc123", "SECRET-xyz", "s3cr3tvalue",
                   "plainvalue99"):
        assert leaked not in out, leaked
    assert out.count("[REDACTED]") >= 7
    # ordinary words are left alone
    assert V.redact("token folder: data/oauth (protection: Windows DPAPI)") == \
        "token folder: data/oauth (protection: Windows DPAPI)"


def test_every_failed_test_is_listed_from_junit(tmp_path):
    V = _load_module()
    cases = "".join(f'<testcase classname="backend.tests.test_x" name="test_{i}"><failure message="m"/></testcase>'
                    for i in range(22))
    (tmp_path / "j.xml").write_text(f'<testsuites><testsuite>{cases}<testcase classname="backend.tests.test_y" '
                                    f'name="ok"/></testsuite></testsuites>')
    names = V.failed_tests_from_junit(tmp_path / "j.xml")
    assert len(names) == 22 and names[0] == "backend/tests/test_x.py::test_0"


def test_stage_tests_writes_full_tracebacks_and_lists_all(tmp_path, monkeypatch):
    V = _load_module()
    cases = "".join(f'<testcase classname="backend.tests.test_x" name="test_{i}"><failure/></testcase>'
                    for i in range(20))

    def fake_run(args, env=None, timeout=0):
        junit = next(a for a in args if a.startswith("--junitxml="))[len("--junitxml="):]
        Path(junit).write_text(f"<testsuites><testsuite>{cases}</testsuite></testsuites>")
        return 1, "Traceback (most recent call last):\n  api_key=AIzaSyA1234567890abcdefghijklmnop\n" \
                  "=== 20 failed, 400 passed in 3.00s ==="
    monkeypatch.setattr(V, "run", fake_run)
    r = V.Report(None)
    assert V.stage_tests(r, tmp_path, "stamp") is False
    text = "\n".join(r.lines)
    assert "20 failed tests (all of them)" in text and "test_x.py::test_19" in text
    diag = tmp_path / "pytest-failures-stamp.txt"
    assert diag.exists() and str(diag) in text
    assert "Traceback" in diag.read_text() and "AIzaSyA1234567890" not in diag.read_text()


def test_unregistered_scheduler_is_not_yet_not_fail():
    V = _load_module()
    assert V.is_pending_setup({"name": "Scheduled task", "status": "FAIL", "detail": "'yti-daily' is not registered"})
    assert not V.is_pending_setup({"name": "Scheduled task", "status": "FAIL", "detail": "registered but disabled"})
    assert not V.is_pending_setup({"name": "Database", "status": "FAIL", "detail": "not registered"})


def test_writing_stages_are_blocked_after_a_genuine_failure(tmp_path, monkeypatch):
    V = _load_module()
    called = []
    monkeypatch.setattr(V, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(V, "stage_setup", lambda r: r.row(V.FAIL, "Policy flags off", "ON"))
    monkeypatch.setattr(V, "stage_tests", lambda r, d, s: True)
    monkeypatch.setattr(V, "stage_copy", lambda r, t: None)
    for name in ("stage_migrate", "stage_live", "stage_daily"):
        monkeypatch.setattr(V, name, lambda *a, _n=name: called.append(_n))
    code = V.main(["--migrate", "--live-check", "--daily-run", "--no-save"])
    assert code == 1 and called == []


def test_skip_tests_cannot_unlock_writes_without_a_passing_run(tmp_path, monkeypatch):
    V = _load_module()
    called = []
    monkeypatch.setattr(V, "STATE_FILE", tmp_path / "state.json")  # no passing run recorded
    monkeypatch.setattr(V, "stage_setup", lambda r: r.row(V.PASS, "ok"))
    monkeypatch.setattr(V, "stage_copy", lambda r, t: None)
    monkeypatch.setattr(V, "stage_migrate", lambda r: called.append("migrate"))
    V.main(["--skip-tests", "--migrate", "--no-save"])
    assert called == []


def test_scheduler_reminder_waits_for_a_passing_daily_run():
    V = _load_module()
    r = V.Report(None)
    V.stage_reminders(r, type("A", (), {"daily_run": False})(), {})
    assert any("blocked until a manual daily run passes" in ln for ln in r.lines)
    r = V.Report(None)
    V.stage_reminders(r, type("A", (), {"daily_run": True})(), {"daily_run_passed": "2026-12-17 09:20"})
    assert any("you can now register it" in ln for ln in r.lines)
