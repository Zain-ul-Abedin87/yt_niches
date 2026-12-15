"""Backups: consistent copy in WAL mode; the explicit prune (keep-N, 30-day rule inside backups)."""
import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.config import REPO_ROOT
from backend.app.db import make_engine
from backend.app.migrate import upgrade_to_head
from backend.app.models import Channel, ChannelSnapshot, ResearchNote, Video, utcnow
from backend.app.services.backup import apply_retention_to_file, create_snapshot, prune_backups, sqlite_path
from backend.app.services.collection import STALE_TITLE

CID = "UC" + "b" * 22


def _url(p: Path) -> str:
    return f"sqlite:///{p.as_posix()}"


def _seed(url: str) -> None:
    upgrade_to_head(url)
    eng = make_engine(url)
    with Session(eng) as s:
        ch = Channel(youtube_channel_id=CID, title="Real title", is_owned=False, tracking_status="tracked",
                     niche_label="firearms", last_scanned_at=utcnow() - timedelta(days=40),
                     added_at=utcnow() - timedelta(days=40))
        s.add(ch)
        s.flush()
        s.add_all([
            ChannelSnapshot(channel_id=ch.id, collected_at=utcnow() - timedelta(days=40), subscriber_count=10),
            ChannelSnapshot(channel_id=ch.id, collected_at=utcnow() - timedelta(days=2), subscriber_count=20),
            ResearchNote(subject_type="channel", subject_id=ch.id, kind="note", body="my own note"),
            # stale video (deleted by the rule) next to a fresh one, so its page survives the delete
            Video(youtube_video_id="OLDVIDEO001", channel_id=ch.id, title="ZZ-STALE-VIDEO-TITLE-ZZ",
                  last_updated_at=utcnow() - timedelta(days=40)),
            Video(youtube_video_id="NEWVIDEO001", channel_id=ch.id, title="fresh video",
                  last_updated_at=utcnow() - timedelta(days=1)),
        ])
        s.commit()
    eng.dispose()


def _read(p: Path):
    eng = make_engine(_url(p))
    with Session(eng) as s:
        ch = s.scalar(select(Channel))
        subs = sorted(s.scalars(select(ChannelSnapshot.subscriber_count)))
        notes = s.scalar(select(func.count(ResearchNote.id)))
        out = (ch.title, ch.niche_label, subs, notes)
    eng.dispose()
    return out


def test_backup_applies_30_day_rule_and_keeps_user_data(tmp_path):
    db = tmp_path / "yti.db"
    _seed(_url(db))
    snap = create_snapshot(_url(db), tmp_path / "b")
    assert _read(snap)[2] == [10, 20]        # a new backup is an exact copy; nothing is cleaned on creation
    r = prune_backups(tmp_path / "b", retention_days=30)
    r.created = snap.name
    assert not r.errors
    title, niche, subs, notes = _read(tmp_path / "b" / r.created)
    assert subs == [20]                      # the 40-day-old statistic is gone from the backup
    assert title == STALE_TITLE              # API metadata older than 30 days scrubbed
    assert niche == "firearms" and notes == 1  # owner's own data kept
    assert r.retention[r.created]["snapshots_deleted"] == 1
    # deleted rows don't survive in free pages
    assert r.retention[r.created]["stale_videos_deleted"] == 1
    raw = (tmp_path / "b" / r.created).read_bytes()
    assert b"ZZ-STALE-VIDEO-TITLE-ZZ" not in raw and b"fresh video" in raw
    assert not (tmp_path / "b" / (r.created + "-wal")).exists()


def test_existing_backups_are_cleaned_and_old_ones_beyond_keep_removed(tmp_path):
    bdir = tmp_path / "b"
    bdir.mkdir()
    for stamp in ("20261201-010000", "20261202-010000", "20261203-010000"):
        _seed(_url(bdir / f"yti-{stamp}.db"))
    import os
    for i, stamp in enumerate(("20261201-010000", "20261202-010000", "20261203-010000")):
        os.utime(bdir / f"yti-{stamp}.db", (1_700_000_000 + i, 1_700_000_000 + i))
    r = prune_backups(bdir, keep=2, retention_days=30)
    assert r.removed_old == ["yti-20261201-010000.db"]
    assert sorted(r.retention) == ["yti-20261202-010000.db", "yti-20261203-010000.db"]
    for name in r.retention:
        assert _read(bdir / name)[2] == [20]


def test_older_schema_backup_is_upgraded_then_cleaned(tmp_path):
    old = tmp_path / "yti-20261101-000000.db"
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "database" / "migrations"))
    cfg.attributes["skip_logging_config"] = True
    cfg.attributes["url"] = _url(old)
    command.upgrade(cfg, "ffd926bff12e")  # Phase 1 schema, before discovery tables existed
    con = sqlite3.connect(old)
    assert "discovery_hits" not in {r[0] for r in con.execute("select name from sqlite_master")}
    con.close()
    out = apply_retention_to_file(old, 30)
    assert "discovery_hits_deleted" in out
    con = sqlite3.connect(old)
    assert "discovery_hits" in {r[0] for r in con.execute("select name from sqlite_master")}
    con.close()


def test_backup_includes_commits_still_in_wal(tmp_path):
    db = tmp_path / "yti.db"
    upgrade_to_head(_url(db))
    eng = make_engine(_url(db))  # WAL mode
    conn = eng.connect()
    conn.exec_driver_sql("PRAGMA wal_autocheckpoint=0")
    conn.exec_driver_sql(
        "INSERT INTO research_notes (subject_type, kind, body, created_by, created_at) "
        "VALUES ('general', 'note', 'only in wal', 'user', CURRENT_TIMESTAMP)")
    conn.commit()
    assert (tmp_path / "yti.db-wal").stat().st_size > 0
    snap = create_snapshot(_url(db), tmp_path / "b")
    conn.close()
    eng.dispose()
    con = sqlite3.connect(snap)
    assert con.execute("select body from research_notes").fetchall() == [("only in wal",)]
    con.close()


def test_sqlite_path_rejects_non_files():
    with pytest.raises(ValueError):
        sqlite_path("sqlite:///:memory:")
    with pytest.raises(ValueError):
        sqlite_path("postgresql://x/y")
