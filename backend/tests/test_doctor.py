"""doctor: read-only setup checks, each with its fix. Nothing here touches the real setup."""
import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone

from backend.app.config import REPO_ROOT, Settings
from backend.app.migrate import upgrade_to_head
from backend.app.services import doctor
from backend.app.services.doctor import (
    check_backups, check_database, check_env, check_mcp, check_python, check_scheduled_task, format_checks,
)

KEY = "AIza" + "x" * 35
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


def _settings(**kw):
    base = dict(_env_file=None, youtube_api_key=KEY, local_utc_offset_hours=5)
    return Settings(**(base | kw))


def _by(checks):
    return {c.name: c for c in checks}


def test_env_checks_never_print_the_key():
    c = _by(check_env(_settings(), REPO_ROOT))
    assert c["YouTube API key"].status == "PASS" and KEY not in c["YouTube API key"].detail
    assert c["Local time offset"].status == "PASS"
    c = _by(check_env(_settings(youtube_api_key="", local_utc_offset_hours=0, derived_metrics_approved=True,
                                llm_enabled=True), REPO_ROOT))
    assert c["YouTube API key"].status == "FAIL" and "YTI_YOUTUBE_API_KEY" in c["YouTube API key"].fix
    assert c["Local time offset"].status == "WARN" and "=5" in c["Local time offset"].fix
    assert c["Derived metrics flag"].status == "WARN" and c["Local LLM flag"].status == "WARN"
    assert _by(check_env(_settings(youtube_api_key="short"), REPO_ROOT))["YouTube API key"].status == "WARN"
    assert check_python((3, 10, 1))[0].status == "FAIL"
    assert check_python((3, 12, 10), "a", "a")[1].status == "WARN"


def test_database_checks_are_read_only(tmp_path):
    db = tmp_path / "d.db"
    url = f"sqlite:///{db}"
    c = _by(check_database(_settings(database_url=url), REPO_ROOT, NOW))
    assert c["Database file"].status == "FAIL" and "init-db" in c["Database file"].fix
    assert not db.exists()  # the check created nothing
    upgrade_to_head(url)
    c = _by(check_database(_settings(database_url=url), REPO_ROOT, NOW))
    assert c["Migrations"].status == "PASS" and c["Last daily run"].status == "WARN"
    con = sqlite3.connect(db)
    con.execute("INSERT INTO research_jobs (job_type, status, started_at, quota_units_used, items_processed) "
                "VALUES ('daily', 'succeeded', ?, 0, 0)", ((NOW - timedelta(hours=3)).isoformat(),))
    con.execute("UPDATE alembic_version SET version_num = 'old0001'")
    con.commit()
    con.close()
    c = _by(check_database(_settings(database_url=url), REPO_ROOT, NOW))
    assert c["Last daily run"].status == "PASS" and "3 h ago" in c["Last daily run"].detail
    assert c["Migrations"].status == "WARN" and "init-db" in c["Migrations"].fix
    c = _by(check_database(_settings(database_url=url), REPO_ROOT, NOW + timedelta(days=3)))
    assert c["Last daily run"].status == "WARN"


def test_backups(tmp_path):
    c = _by(check_backups(tmp_path, NOW))
    assert c["Database backups"].status == "WARN" and "backup" in c["Database backups"].fix
    (tmp_path / "database" / "backups").mkdir(parents=True)
    f = tmp_path / "database" / "backups" / "yti-1.db"
    f.write_bytes(b"x")
    os.utime(f, (NOW.timestamp() - 3600, NOW.timestamp() - 3600))
    assert _by(check_backups(tmp_path, NOW))["Database backups"].status == "PASS"
    assert _by(check_backups(tmp_path, NOW + timedelta(days=5)))["Database backups"].status == "WARN"


