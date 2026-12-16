"""Phase A, A4: the daily run removes expired YouTube API data from existing backups automatically,
each file on a verified temporary copy. Temp files only: no real database or backup is opened."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.db import make_engine
from backend.app.migrate import upgrade_to_head
from backend.app.models import (
    Channel, ChannelGroupLink, ChannelProfile, Niche, ResearchGroup, ResearchNote, ResearchTopic, TopicEvidence,
    Video, utcnow,
)
from backend.app.services import backup as B
from backend.app.services.doctor import check_backups

from .test_backup import _seed, _url

OWNED = "UCz_Myes574ihap2wmMDd45Q"


def _rich_backup(path: Path) -> None:
    """A backup holding expired API data next to every kind of the owner's own data."""
    _seed(_url(path))
    eng = make_engine(_url(path))
    with Session(eng) as s:
        fut = Channel(youtube_channel_id=OWNED, title="FuturesTech", is_owned=True, classification="owned",
                      tracking_status="owned", niche_label="technology",
                      last_scanned_at=utcnow() - timedelta(days=45), added_at=utcnow() - timedelta(days=45))
        s.add_all([fut, Niche(name="technology")])
        s.flush()
        g = s.scalar(select(ResearchGroup).where(ResearchGroup.slug == "technology")) or ResearchGroup(
            slug="technology", name="Technology")
        s.add(g)
        s.flush()
        s.add_all([ChannelGroupLink(channel_id=fut.id, group_id=g.id, role="owned"),
                   ChannelProfile(channel_id=fut.id, purpose="my purpose"),
                   ResearchTopic(title="ai laptops", group_id=g.id)])
        s.flush()
        t = s.scalar(select(ResearchTopic))
        s.add(TopicEvidence(topic_id=t.id, kind="video", youtube_id="NEWVIDEO001", note="pinned"))
        s.commit()
    with eng.connect() as c:  # like a real backup: one self-contained file
        c.exec_driver_sql("PRAGMA journal_mode=DELETE")
    eng.dispose()
    assert not Path(str(path) + "-wal").exists()


def _titles(path: Path) -> list[str]:
    eng = make_engine(_url(path))
    with Session(eng) as s:
        out = list(s.scalars(select(Video.title)))
    eng.dispose()
    return out


def _age(path: Path, days: int) -> None:
    t = (datetime.now(timezone.utc) - timedelta(days=days)).timestamp()
    os.utime(path, (t, t))


def test_safe_prune_removes_expired_api_data_and_keeps_user_data(tmp_path):
    f = tmp_path / "yti-20261101-010000.db"
    _rich_backup(f)
    _age(f, 35)
    mtime = f.stat().st_mtime_ns
    before = B.user_data_fingerprint(f)
    r = B.safe_prune_file(f, 30)
    assert r["rewritten"] and r["stale_videos_deleted"] == 1 and r["snapshots_deleted"] == 1
    assert f.stat().st_mtime_ns == mtime                  # the backup keeps its own date
    assert not list(tmp_path.glob("*" + B.TMP_SUFFIX))
    assert B.user_data_fingerprint(f) == before          # every user row and owner-set column kept
    assert B.safe_prune_file(f, 30)["rewritten"] is False  # a second run finds nothing to remove
    assert "ZZ-STALE-VIDEO-TITLE-ZZ" not in _titles(f)
    eng = make_engine(_url(f))
    with Session(eng) as s:
        fut = s.scalar(select(Channel).where(Channel.youtube_channel_id == OWNED))
        assert fut.is_owned and fut.classification == "owned"
        assert s.get(ChannelProfile, fut.id).purpose == "my purpose"
        assert s.scalar(select(ResearchNote.body)) == "my own note"
    eng.dispose()


def test_failed_check_leaves_original_untouched(tmp_path, monkeypatch):
    f = tmp_path / "yti-20261101-010000.db"
    _rich_backup(f)
    raw = f.read_bytes()
    real = B.apply_retention_to_file

    def eats_user_data(path, days):  # a clean-up that would also delete a user's note
        out = real(path, days)
        import sqlite3
        c = sqlite3.connect(path)
        c.execute("DELETE FROM research_notes")
        c.commit()
        c.close()
        return out
    monkeypatch.setattr(B, "apply_retention_to_file", eats_user_data)
    with pytest.raises(B.SafePruneError, match="research_notes"):
        B.safe_prune_file(f, 30)
    assert f.read_bytes() == raw
    assert not list(tmp_path.glob("*" + B.TMP_SUFFIX))


def test_integrity_failure_and_corrupt_file_leave_original(tmp_path, monkeypatch):
    bad = tmp_path / "yti-20261101-020000.db"
    bad.write_bytes(b"not a database at all" * 100)
    raw = bad.read_bytes()
    with pytest.raises(B.SafePruneError):
        B.safe_prune_file(bad, 30)
    assert bad.read_bytes() == raw
    good = tmp_path / "yti-20261101-030000.db"
    _rich_backup(good)
    raw = good.read_bytes()
    monkeypatch.setattr(B, "_integrity", lambda p: (_ for _ in ()).throw(B.SafePruneError("integrity check failed")))
    with pytest.raises(B.SafePruneError, match="integrity"):
        B.safe_prune_file(good, 30)
    assert good.read_bytes() == raw


