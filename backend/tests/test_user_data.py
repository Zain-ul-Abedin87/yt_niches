"""User-data export/import: only user-entered data leaves, restores are additive and idempotent."""
import json
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select

from backend.app.config import REPO_ROOT
from backend.app.models import (
    Alert, Channel, ChannelProfile, ChannelRelationship, ChannelSnapshot, DiscoveryHit, DiscoveryQuery, Niche,
    Report, ResearchNote, ResearchTopic, Video, utcnow,
)
from backend.app.services.discovery import add_query
from backend.app.services.research import add_note, add_relationship, create_topic, upsert_profile
from backend.app.services.user_data import (
    FORMAT, RESTORED_TITLE, UserDataError, export_user_data, import_user_data, write_export,
)

OWNED = "UC3mTsRpmU2NX3nlN2x1ojSA"
COMP = "UC" + "c" * 22
SEEN = "UC" + "d" * 22  # discovered, never reviewed: not user data


def _seed(s):
    owned = Channel(youtube_channel_id=OWNED, title="API-TITLE-OWNED", handle="@apihandle", is_owned=True,
                    tracking_status="owned", classification="owned", niche_label="firearms", target_markets="US",
                    description="API-DESCRIPTION", source_url="https://www.youtube.com/@SurvivalPulseZone")
    comp = Channel(youtube_channel_id=COMP, title="API-TITLE-COMP", tracking_status="tracked",
                   classification="niche_competitor", discovered_at=utcnow() - timedelta(days=3),
                   discovery_source='search.list q="ar-15 build" on 2026-12-11 10:00 UTC')
    seen = Channel(youtube_channel_id=SEEN, title="API-TITLE-SEEN", tracking_status="discovered")
    s.add_all([owned, comp, seen])
    s.flush()
    s.add(ChannelSnapshot(channel_id=comp.id, subscriber_count=987654321))
    vid = Video(youtube_video_id="VIDEO000001", channel_id=comp.id, title="API-VIDEO-TITLE")
    s.add(vid)
    s.flush()
    q, _ = add_query(s, "ar-15 build", niche="firearms", schedule="daily")
    s.add(DiscoveryHit(query_id=q.id, youtube_video_id="VIDEO000001", youtube_channel_id=COMP,
                       video_title="API-HIT-TITLE"))
    s.add(Alert(alert_type="new_channel", message="API-ALERT"))
    s.add(Report(report_type="daily_research", title="r", body_markdown="API-REPORT-BODY"))
    upsert_profile(s, owned.id, purpose="Firearms explainers", title_guidelines="No clickbait")
    add_relationship(s, owned.id, comp.id, "niche_competitor", note="same audience")
    topic = create_topic(s, "Suppressor laws", niche="firearms", description="state by state")
    add_note(s, "my channel note", subject_type="channel", subject_id=comp.id)
    add_note(s, "my video note", subject_type="video", subject_id=vid.id, kind="observation")
    add_note(s, "my topic note", subject_type="topic", subject_id=topic.id, kind="hypothesis")
    add_note(s, "ATF page", kind="fact", source_url="https://www.atf.gov/")
    s.commit()


def _wipe(s):
    for m in (ResearchNote, ResearchTopic, ChannelRelationship, ChannelProfile, DiscoveryHit, DiscoveryQuery, Niche,
              Alert, Report, ChannelSnapshot, Video, Channel):
        s.query(m).delete()
    s.commit()


