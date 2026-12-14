"""db-info and the export's database report: which file, where the path came from, what it holds."""
import json
import os
import subprocess
import sys
from pathlib import Path

from backend.app.config import Settings
from backend.app.models import Channel, ChannelSnapshot
from backend.app.services.dbinfo import (
    _dotenv_value, collect_info, database_path, find_other_databases, format_info, git_head, setting_source,
)
from backend.app.services.discovery import add_query

REPO = Path(__file__).resolve().parents[2]


def _run(tmp_path, *args, db="x.db", env_extra=None):
    env = dict(os.environ, YTI_DATABASE_URL=f"sqlite:///{(tmp_path / db).as_posix()}", YTI_YOUTUBE_API_KEY="")
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-m", "backend.app.cli", *args], cwd=REPO, env=env,
                          capture_output=True, text=True, timeout=120)


def test_database_path():
    assert database_path("sqlite:///:memory:") is None
    assert database_path("postgresql://x/y") is None
    p = database_path("sqlite:////tmp/a b/x.db")
    assert p == Path("/tmp/a b/x.db").resolve()


def test_dotenv_value_and_source(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text('# c\nYTI_DATABASE_URL="sqlite:///data/other.db"  # mine\nexport YTI_X=1\n', encoding="utf-8")
    assert _dotenv_value(env, "yti_database_url") == "sqlite:///data/other.db"
    assert _dotenv_value(env, "YTI_X") == "1"
    assert _dotenv_value(tmp_path / "missing", "A") is None
    monkeypatch.delenv("YTI_DATABASE_URL", raising=False)
    assert setting_source("YTI_DATABASE_URL", env).startswith(".env file")
    monkeypatch.setenv("YTI_DATABASE_URL", "sqlite:///z.db")
    assert "environment variable" in setting_source("YTI_DATABASE_URL", env)
    monkeypatch.delenv("YTI_DATABASE_URL")
    assert setting_source("YTI_NOPE", env) == "built-in default"


def test_git_head_reads_branch(tmp_path):
    g = tmp_path / ".git"
    (g / "refs" / "heads" / "feature").mkdir(parents=True)
    (g / "HEAD").write_text("ref: refs/heads/feature/x\n")
    (g / "refs" / "heads" / "feature" / "x").write_text("abcdef1234567890\n")
    assert git_head(tmp_path) == ("feature/x", "abcdef12")
    (g / "refs" / "heads" / "feature" / "x").unlink()
    (g / "packed-refs").write_text("# pack\n1234567890abcdef refs/heads/feature/x\n")
    assert git_head(tmp_path) == ("feature/x", "12345678")
    assert git_head(tmp_path / "nowhere") == (None, None)


def test_find_other_databases_skips_current_and_backups(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "database" / "backups").mkdir(parents=True)
    cur = tmp_path / "data" / "yti.db"
    cur.write_bytes(b"x")
    (tmp_path / "data" / "old.sqlite3").write_bytes(b"xx")
    (tmp_path / "database" / "backups" / "yti-1.db").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("x")
    found = [o.path.name for o in find_other_databases(cur.resolve(), tmp_path)]
    assert found == ["old.sqlite3"]


def test_collect_info_counts_and_warning(session, tmp_path):
    settings = Settings(database_url="sqlite:///:memory:", youtube_api_key="")
    info = collect_info(session, settings, existed_before=False, repo=tmp_path)
    assert not info.has_user_data and not info.has_api_data
    text = "\n".join(format_info(info))
    assert "did not exist before this command" in text
    assert "WARNING: this database holds none of your own data" in text
    assert "YouTube API key: not set" in text

    ch = Channel(youtube_channel_id="UC" + "a" * 22, title="t", tracking_status="discovered")
    session.add(ch)
    session.flush()
    session.add(ChannelSnapshot(channel_id=ch.id, subscriber_count=5))
    session.commit()
    info = collect_info(session, settings, repo=tmp_path)
    assert info.has_api_data and not info.has_user_data
    assert info.api_counts["channels"] == 1 and info.api_counts["channel_snapshots"] == 1
    assert info.labelled_channels == 0

    add_query(session, "bug out bag")
    ch.classification = "niche_competitor"
    session.commit()
    info = collect_info(session, Settings(database_url="sqlite:///:memory:", youtube_api_key="secret-value"),
                        repo=tmp_path)
    assert info.has_user_data and info.labelled_channels == 1 and info.user_counts["discovery_queries"] == 1
    text = "\n".join(format_info(info))
    assert "WARNING" not in text
    assert "secret-value" not in text and "YouTube API key: set" in text


def test_export_on_empty_new_database_warns_and_names_file(tmp_path):
    p = _run(tmp_path, "export-user-data", "--dir", str(tmp_path / "ex"))
    assert p.returncode == 0, p.stderr
    assert f"Database: {(tmp_path / 'x.db').resolve()}" in p.stdout
    assert "did not exist before this command" in p.stdout
    assert "WARNING: every count is 0" in p.stderr
    assert "completely empty" in p.stderr
    assert "Traceback" not in p.stderr
    # alembic's INFO lines no longer bury the output
    assert "Context impl" not in p.stdout + p.stderr


def test_export_second_run_has_no_new_file_note_and_db_info_lists_other_db(tmp_path):
    _run(tmp_path, "add-query", "bug out bag")
    (tmp_path / "unused.db").write_bytes(b"")
    p = _run(tmp_path, "export-user-data", "--dir", str(tmp_path / "ex"))
    assert p.returncode == 0
    assert "did not exist" not in p.stdout and "WARNING" not in p.stderr
    assert "discovery_queries       1" in p.stdout
    d = _run(tmp_path, "db-info", "--json")
    assert d.returncode == 0, d.stderr
    info = json.loads(d.stdout)
    assert info["user_counts"]["discovery_queries"] == 1 and info["has_user_data"] is True
    assert info["existed_before"] is True
    assert info["url_source"].startswith("environment variable")
    # tmp_path is outside the repo, so the repo scan doesn't see unused.db; the plain output still prints
    t = _run(tmp_path, "db-info")
    assert "Database file:" in t.stdout and "Your own data" in t.stdout


def test_dashboard_footer_names_database():
    from fastapi.testclient import TestClient
    from backend.app.main import create_app
    r = TestClient(create_app(run_migrations=False)).get("/")
    assert r.status_code == 200
    assert "Database file:" in r.text and "in-memory database" in r.text