def test_backup_with_wal_sidecar_is_left_alone(tmp_path):
    f = tmp_path / "yti-20261101-010000.db"
    _rich_backup(f)
    raw = f.read_bytes()
    Path(str(f) + "-wal").write_bytes(b"")
    with pytest.raises(B.SafePruneError, match="-wal"):
        B.safe_prune_file(f, 30)
    assert f.read_bytes() == raw


def test_live_database_is_never_touched(tmp_path):
    f = tmp_path / "yti-live.db"
    _rich_backup(f)
    raw = f.read_bytes()
    with pytest.raises(B.SafePruneError, match="live database"):
        B.safe_prune_file(f, 30, live_db=f)
    assert f.read_bytes() == raw


def test_auto_prune_folder_one_failure_does_not_stop_others_and_writes_status(tmp_path):
    bdir = tmp_path / "backups"
    bdir.mkdir()
    good, bad = bdir / "yti-20261101-010000.db", bdir / "yti-20261102-010000.db"
    _rich_backup(good)
    bad.write_bytes(b"garbage" * 50)
    r = B.auto_prune_backups(bdir, retention_days=30)
    assert good.name in r.cleaned and bad.name in r.failed
    assert bad.read_bytes() == b"garbage" * 50 and good.exists()
    st = json.loads((bdir / B.STATUS_FILE).read_text(encoding="utf-8"))
    assert st["cleaned"] == [good.name] and bad.name in st["failed"]
    assert sorted(p.name for p in bdir.glob("yti-*.db")) == [good.name, bad.name]  # nothing deleted


def test_daily_run_cleans_backups_only_when_enabled(tmp_path, session):
    from backend.app.services.automation import run_daily
    bdir = tmp_path / "backups"
    bdir.mkdir()
    f = bdir / "yti-20261101-010000.db"
    _rich_backup(f)
    off = get_settings().model_copy(update={"auto_prune_backups": False})
    out = run_daily(session, None, off, backup_dir=bdir)
    assert out["steps"]["backup_retention"]["status"] == "skipped"
    assert "ZZ-STALE-VIDEO-TITLE-ZZ" in _titles(f)
    on = get_settings().model_copy(update={"auto_prune_backups": True})
    out = run_daily(session, None, on)  # no folder given (dashboard button, live check): nothing touched
    assert out["steps"]["backup_retention"]["status"] == "skipped"
    out = run_daily(session, None, on, backup_dir=bdir)
    step = out["steps"]["backup_retention"]
    assert step["status"] == "succeeded" and f.name in step["cleaned"]
    assert "ZZ-STALE-VIDEO-TITLE-ZZ" not in _titles(f)


def test_doctor_reports_automatic_cleanup(tmp_path):
    now = datetime.now(timezone.utc)
    bdir = tmp_path / "b"
    bdir.mkdir()
    old = bdir / "yti-20261001-010000.db"
    _rich_backup(old)
    _age(old, 40)
    by = lambda cs: {c.name: c for c in cs}
    c = by(check_backups(tmp_path, now, bdir, auto_prune=True))
    assert c["Backup clean-up"].status == "WARN" and "not run" in c["Backup clean-up"].detail
    B.auto_prune_backups(bdir, retention_days=30)
    c = by(check_backups(tmp_path, now, bdir, auto_prune=True))
    assert c["Backup clean-up"].status == "PASS" and "Old backups" not in c
    (bdir / "yti-20261002-010000.db").write_bytes(b"junk")
    B.auto_prune_backups(bdir, retention_days=30)
    c = by(check_backups(tmp_path, now, bdir, auto_prune=True))
    assert c["Backup clean-up"].status == "WARN" and "yti-20261002-010000.db" in c["Backup clean-up"].detail
    c = by(check_backups(tmp_path, now, bdir, auto_prune=False))
    assert c["Old backups"].status == "WARN" and "YTI_AUTO_PRUNE_BACKUPS=false" in c["Old backups"].detail


def test_replace_retries_a_briefly_locked_file(tmp_path, monkeypatch):
    """Windows can hold a just-written file for a moment (WinError 32); the swap retries."""
    import os as _os

    src, dst = tmp_path / "a.tmp", tmp_path / "a.db"
    src.write_bytes(b"new")
    dst.write_bytes(b"old")
    calls = {"n": 0}
    real = _os.replace

    def flaky(a, b):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise PermissionError(32, "The process cannot access the file")
        return real(a, b)

    monkeypatch.setattr(B.os, "replace", flaky)
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    B._replace_retry(src, dst)
    assert dst.read_bytes() == b"new" and not src.exists() and calls["n"] == 3