def test_export_contains_user_data_and_no_api_data(session):
    _seed(session)
    doc = export_user_data(session)
    assert doc["format"] == FORMAT and doc["version"] == 1 and doc["contains_youtube_api_data"] is False
    text = json.dumps(doc)
    for api_text in ("API-TITLE", "@apihandle", "API-DESCRIPTION", "API-VIDEO-TITLE", "API-HIT-TITLE",
                     "API-ALERT", "API-REPORT-BODY", "987654321", SEEN):
        assert api_text not in text, api_text
    d = doc["data"]
    assert {c["youtube_channel_id"] for c in d["channels"]} == {OWNED, COMP}
    assert d["channel_profiles"][0]["purpose"] == "Firearms explainers"
    assert d["channel_relationships"][0]["note"] == "same audience"
    # create_topic stores the topic's own query, so there are two queries
    assert {q["query_text"] for q in d["discovery_queries"]} == {"ar-15 build", "Suppressor laws"}
    notes = {n["body"]: n for n in d["research_notes"]}
    assert notes["my video note"]["subject"] == {"youtube_video_id": "VIDEO000001"}
    assert notes["my channel note"]["subject"] == {"youtube_channel_id": COMP}
    assert notes["my topic note"]["subject"]["title"] == "Suppressor laws"
    assert doc["counts"]["research_notes"] == 4 and doc["notes_without_subject"] == 0


def test_round_trip_into_empty_database_restores_links(session):
    _seed(session)
    doc = export_user_data(session)
    _wipe(session)
    r = import_user_data(session, doc)
    assert r.added == {"niches": 1, "discovery_queries": 2, "channels": 2, "channel_profiles": 1,
                       "channel_relationships": 1, "research_topics": 1, "research_notes": 4}
    owned = session.scalar(select(Channel).where(Channel.youtube_channel_id == OWNED))
    comp = session.scalar(select(Channel).where(Channel.youtube_channel_id == COMP))
    assert owned.title == RESTORED_TITLE and owned.is_owned and owned.niche_label == "firearms"
    assert owned.handle is None and owned.description is None
    assert comp.classification == "niche_competitor" and comp.tracking_status == "tracked"
    assert session.get(ChannelProfile, owned.id).title_guidelines == "No clickbait"
    q = session.scalar(select(DiscoveryQuery).where(DiscoveryQuery.query_text == "ar-15 build"))
    assert q.schedule == "daily" and q.niche.name == "firearms" and q.last_run_at is None
    topic = session.scalar(select(ResearchTopic))
    assert topic.query.query_text == "Suppressor laws"
    by_body = {n.body: n for n in session.scalars(select(ResearchNote))}
    assert by_body["my channel note"].subject_id == comp.id
    assert by_body["my topic note"].subject_id == topic.id
    assert by_body["my video note"].subject_id is None  # the video itself is API data and wasn't restored
    assert any("video note" in w for w in r.warnings)
    assert by_body["ATF page"].kind == "fact" and by_body["ATF page"].source_url == "https://www.atf.gov/"


def test_import_twice_changes_nothing_the_second_time(session):
    _seed(session)
    doc = export_user_data(session)
    _wipe(session)
    import_user_data(session, doc)
    r = import_user_data(session, doc)
    assert r.added == {} and r.filled == {}
    assert session.scalar(select(func.count(ResearchNote.id))) == 4


def test_import_into_existing_database_never_overwrites(session):
    _seed(session)
    doc = export_user_data(session)
    comp = session.scalar(select(Channel).where(Channel.youtube_channel_id == COMP))
    owned = session.scalar(select(Channel).where(Channel.youtube_channel_id == OWNED))
    comp.classification = "direct_competitor"  # user changed their mind after the export
    prof = session.get(ChannelProfile, owned.id)
    prof.purpose = "new purpose"
    prof.script_guidelines = None
    session.commit()
    doc["data"]["channel_profiles"][0]["script_guidelines"] = "Hook in 10 seconds"
    r = import_user_data(session, doc)
    assert comp.classification == "direct_competitor"
    assert prof.purpose == "new purpose"                   # kept
    assert prof.script_guidelines == "Hook in 10 seconds"  # empty field filled
    assert r.filled.get("channel_profiles") == 1 and r.added == {}
    assert comp.title == "API-TITLE-COMP"  # live API data untouched


def test_import_fills_labels_on_a_rediscovered_channel(session):
    _seed(session)
    doc = export_user_data(session)
    _wipe(session)
    session.add(Channel(youtube_channel_id=COMP, title="Fresh API title", tracking_status="discovered"))
    session.commit()
    r = import_user_data(session, doc)
    comp = session.scalar(select(Channel).where(Channel.youtube_channel_id == COMP))
    assert comp.classification == "niche_competitor" and comp.tracking_status == "tracked"
    assert comp.title == "Fresh API title"
    assert r.filled.get("channels") == 1


