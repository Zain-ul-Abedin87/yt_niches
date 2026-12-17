"""fix-ownership safety (owner's request 2026-12-15, gaps G1-G4).

G1  niches fix-ownership creates go in their research group; niches no owned channel uses stay global.
G2  every real ownership/classification change is written to review history, once.
G3  a database with data is backed up before any migration; a failed backup stops everything.
G4  making a backup never changes, migrates, VACUUMs or deletes an existing backup file.

All file databases live in pytest's tmp_path; YTI_BACKUP_DIR keeps CLI backups out of the repo.
No YouTube API calls.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.db import make_engine
from backend.app.migrate import MigrationBlocked, database_state, head_revision, safe_upgrade_to_head, upgrade_to_head
from backend.app.models import (Channel, ChannelGroupLink, ChannelProfile, ChannelRelationship, ChannelReviewEvent,
                                ChannelSnapshot, DiscoveryEvent, DiscoveryQuery, Niche, ResearchGroup, Video, utcnow)
from backend.app.services import backup as backup_mod
from backend.app.services import groups as G
from backend.app.services.backup import BackupFailed, create_snapshot, plan_prune
from backend.app.services.discovery import add_query
from backend.app.services.ownership_fix import apply_ownership_fix, format_plan, plan_ownership_fix
from backend.tests.subprocess_utf8 import run_cli

REPO_ROOT = Path(__file__).resolve().parents[2]
SPZ, TSL, FUT = "UC3mTsRpmU2NX3nlN2x1ojSA", "UCjEnj2fYaflPDtcA5ZY-Rew", "UCz_Myes574ihap2wmMDd45Q"
RIVAL = "UC" + "r" * 22
OTHER = "UC" + "o" * 22
PRE_PHASE2 = "e5f7a9b1c3d4"  # the revision before research groups


def _url(p: Path) -> str:
    return f"sqlite:///{p.as_posix()}"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _upgrade_to(url: str, rev: str) -> None:
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "database" / "migrations"))
    cfg.attributes["skip_logging_config"] = True
    cfg.attributes["url"] = url
    command.upgrade(cfg, rev)


def _rev(path: Path) -> str | None:
    return database_state(_url(path))[1]


def _dump(path: Path) -> list[str]:
    c = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        return list(c.iterdump())
    finally:
        c.close()


def _old_backups(bdir: Path) -> dict[str, tuple[str, int]]:
    """Three existing backups (one at an older schema) and their hashes and mtimes."""
    bdir.mkdir(parents=True, exist_ok=True)
    for name, rev in (("yti-20261101-000000.db", "ffd926bff12e"), ("yti-20261201-000000.db", PRE_PHASE2),
                      ("yti-20261214-000000.db", "head")):
        _upgrade_to(_url(bdir / name), rev)
    return {p.name: (_sha(p), p.stat().st_mtime_ns) for p in sorted(bdir.iterdir())}


def _unchanged(bdir: Path, before: dict) -> None:
    for name, (sha, mtime) in before.items():
        p = bdir / name
        assert p.exists(), f"{name} was deleted"
        assert _sha(p) == sha, f"{name} was changed"
        assert p.stat().st_mtime_ns == mtime, f"{name} was rewritten"
        assert not Path(str(p) + "-wal").exists()


# ------------------------------------------------------------------ the owner's database, in miniature
def _seed_owner_state(s: Session) -> dict:
    """The state the owner's preview showed: SPZ and TSL owned (old niche labels) and already linked by the
    migration, FuturesTech still a creative reference with no link, a FuturesTech-as-reference relationship,
    a real competitor relationship, videos, statistics, discovery events, review history, a global niche."""
    G.ensure_default_groups(s)
    fs = G.get_group(s, "firearms-survival")
    now = utcnow()
    spz = Channel(youtube_channel_id=SPZ, title="Survival Pulse Zone", handle="@survivalpulsezone", is_owned=True,
                  tracking_status="owned", classification="owned", niche_label="firearms")
    tsl = Channel(youtube_channel_id=TSL, title="The Survival Legacy", handle="@thesurvivallegacy", is_owned=True,
                  tracking_status="owned", classification="owned", niche_label="survival")
    fut = Channel(youtube_channel_id=FUT, title="FuturesTech", handle="@futurestech", is_owned=False,
                  tracking_status="tracked", classification="creative_reference", niche_label=None)
    rival = Channel(youtube_channel_id=RIVAL, title="Gun Rival", is_owned=False, tracking_status="tracked",
                    classification="direct_competitor", niche_label="firearms", discovered_at=now)
    other = Channel(youtube_channel_id=OTHER, title="Garden Show", is_owned=False, tracking_status="discovered",
                    classification="unclassified", discovered_at=now)
    s.add_all([spz, tsl, fut, rival, other])
    s.flush()
    s.add(ChannelProfile(channel_id=fut.id, purpose="Creative reference, not a competitor (owner's brief)."))
    s.add_all([ChannelGroupLink(channel_id=spz.id, group_id=fs.id, role="owned", approved_by="migration"),
               ChannelGroupLink(channel_id=tsl.id, group_id=fs.id, role="owned", approved_by="migration"),
               ChannelGroupLink(channel_id=rival.id, group_id=fs.id, role="competitor", approved_by="migration")])
    s.add_all([ChannelRelationship(owned_channel_id=spz.id, other_channel_id=rival.id,
                                   relationship_type="direct_competitor"),
               ChannelRelationship(owned_channel_id=spz.id, other_channel_id=fut.id,
                                   relationship_type="creative_reference")])
    s.add_all([Video(youtube_video_id="VID00000001", channel_id=spz.id, title="lever gun"),
               Video(youtube_video_id="VID00000002", channel_id=fut.id, title="phone review"),
               ChannelSnapshot(channel_id=spz.id, collected_at=now - timedelta(days=1), subscriber_count=1200),
               ChannelSnapshot(channel_id=fut.id, collected_at=now - timedelta(days=1), subscriber_count=300),
               DiscoveryEvent(channel_id=rival.id, youtube_channel_id=RIVAL, method="legacy", was_new=True),
               DiscoveryEvent(channel_id=other.id, youtube_channel_id=OTHER, method="search", was_new=True),
               ChannelReviewEvent(channel_id=rival.id, field="group", old_value=None, new_value="firearms-survival:competitor",
                                  group_id=fs.id, reason="migration", changed_by="migration")])
    add_query(s, "vegetable garden tips", niche="gardening")  # global niche, nobody owns it
    s.commit()
    return {"spz": spz.id, "tsl": tsl.id, "fut": fut.id, "rival": rival.id, "other": other.id}


def _counts(s: Session) -> dict:
    return {m.__name__: s.scalar(select(func.count()).select_from(m))
            for m in (Channel, Video, ChannelSnapshot, DiscoveryEvent, ChannelRelationship, ChannelReviewEvent,
                      ChannelGroupLink, ResearchGroup)}


def _owned_links(s: Session) -> dict[str, list[tuple[str, str]]]:
    out = {}
    for yt in (SPZ, TSL, FUT):
        ch = s.scalar(select(Channel).where(Channel.youtube_channel_id == yt))
        out[yt] = sorted((l.group.slug, l.role) for l in G.links_of(s, [ch.id])[ch.id])
    return out


# ================================================================== G1 + G2 + idempotency (in memory)
def test_preview_shows_niche_groups_and_writes_nothing(session):
    _seed_owner_state(session)
    before = _counts(session)
    lines = format_plan(plan_ownership_fix(session), applied=False)
    text = "\n".join(lines)
    assert "Would create niche: firearms-survival (in research group firearms-survival)" in text
    assert "Would create niche: technology (in research group technology)" in text
    assert "Would: FuturesTech: add to research group technology as owned" in text
    assert "Would remove link" in text and "FuturesTech marked as creative_reference" in text
    session.rollback()
    assert _counts(session) == before


def test_apply_links_all_three_owned_channels_and_groups_new_niches(session):
    ids = _seed_owner_state(session)
    apply_ownership_fix(session, plan_ownership_fix(session))
    session.commit()
    assert _owned_links(session) == {SPZ: [("firearms-survival", "owned")], TSL: [("firearms-survival", "owned")],
                                     FUT: [("technology", "owned")]}
    for yt, niche in ((SPZ, "firearms-survival"), (TSL, "firearms-survival"), (FUT, "technology")):
        ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == yt))
        assert (ch.is_owned, ch.classification, ch.tracking_status, ch.niche_label) == (True, "owned", "owned", niche)
    niches = {n.name: (n.group.slug if n.group else None) for n in session.scalars(select(Niche))}
    assert niches["firearms-survival"] == "firearms-survival" and niches["technology"] == "technology"
    assert niches["gardening"] is None  # G1: a global niche is never pushed into a group
    # no duplicate links anywhere
    dup = session.execute(select(ChannelGroupLink.channel_id, ChannelGroupLink.group_id, func.count())
                          .group_by(ChannelGroupLink.channel_id, ChannelGroupLink.group_id)
                          .having(func.count() > 1)).all()
    assert dup == []


def test_group_filtering_after_fix(session):
    _seed_owner_state(session)
    apply_ownership_fix(session, plan_ownership_fix(session))
    session.commit()
    tech = G.get_group(session, "technology")
    fs = G.get_group(session, "firearms-survival")
    q_tech, _ = add_query(session, "budget phone review", niche="technology")
    q_fs, _ = add_query(session, "lever action rifle", niche="firearms-survival")
    q_global, _ = add_query(session, "raised bed garden", niche="gardening")
    session.commit()
    assert (q_tech.group_id, q_fs.group_id, q_global.group_id) == (tech.id, fs.id, None)
    tech_queries = set(session.scalars(select(DiscoveryQuery.query_text).where(DiscoveryQuery.group_id == tech.id)))
    assert tech_queries == {"budget phone review"}  # no firearms or global searches in the Technology scope
    assert G.owned_channels(session, tech)[0].youtube_channel_id == FUT
    assert {c.youtube_channel_id for c in G.owned_channels(session, fs)} == {SPZ, TSL}


def test_existing_ungrouped_niche_and_its_searches_join_the_group(session):
    from backend.app.services.discovery import get_or_create_niche
    _seed_owner_state(session)
    n = get_or_create_niche(session, "technology")  # made before groups existed: no group
    add_query(session, "laptop teardown", niche="technology")
    session.commit()
    plan = plan_ownership_fix(session)
    assert plan.niches_to_group == ["technology"]
    assert "Would put niche technology in research group technology" in format_plan(plan, applied=False)
    apply_ownership_fix(session, plan)
    session.commit()
    tech = G.get_group(session, "technology")
    assert session.get(Niche, n.id).group_id == tech.id
    assert session.scalar(select(DiscoveryQuery).where(DiscoveryQuery.query_text == "laptop teardown")).group_id == tech.id


def test_niche_already_in_another_group_is_reported_not_moved(session):
    from backend.app.services.discovery import get_or_create_niche
    _seed_owner_state(session)
    fs = G.get_group(session, "firearms-survival")
    get_or_create_niche(session, "technology", group_id=fs.id)
    session.commit()
    plan = plan_ownership_fix(session)
    assert any("Not changed; move it yourself" in n for n in plan.notes)
    apply_ownership_fix(session, plan)
    session.commit()
    assert session.scalar(select(Niche).where(Niche.name == "technology")).group_id == fs.id


def test_audit_history_records_each_real_change_once(session):
    ids = _seed_owner_state(session)
    apply_ownership_fix(session, plan_ownership_fix(session))
    session.commit()
    ev = session.scalars(select(ChannelReviewEvent).where(ChannelReviewEvent.changed_by == "fix-ownership")).all()
    fut = {(e.field, e.old_value, e.new_value) for e in ev if e.channel_id == ids["fut"]}
    assert ("is_owned", "False", "True") in fut
    assert ("classification", "creative_reference", "owned") in fut
    assert ("tracking_status", "tracked", "owned") in fut
    assert ("niche_label", None, "technology") in fut
    assert ("group", None, "technology:owned") in fut
    assert any(f == "profile_purpose" for f, _, _ in fut)
    spz = {(e.field, e.old_value, e.new_value) for e in ev if e.channel_id == ids["spz"]}
    assert ("niche_label", "firearms", "firearms-survival") in spz
    assert not any(f in ("is_owned", "classification", "tracking_status") for f, _, _ in spz)  # didn't change
    assert any(f == "relationship" and "FuturesTech" in (o or "") for f, o, _ in spz)
    tsl = {(e.field, e.old_value, e.new_value) for e in ev if e.channel_id == ids["tsl"]}
    # TSL had no profile yet, so its purpose is filled from the config: also a real change, logged once
    assert {f for f, _, _ in tsl} == {"niche_label", "profile_purpose"}
    assert ("niche_label", "survival", "firearms-survival") in tsl
    for e in ev:
        assert e.changed_at is not None and e.reason and "fix-ownership" in e.reason
        assert e.channel_id in (ids["spz"], ids["tsl"], ids["fut"])
    assert all(FUT in e.reason for e in ev if e.channel_id == ids["fut"] and e.field != "group")
    # the review history written before the fix is still there
    assert session.scalar(select(func.count()).select_from(ChannelReviewEvent)
                          .where(ChannelReviewEvent.changed_by == "migration")) == 1


def test_second_run_changes_nothing_and_logs_nothing(session):
    _seed_owner_state(session)
    apply_ownership_fix(session, plan_ownership_fix(session))
    session.commit()
    after_first = _counts(session)
    plan = plan_ownership_fix(session)
    assert not plan.has_work
    assert "Nothing to fix." in format_plan(plan, applied=False)
    apply_ownership_fix(session, plan)  # even if someone forces it
    session.commit()
    assert _counts(session) == after_first


def test_fix_preserves_unrelated_data(session):
    ids = _seed_owner_state(session)
    before = _counts(session)
    apply_ownership_fix(session, plan_ownership_fix(session))
    session.commit()
    after = _counts(session)
    for k in ("Channel", "Video", "ChannelSnapshot", "DiscoveryEvent", "ResearchGroup"):
        assert after[k] == before[k], k
    assert after["ChannelRelationship"] == before["ChannelRelationship"] - 1  # only the owned-to-owned one
    rel = session.scalars(select(ChannelRelationship)).all()
    assert [(r.owned_channel_id, r.other_channel_id, r.relationship_type) for r in rel] == \
        [(ids["spz"], ids["rival"], "direct_competitor")]
    assert after["ChannelGroupLink"] == before["ChannelGroupLink"] + 1  # FuturesTech's owned link
    rival = session.get(Channel, ids["rival"])
    assert (rival.is_owned, rival.classification, rival.niche_label) == (False, "direct_competitor", "firearms")
    assert [(l.group.slug, l.role) for l in G.links_of(session, [rival.id])[rival.id]] == \
        [("firearms-survival", "competitor")]


# ================================================================== G3: migration only after a backup
def test_fresh_database_migrates_without_a_backup(tmp_path):
    db, bdir = tmp_path / "new.db", tmp_path / "b"
    res = safe_upgrade_to_head(_url(db), bdir)
    assert res.migrated and res.backup is None and _rev(db) == head_revision()
    assert not bdir.exists() or list(bdir.iterdir()) == []


def test_current_database_is_not_touched_and_gets_no_backup(tmp_path):
    db, bdir = tmp_path / "yti.db", tmp_path / "b"
    upgrade_to_head(_url(db))
    sha, mtime = _sha(db), db.stat().st_mtime_ns
    res = safe_upgrade_to_head(_url(db), bdir)
    assert not res.migrated and res.backup is None
    assert (_sha(db), db.stat().st_mtime_ns) == (sha, mtime)
    assert not bdir.exists()


def test_older_database_is_backed_up_before_it_is_migrated(tmp_path):
    db, bdir = tmp_path / "yti.db", tmp_path / "b"
    _upgrade_to(_url(db), PRE_PHASE2)
    con = sqlite3.connect(db)
    con.execute("INSERT INTO research_notes (subject_type, kind, body, created_by, created_at) "
                "VALUES ('general', 'note', 'mine', 'user', CURRENT_TIMESTAMP)")
    con.commit()
    con.close()
    existing = _old_backups(bdir)
    res = safe_upgrade_to_head(_url(db), bdir, allow_migration=True)
    assert res.migrated and res.from_revision == PRE_PHASE2 and _rev(db) == head_revision()
    assert res.backup.name.startswith(f"yti-before-migration-{PRE_PHASE2}-")
    assert _rev(res.backup) == PRE_PHASE2  # the backup is the database as it was before the migration
    assert sqlite3.connect(res.backup).execute("select body from research_notes").fetchall() == [("mine",)]
    _unchanged(bdir, existing)  # G4: the migration's backup left the other backups alone


def _older_db_with_data(tmp_path):
    db = tmp_path / "yti.db"
    _upgrade_to(_url(db), PRE_PHASE2)
    con = sqlite3.connect(db)
    con.execute("INSERT INTO research_notes (subject_type, kind, body, created_by, created_at) "
                "VALUES ('general', 'note', 'mine', 'user', CURRENT_TIMESTAMP)")
    con.commit()
    con.close()
    return db


def test_startup_never_migrates_a_database_with_data_unasked(tmp_path, monkeypatch):
    """Audit F1: without the owner's `init-db --apply` (or YTI_AUTO_MIGRATE=true), a database that holds
    data and is behind the code is left exactly as it was, and no backup is made."""
    monkeypatch.delenv("YTI_AUTO_MIGRATE", raising=False)
    db, bdir = _older_db_with_data(tmp_path), tmp_path / "b"
    sha = _sha(db)
    with pytest.raises(MigrationBlocked) as exc:
        safe_upgrade_to_head(_url(db), bdir)
    assert "Nothing was changed" in str(exc.value) and "init-db --apply" in str(exc.value)
    assert _rev(db) == PRE_PHASE2 and _sha(db) == sha
    assert not bdir.exists()


def test_auto_migrate_setting_allows_startup_migration(tmp_path, monkeypatch):
    from backend.app.config import get_settings
    monkeypatch.setenv("YTI_AUTO_MIGRATE", "true")
    get_settings.cache_clear()
    try:
        db = _older_db_with_data(tmp_path)
        res = safe_upgrade_to_head(_url(db), tmp_path / "b")
        assert res.migrated and res.backup is not None and _rev(db) == head_revision()
    finally:
        monkeypatch.delenv("YTI_AUTO_MIGRATE")
        get_settings.cache_clear()


def test_cli_migrates_only_with_init_db_apply_and_db_info_only_reads(tmp_path):
    """Audit F1 and F2: db-info and init-db without --apply leave an older database alone;
    init-db --apply backs it up and migrates it."""
    db = _older_db_with_data(tmp_path)
    env = {**os.environ, "YTI_DATABASE_URL": _url(db), "YTI_BACKUP_DIR": str(tmp_path / "b")}
    env.pop("YTI_AUTO_MIGRATE", None)
    sha = _sha(db)
    for args in (("db-info",), ("init-db",)):
        r = run_cli(*args, env=env)
        assert r.returncode == 1, r.stdout + r.stderr
        assert "init-db --apply" in r.stderr
        assert _rev(db) == PRE_PHASE2 and _sha(db) == sha
    r = run_cli("init-db", "--apply", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "backup made first" in r.stderr and _rev(db) == head_revision()


def test_failed_backup_stops_the_migration(tmp_path):
    db = tmp_path / "yti.db"
    _upgrade_to(_url(db), PRE_PHASE2)
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x")  # the backup folder can't be created
    sha = _sha(db)
    with pytest.raises(MigrationBlocked) as exc:
        safe_upgrade_to_head(_url(db), blocker / "backups", allow_migration=True)
    assert "Nothing was changed" in str(exc.value)
    assert _rev(db) == PRE_PHASE2 and _sha(db) == sha
    # recovery: once a backup can be made, the same call migrates
    res = safe_upgrade_to_head(_url(db), tmp_path / "b", allow_migration=True)
    assert res.migrated and res.backup is not None and _rev(db) == head_revision()


def test_bad_copy_is_removed_and_stops_the_migration(tmp_path, monkeypatch):
    db, bdir = tmp_path / "yti.db", tmp_path / "b"
    _upgrade_to(_url(db), PRE_PHASE2)
    existing = _old_backups(bdir)

    def broken(src, dst):
        Path(dst).write_bytes(b"half a file")
        raise OSError("disk full")
    monkeypatch.setattr(backup_mod, "_copy", broken)
    with pytest.raises(MigrationBlocked):
        safe_upgrade_to_head(_url(db), bdir, allow_migration=True)
    assert _rev(db) == PRE_PHASE2
    assert sorted(p.name for p in bdir.iterdir()) == sorted(existing)  # the broken new file is gone
    _unchanged(bdir, existing)


# ================================================================== G4: backups are independent
def test_snapshot_is_independent_and_never_overwrites(tmp_path):
    db, bdir = tmp_path / "yti.db", tmp_path / "b"
    upgrade_to_head(_url(db))
    existing = _old_backups(bdir)
    stamp = datetime(2026, 12, 15, 20, 0, 0)
    a = create_snapshot(_url(db), bdir, now=stamp)
    b = create_snapshot(_url(db), bdir, now=stamp)  # same second: a second file, not an overwrite
    assert a != b and a.exists() and b.exists()
    assert _rev(a) == _rev(b) == head_revision()
    _unchanged(bdir, existing)
    assert plan_prune(bdir, keep=1).delete  # pruning is only ever a separate, explicit step


def test_snapshot_of_a_missing_database_fails(tmp_path):
    with pytest.raises(BackupFailed):
        create_snapshot(_url(tmp_path / "missing.db"), tmp_path / "b")
    assert not (tmp_path / "missing.db").exists()


# ================================================================== the CLI end to end
def _cli(db: Path, bdir: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "YTI_DATABASE_URL": _url(db), "YTI_BACKUP_DIR": str(bdir), "PYTHONPATH": str(REPO_ROOT)}
    return run_cli(*args, env=env, cwd=REPO_ROOT, timeout=180)


def _file_db_with_owner_state(tmp_path: Path) -> Path:
    db = tmp_path / "yti.db"
    upgrade_to_head(_url(db))
    eng = make_engine(_url(db))
    with Session(eng) as s:
        _seed_owner_state(s)
    eng.dispose()
    return db


def test_cli_fix_ownership_preview_apply_rerun(tmp_path):
    db, bdir = _file_db_with_owner_state(tmp_path), tmp_path / "backups"
    existing = _old_backups(bdir)
    sha = _sha(db)
    before_dump = _dump(db)
    prev = _cli(db, bdir, "fix-ownership")
    assert prev.returncode == 0, prev.stderr
    assert "Preview only: nothing was written" in prev.stdout
    assert _sha(db) == sha  # already at head: the preview didn't write to the database at all

    app = _cli(db, bdir, "fix-ownership", "--apply")
    assert app.returncode == 0, app.stderr
    assert "backup: yti-" in app.stdout and "Done: FuturesTech: add to research group technology as owned" in app.stdout
    new = [p for p in bdir.iterdir() if p.name not in existing]
    assert len(new) == 1 and _dump(new[0]) == before_dump  # the backup holds the database as it was before --apply
    _unchanged(bdir, existing)

    again = _cli(db, bdir, "fix-ownership")
    assert again.returncode == 0 and "Nothing to fix." in again.stdout
    again_apply = _cli(db, bdir, "fix-ownership", "--apply")
    assert "Nothing to fix." in again_apply.stdout
    assert len(list(bdir.iterdir())) == len(existing) + 1  # nothing to do: no second backup
    rep = _cli(db, bdir, "groups", "repair")
    assert "Nothing to repair." in rep.stdout

    eng = make_engine(_url(db))
    with Session(eng) as s:
        assert _owned_links(s) == {SPZ: [("firearms-survival", "owned")], TSL: [("firearms-survival", "owned")],
                                   FUT: [("technology", "owned")]}
    eng.dispose()


def test_cli_apply_stops_when_the_backup_fails(tmp_path):
    db = _file_db_with_owner_state(tmp_path)
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x")
    sha = _sha(db)
    r = _cli(db, blocker / "b", "fix-ownership", "--apply", "--dir", str(blocker / "b"))
    assert r.returncode == 2 and "nothing was written" in r.stderr
    assert _sha(db) == sha


def test_cli_migrates_an_old_database_only_after_a_backup(tmp_path):
    db, bdir = tmp_path / "yti.db", tmp_path / "backups"
    _upgrade_to(_url(db), PRE_PHASE2)
    existing = _old_backups(bdir)
    # Audit F1: an ordinary command no longer migrates; only the owner's init-db --apply does.
    r0 = _cli(db, bdir, "fix-ownership")
    assert r0.returncode == 1 and "init-db --apply" in r0.stderr and _rev(db) == PRE_PHASE2
    _unchanged(bdir, existing)
    r = _cli(db, bdir, "init-db", "--apply")
    assert r.returncode == 0, r.stderr
    assert f"Migrated the database from {PRE_PHASE2}" in r.stderr and "backup made first: yti-before-migration-" in r.stderr
    _unchanged(bdir, existing)
    [snap] = [p for p in bdir.iterdir() if p.name not in existing]
    assert _rev(snap) == PRE_PHASE2 and _rev(db) == head_revision()

    db2 = tmp_path / "yti2.db"
    _upgrade_to(_url(db2), PRE_PHASE2)
    blocker = tmp_path / "blocker"
    blocker.write_text("x")
    r2 = _cli(db2, blocker / "b", "db-info")
    assert r2.returncode == 1 and "Stopped:" in r2.stderr and "Nothing was changed" in r2.stderr
    assert _rev(db2) == PRE_PHASE2


def test_cli_backup_leaves_old_backups_alone_and_prune_is_explicit(tmp_path):
    db, bdir = tmp_path / "yti.db", tmp_path / "backups"
    upgrade_to_head(_url(db))
    existing = _old_backups(bdir)
    r = _cli(db, bdir, "backup", "--dir", str(bdir), "--no-export")
    assert r.returncode == 0, r.stderr
    assert "existing backups were not touched" in r.stdout
    _unchanged(bdir, existing)
    p = _cli(db, bdir, "backup", "--dir", str(bdir), "--no-export", "--no-create", "--prune-old", "--keep", "1")
    assert p.returncode == 0 and "Preview only: no backup file was changed" in p.stdout
    assert "would delete" in p.stdout
    _unchanged(bdir, existing)