def test_scheduled_task_on_windows():
    assert check_scheduled_task("linux")[0].status == "SKIP"
    here = str(REPO_ROOT)
    def runner(out, code=0):
        return lambda cmd: (code, out)
    three = (f"TRIGGER 2026-12-15T09:15:00\nTRIGGER 2026-12-15T13:30:00\nTRIGGER 2026-12-15T19:00:00\n"
             f"ACTION -NoProfile -File \"{here}\\scripts\\run_daily.ps1\" -IfNeeded\nSTATE Ready\n")
    c = check_scheduled_task("win32", runner(three))
    assert c[0].status == "PASS" and "09:15, 13:30, 19:00" in c[0].detail and len(c) == 1
    one = f"TRIGGER 2026-12-15T09:15:00\nACTION -File \"{here}\\scripts\\run_daily.ps1\"\nSTATE Ready\n"
    c = check_scheduled_task("win32", runner(one))
    assert c[0].status == "WARN" and "-RetryTimes" in c[0].fix and c[1].status == "WARN"
    c = check_scheduled_task("win32", runner(three.replace(here, "C:\\elsewhere")))
    assert c[1].status == "FAIL"
    assert check_scheduled_task("win32", runner(three.replace("Ready", "Disabled")))[0].status == "FAIL"
    c = check_scheduled_task("win32", runner("not found", 1))
    assert c[0].status == "FAIL" and "register_task.ps1" in c[0].fix


def test_mcp_registration(tmp_path):
    assert _by(check_mcp(REPO_ROOT, tmp_path))["MCP registration"].status == "SKIP"
    (tmp_path / ".claude.json").write_text(json.dumps(
        {"projects": {str(REPO_ROOT): {"mcpServers": {"yt-intelligence": {}}}}}))
    assert _by(check_mcp(REPO_ROOT, tmp_path))["MCP registration"].status == "PASS"
    (tmp_path / ".claude.json").write_text(json.dumps({"projects": {"/other": {"mcpServers": {"yt-intelligence": {}}}}}))
    assert _by(check_mcp(REPO_ROOT, tmp_path))["MCP registration"].status == "WARN"


def test_format_and_cli(tmp_path):
    lines = format_checks([doctor.Check("A", "PASS", "ok"), doctor.Check("B", "FAIL", "bad", "do x")])
    assert lines[2].strip() == "Fix: do x" and "1 FAIL, 0 WARN. Fix the FAIL lines first." in lines[-1]
    assert format_checks([doctor.Check("A", "PASS", "ok")])[-1] == "All checks passed."
    db = tmp_path / "cli.db"
    env = dict(os.environ, YTI_DATABASE_URL=f"sqlite:///{db}", YTI_YOUTUBE_API_KEY=KEY)
    r = subprocess.run([sys.executable, "-m", "backend.app.cli", "doctor"], cwd=REPO_ROOT, env=env,
                       capture_output=True, text=True)
    assert r.returncode == 1 and "FAIL  Database file" in r.stdout and KEY not in r.stdout + r.stderr
    assert not db.exists()  # doctor runs before migrations and never creates the database
    r = subprocess.run([sys.executable, "-m", "backend.app.cli", "doctor", "--json"], cwd=REPO_ROOT, env=env,
                       capture_output=True, text=True)
    assert any(c["name"] == "YouTube API key" and c["status"] == "PASS" for c in json.loads(r.stdout))


def test_backups_check_uses_backup_dir_and_flags_old_backups(tmp_path):
    import os
    bdir = tmp_path / "elsewhere"
    bdir.mkdir()
    old, new = bdir / "yti-20261001-010000.db", bdir / "yti-20261215-010000.db"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    os.utime(old, ((NOW - timedelta(days=40)).timestamp(),) * 2)
    os.utime(new, ((NOW - timedelta(hours=1)).timestamp(),) * 2)
    before = {p.name: p.stat().st_mtime_ns for p in bdir.iterdir()}
    c = _by(check_backups(tmp_path, NOW, bdir))
    assert c["Database backups"].status == "PASS"
    assert c["Old backups"].status == "WARN" and "1 backup(s)" in c["Old backups"].detail
    assert "--apply only when you decide" in c["Old backups"].fix
    assert {p.name: p.stat().st_mtime_ns for p in bdir.iterdir()} == before  # the check only reads
    os.utime(old, ((NOW - timedelta(days=3)).timestamp(),) * 2)
    assert "Old backups" not in _by(check_backups(tmp_path, NOW, bdir))