def test_dry_run_writes_nothing(session):
    _seed(session)
    doc = export_user_data(session)
    _wipe(session)
    r = import_user_data(session, doc, dry_run=True)
    assert r.dry_run and r.added["research_notes"] == 4
    assert session.scalar(select(func.count(Channel.id))) == 0
    assert session.scalar(select(func.count(ResearchNote.id))) == 0


@pytest.mark.parametrize("bad", [
    {"format": "something-else", "version": 1},
    {"format": FORMAT, "version": 99, "contains_youtube_api_data": False, "data": {}},
    {"format": FORMAT, "version": 1, "data": {}},  # no API-data declaration
    {"format": FORMAT, "version": 1, "contains_youtube_api_data": False,
     "data": {"channels": [{"youtube_channel_id": COMP, "classification": "best_channel_ever"}]}},
    {"format": FORMAT, "version": 1, "contains_youtube_api_data": False,
     "data": {"research_notes": [{"subject_type": "general", "kind": "note", "body": ""}]}},
])
def test_invalid_files_are_refused_and_nothing_is_written(session, bad):
    with pytest.raises(UserDataError):
        import_user_data(session, bad)
    assert session.scalar(select(func.count(Channel.id))) == 0


def test_write_export_keeps_newest_n(session, tmp_path):
    _seed(session)
    from datetime import datetime
    for day in (1, 2, 3):
        write_export(session, tmp_path, keep=2, now=datetime(2026, 12, day, 1, 0, 0))
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "yti-user-data-20261202-010000.json", "yti-user-data-20261203-010000.json"]


def _cli(db: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "YTI_DATABASE_URL": f"sqlite:///{db.as_posix()}", "PYTHONPATH": str(REPO_ROOT)}
    return subprocess.run([sys.executable, "-m", "backend.app.cli", *args], cwd=REPO_ROOT, env=env,
                          capture_output=True, text=True, timeout=120)


def test_cli_export_then_restore_into_a_fresh_database(tmp_path):
    src, dst, out = tmp_path / "src.db", tmp_path / "dst.db", tmp_path / "exports"
    assert _cli(src, "add-query", "ar-15 build", "--niche", "firearms", "--schedule", "daily").returncode == 0
    r = _cli(src, "export-user-data", "--dir", str(out))
    assert r.returncode == 0, r.stderr
    assert "No YouTube API data" in r.stdout
    [export] = list(out.glob("yti-user-data-*.json"))

    dry = _cli(dst, "import-user-data", str(export), "--dry-run")
    assert dry.returncode == 0 and "DRY RUN" in dry.stdout and "discovery_queries=1" in dry.stdout
    assert "ar-15 build" not in _cli(dst, "list-queries").stdout

    real = _cli(dst, "import-user-data", str(export))
    assert real.returncode == 0 and "added: discovery_queries=1, niches=1" in real.stdout
    assert '"ar-15 build" region=US' in _cli(dst, "list-queries").stdout
    again = _cli(dst, "import-user-data", str(export))
    assert "added" not in again.stdout and "already present" in again.stdout

    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    refused = _cli(dst, "import-user-data", str(bad))
    assert refused.returncode == 2 and "nothing written" in refused.stderr


def test_cli_backup_also_writes_an_export(tmp_path):
    db = tmp_path / "yti.db"
    assert _cli(db, "add-query", "bushcraft shelter", "--niche", "survival").returncode == 0
    r = _cli(db, "backup", "--dir", str(tmp_path / "b"), "--export-dir", str(tmp_path / "e"))
    assert r.returncode == 0, r.stderr
    assert "user-data export: yti-user-data-" in r.stdout
    [export] = list((tmp_path / "e").glob("*.json"))
    assert json.loads(export.read_text(encoding="utf-8"))["counts"]["discovery_queries"] == 1
    r2 = _cli(db, "backup", "--dir", str(tmp_path / "b2"), "--no-export")
    assert r2.returncode == 0 and "user-data export" not in r2.stdout
