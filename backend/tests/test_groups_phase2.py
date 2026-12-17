"""Phase 2 (2026-12-15): research groups, global discovery and group isolation.

Every test uses the in-memory database and the fake YouTube API (no live calls). The numbers in
the test names match the 22 acceptance criteria in the Phase 2 brief.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.main import create_app
from backend.app.models import Channel, ChannelGroupLink, ChannelReviewEvent, DiscoveryEvent, ResearchTopic, Video
from backend.app.services import groups as G
from backend.app.services.audience import questions_by_group
from backend.app.services.channels import add_external_channel, add_owned_channel
from backend.app.services.discovery import add_query, list_emerging, run_discovery
from backend.app.services.reports import build_report
from backend.app.services.research import ResearchError, add_relationship, classify_channel, create_topic
from backend.app.services.topics import gaps_overview, topic_coverage
from backend.tests.subprocess_utf8 import run_utf8

SPZ, TSL, FUT = "UC3mTsRpmU2NX3nlN2x1ojSA", "UCjEnj2fYaflPDtcA5ZY-Rew", "UCz_Myes574ihap2wmMDd45Q"
GUN = "UC" + "g" * 22        # a firearms competitor
TECH = "UC" + "t" * 22       # a technology competitor
NEWB = "UC" + "n" * 22       # found by a firearms search
GARD = "UC" + "d" * 22       # found by a global search in a niche nobody owns
REPO_ROOT = Path(__file__).resolve().parents[2]


def _iso(days_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _owned(session, client, fake):
    fake.add_channel(SPZ, "survivalpulsezone")
    fake.add_channel(TSL, "thesurvivallegacy")
    fake.add_channel(FUT, "futurestech")
    spz, _ = add_owned_channel(session, client, "@survivalpulsezone", niche_label="firearms")
    tsl, _ = add_owned_channel(session, client, "@thesurvivallegacy", niche_label="survival")
    fut, _ = add_owned_channel(session, client, "@futurestech", niche_label="technology")
    session.commit()
    return spz, tsl, fut


def _world(session, client, fake):
    """Three owned channels, one competitor in each group, and two discovered channels."""
    spz, tsl, fut = _owned(session, client, fake)
    fake.add_channel(GUN, "gunrival")
    fake.add_channel(TECH, "techrival")
    gun, _ = add_external_channel(session, client, "@gunrival")
    tech, _ = add_external_channel(session, client, "@techrival")
    classify_channel(session, gun.id, "direct_competitor", group="firearms-survival", reason="Same lever gun topics")
    classify_channel(session, tech.id, "niche_competitor", group="technology", reason="Same gadget reviews")
    fake.add_channel(NEWB, "newbie")
    fake.add_video(NEWB, "NNNNNNNNNN1", 40, _iso(2))
    fake.search_results["lever action"] = ["NNNNNNNNNN1"]
    fake.add_channel(GARD, "gardener")
    fake.add_video(GARD, "DDDDDDDDDD1", 12, _iso(2))
    fake.search_results["balcony garden"] = ["DDDDDDDDDD1"]
    q1, _ = add_query(session, "lever action", group="firearms-survival")
    q2, _ = add_query(session, "balcony garden")  # global research, no group
    session.commit()
    run_discovery(session, client, query_ids=[q1.id, q2.id])
    session.commit()
    return dict(spz=spz, tsl=tsl, fut=fut, gun=gun, tech=tech,
                newb=_ch(session, NEWB), gard=_ch(session, GARD))


def _ch(session, ycid):
    return session.scalar(select(Channel).where(Channel.youtube_channel_id == ycid))


def _ids(chans):
    return {c.youtube_channel_id for c in chans}


@pytest.fixture
def tc(monkeypatch, client):
    import backend.app.main as main
    import backend.app.ui as ui
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    return TestClient(create_app(run_migrations=False))


# 1, 2 ---------------------------------------------------------------------------------
def test_01_02_competitors_stay_in_their_group(session, client, fake):
    w = _world(session, client, fake)
    fs, tech = G.get_group(session, "firearms-survival"), G.get_group(session, "technology")
    assert _ids(G.competitor_channels(session, fs)) == {GUN}
    assert _ids(G.competitor_channels(session, tech)) == {TECH}
    assert TECH not in {v.channel.youtube_channel_id for v in list_emerging(session, group=fs)}
    weekly = build_report(session, "weekly_competitor", group=fs).body_markdown
    assert "gunrival" in weekly and "techrival" not in weekly
    weekly_t = build_report(session, "weekly_competitor", group=tech).body_markdown
    assert "techrival" in weekly_t and "gunrival" not in weekly_t
    assert w["gun"].classification == "direct_competitor"


# 3, 4 ---------------------------------------------------------------------------------
def test_03_04_owned_channels_by_group(session, client, fake):
    _owned(session, client, fake)
    fs, tech = G.get_group(session, "firearms-survival"), G.get_group(session, "technology")
    assert _ids(G.owned_channels(session, tech)) == {FUT}
    assert _ids(G.owned_channels(session, fs)) == {SPZ, TSL}
    assert FUT not in _ids(G.owned_channels(session, fs))


# 5 -------------------------------------------------------------------------------------
def test_05_owned_channels_cannot_become_competitors(session, client, fake):
    w = _world(session, client, fake)
    tech = G.get_group(session, "technology")
    with pytest.raises(G.GroupError):
        G.link_channel(session, w["fut"], "firearms-survival", "competitor")
    with pytest.raises(G.GroupError):
        G.link_channel(session, w["spz"], tech, "reference")
    with pytest.raises((ResearchError, ValueError)):
        classify_channel(session, w["fut"].id, "direct_competitor", group="firearms-survival")
    with pytest.raises((ResearchError, ValueError)):
        add_relationship(session, w["spz"].id, w["tsl"].id, "competitor")
    with pytest.raises(G.GroupError):
        G.link_channel(session, w["gun"], "firearms-survival", "owned")
    assert FUT not in _ids(G.competitor_channels(session, None))


# 6, 7, 8 -------------------------------------------------------------------------------
def test_06_07_08_global_discovery_and_group_context(session, client, fake):
    w = _world(session, client, fake)
    fs = G.get_group(session, "firearms-survival")
    in_fs = {v.channel.youtube_channel_id for v in list_emerging(session, group=fs)}
    assert NEWB in in_fs and GARD not in in_fs           # group context kept
    ev = session.scalar(select(DiscoveryEvent).where(DiscoveryEvent.channel_id == w["newb"].id))
    assert ev.group_id == fs.id and ev.query_text == "lever action"
    everything = {v.channel.youtube_channel_id: v for v in list_emerging(session)}
    assert GARD in everything                             # new niche, no group
    gev = session.scalar(select(DiscoveryEvent).where(DiscoveryEvent.channel_id == w["gard"].id))
    assert gev.group_id is None
    # no new research group is created for the new niche
    assert {g.slug for g in G.list_groups(session)} == {"firearms-survival", "technology"}


def test_07_discovery_works_with_no_owned_channels(session, client, fake):
    fake.add_channel(GARD, "gardener")
    fake.add_video(GARD, "DDDDDDDDDD1", 12, _iso(2))
    fake.search_results["balcony garden"] = ["DDDDDDDDDD1"]
    q, _ = add_query(session, "balcony garden")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    session.commit()
    assert session.scalar(select(Channel).where(Channel.is_owned.is_(True))) is None
    assert GARD in {v.channel.youtube_channel_id for v in list_emerging(session)}


# 9, 10, 19 -----------------------------------------------------------------------------
def test_09_10_19_dedupe_by_id_and_history_kept(session, client, fake):
    w = _world(session, client, fake)
    fake.add_video(NEWB, "NNNNNNNNNN2", 9, _iso(1))
    fake.search_results["henry rifle"] = ["NNNNNNNNNN2"]
    q, _ = add_query(session, "henry rifle", region_code="GB", group="firearms-survival")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    session.commit()
    assert len(session.scalars(select(Channel).where(Channel.youtube_channel_id == NEWB)).all()) == 1
    events = G.discovery_history(session, w["newb"].id)
    assert {e.query_text for e in events} >= {"lever action", "henry rifle"}
    assert {e.region_code for e in events} >= {"GB"}
    first = min(e.observed_at for e in events)
    view = next(v for v in list_emerging(session) if v.channel.youtube_channel_id == NEWB)
    assert view.first_discovered == first and view.latest_discovered >= first
    assert sum(1 for e in events if e.was_new) == 1


# 11, 12, 13 ----------------------------------------------------------------------------
def test_11_12_13_review_controls_classification(session, client, fake):
    w = _world(session, client, fake)
    newb = w["newb"]
    assert newb.classification == "unclassified" and not newb.is_owned
    assert not session.scalars(select(ChannelGroupLink).where(ChannelGroupLink.channel_id == newb.id)).all()
    assert "pending_review" in G.labels_of(session, [newb.id])[newb.id]
    G.review_discovered(session, newb.id, group="firearms-survival", role="competitor",
                        add_labels=["established_channel"], candidate_niche="lever guns", reason="Covers my topics")
    session.commit()
    link = session.scalar(select(ChannelGroupLink).where(ChannelGroupLink.channel_id == newb.id))
    assert link.role == "competitor" and link.reason == "Covers my topics" and link.approved_by == "user"
    labels = G.labels_of(session, [newb.id])[newb.id]
    assert "established_channel" in labels and "pending_review" not in labels
    changes = {c.field for c in G.history(session, newb.id)}
    assert {"group", "candidate_niche", "review_status"} <= changes
    with pytest.raises(G.GroupError):
        G.review_discovered(session, w["fut"].id, group="technology", role="competitor")


# 14 -------------------------------------------------------------------------------------
def test_14_topic_gaps_are_per_group(session, client, fake):
    w = _owned(session, client, fake)
    spz, _, fut = w
    session.add(Video(youtube_video_id="FFFFFFFFFF1", channel_id=fut.id, title="Lever action phone stand review"))
    session.add(Video(youtube_video_id="SSSSSSSSSS1", channel_id=spz.id, title="Budget drone teardown"))
    session.commit()
    fs, tech = G.get_group(session, "firearms-survival"), G.get_group(session, "technology")
    t1 = create_topic(session, "Lever guns", query_text="lever action", group="firearms-survival")
    t2 = create_topic(session, "Drones", query_text="budget drone", group="technology")
    session.commit()
    fs_rows = dict((t.title, rows) for t, rows in gaps_overview(session, fs))
    assert set(fs_rows) == {"Lever guns"}
    # FuturesTech's upload must not count as covering a firearms topic
    assert fs_rows["Lever guns"][0].your_uploads == []
    tech_rows = dict((t.title, rows) for t, rows in gaps_overview(session, tech))
    assert set(tech_rows) == {"Drones"} and tech_rows["Drones"][0].your_uploads == []
    assert all(r.limitations for r in fs_rows["Lever guns"])
    assert t1.id != t2.id


# 15 -------------------------------------------------------------------------------------
def test_15_audience_questions_follow_the_channel_group(session, client, fake):
    from backend.app.models import AudienceQuestion, CommentFetch
    w = _world(session, client, fake)
    vg = Video(youtube_video_id="GGGGGGGGGG1", channel_id=w["gun"].id, title="gun video")
    vt = Video(youtube_video_id="TTTTTTTTTT1", channel_id=w["tech"].id, title="tech video")
    session.add_all([vg, vt])
    fg = CommentFetch(youtube_video_id=vg.youtube_video_id, outcome="ok")
    ft = CommentFetch(youtube_video_id=vt.youtube_video_id, outcome="ok")
    session.add_all([fg, ft])
    session.flush()
    def q(fetch, n, text):
        return AudienceQuestion(fetch_id=fetch.id, youtube_video_id=fetch.youtube_video_id,
                                youtube_comment_id=f"c{n}", text=text, position=n)
    session.add_all([q(fg, 1, "Which ammo works?"), q(fg, 2, "which  ammo works?"), q(ft, 3, "Does it charge fast?")])
    session.commit()
    fs = G.get_group(session, "firearms-survival")
    sections = questions_by_group(session, fs)
    texts = [qq.text for sec in sections for _, vids in sec.channels for v in vids for qq in v.questions]
    assert texts == ["Which ammo works?"]   # deduplicated, and the tech question is not here


# 16 -------------------------------------------------------------------------------------
def test_16_reports_respect_group(session, client, fake):
    _world(session, client, fake)
    fs = G.get_group(session, "firearms-survival")
    rep = build_report(session, "emerging_discovery", group=fs).body_markdown
    assert "newbie" in rep and "gardener" not in rep
    allrep = build_report(session, "emerging_discovery").body_markdown
    assert "## Newly discovered channels: Firearms" in allrep or "Firearms" in allrep
    assert "Not in any research group" in allrep and "gardener" in allrep


# 17 -------------------------------------------------------------------------------------
def test_17_mcp_respects_group_filters(session, client, fake):
    from mcp.client.client import Client
    from backend.app.mcp_server import server
    _world(session, client, fake)

    async def call(name, args):
        async with Client(server) as c:
            res = await c.call_tool(name, args)
            return json.loads(res.content[0].text)
    tracked = asyncio.run(call("list_tracked_channels", {"group": "technology"}))
    assert {c["youtube_channel_id"] for c in tracked["items"]} == {FUT, TECH}
    assert tracked["context"]["group"] == "technology" and tracked["limitations"]
    em = asyncio.run(call("list_emerging_channels", {"group": "firearms-survival", "limit": 1}))
    assert [c["youtube_channel_id"] for c in em["items"]] == [NEWB]
    assert em["paging"]["limit"] == 1
    allem = asyncio.run(call("list_emerging_channels", {}))
    assert {c["youtube_channel_id"] for c in allem["items"]} >= {NEWB, GARD}
    groups = asyncio.run(call("list_research_groups", {}))
    assert {g["slug"] for g in groups["items"]} == {"firearms-survival", "technology"}
    hist = asyncio.run(call("get_channel_discovery_history", {"channel": NEWB}))
    assert hist["discoveries"][0]["query"] == "lever action"


# 18 -------------------------------------------------------------------------------------
def test_18_all_research_keeps_labels(session, client, fake):
    _world(session, client, fake)
    views = {v.channel.youtube_channel_id: v for v in list_emerging(session)}
    assert views[NEWB].reason and views[GARD].reason
    sections = G.scope_sections(session, None)
    assert [h for h, _ in sections][-1] == "Not in any research group"
    assert len(sections) == 3


# 20 -------------------------------------------------------------------------------------
def test_20_no_unsupported_growth_claims(session, client, fake, tc):
    _world(session, client, fake)
    page = tc.get("/emerging").text.lower()
    rep = build_report(session, "emerging_discovery").body_markdown.lower()
    def claims(text):  # the tool's own "no growth rate is calculated" notices are not claims
        return "\n".join(l for l in text.splitlines()
                         if not any(w in l for w in ("switched off", "does not", "no growth", "never", "not shown", "not available", "not estimated")))
    for text in (claims(page), claims(rep)):
        for banned in ("growth rate", "rpm", "engagement rate", "fastest growing", "% growth"):
            assert banned not in text


# 21 -------------------------------------------------------------------------------------
def test_21_migration_up_down_up_on_a_file_db(tmp_path):
    db = tmp_path / "m.db"
    env = dict(os.environ, YTI_DATABASE_URL=f"sqlite:///{db}", PYTHONPATH=str(REPO_ROOT))
    alembic = [sys.executable, "-m", "alembic", "-c", str(REPO_ROOT / "database" / "alembic.ini")]
    if not (REPO_ROOT / "database" / "alembic.ini").exists():
        alembic = [sys.executable, "-m", "alembic", "-c", str(REPO_ROOT / "alembic.ini")]
    for step in (["upgrade", "head"], ["downgrade", "e5f7a9b1c3d4"], ["upgrade", "head"]):
        r = run_utf8(alembic + step, cwd=REPO_ROOT, env=env, timeout=120)
        assert r.returncode == 0, r.stderr[-2000:]
    import sqlite3
    con = sqlite3.connect(db)
    tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    slugs = {r[0] for r in con.execute("select slug from research_groups")}
    con.close()
    assert {"research_groups", "channel_group_links", "discovery_events", "channel_review_events",
            "channel_labels"} <= tables
    assert slugs == {"firearms-survival", "technology"}


def test_21_unscoped_calls_still_work(session, client, fake):
    w = _world(session, client, fake)
    assert build_report(session, "weekly_competitor").body_markdown
    assert list_emerging(session)
    assert topic_coverage is not None and w


# pages and CLI --------------------------------------------------------------------------
def test_pages_and_selector(session, client, fake, tc):
    w = _world(session, client, fake)
    for path in ("/groups", "/audience", f"/channels/{w['newb'].id}/history", "/emerging?group=technology",
                 "/competitors?group=firearms-survival", "/topics/gaps", "/"):
        r = tc.get(path)
        assert r.status_code == 200, path
    page = tc.get("/competitors?group=technology").text
    assert "techrival" in page and "gunrival" not in page
    r = tc.post("/ui/group", data={"group": "technology", "next": "/competitors"}, follow_redirects=False)
    assert r.status_code == 303
    tc.cookies.set("yti_group", "technology")
    page = tc.get("/competitors").text
    assert "techrival" in page and "gunrival" not in page
    hist = tc.get(f"/channels/{w['newb'].id}/history").text
    assert "lever action" in hist


def test_cli_groups_preview_writes_nothing(session, client, fake, capsys):
    from backend.app import cli
    _owned(session, client, fake)
    # break FuturesTech's owned link on purpose
    fut = _ch(session, FUT)
    for link in session.scalars(select(ChannelGroupLink).where(ChannelGroupLink.channel_id == fut.id)):
        session.delete(link)
    session.commit()
    assert cli.main(["groups", "repair"]) == 0
    out = capsys.readouterr().out
    assert "Would add" in out and "Preview only" in out
    session.expire_all()
    assert not session.scalars(select(ChannelGroupLink).where(ChannelGroupLink.channel_id == fut.id)).all()
    assert cli.main(["groups", "list"]) == 0
    assert "technology" in capsys.readouterr().out


def test_14b_similar_wording_counts_and_stays_in_group(session, client, fake):
    w = _owned(session, client, fake)
    spz, _, fut = w
    session.add(Video(youtube_video_id="SSSSSSSSSS2", channel_id=spz.id, title="Henry lever-action rifle first shots"))
    session.add(Video(youtube_video_id="FFFFFFFFFF2", channel_id=fut.id, title="Lever action rifle phone mount"))
    session.commit()
    fs = G.get_group(session, "firearms-survival")
    create_topic(session, "Lever rifles", query_text="lever action rifles", group="firearms-survival")
    session.commit()
    row = dict((t.title, rows) for t, rows in gaps_overview(session, fs))["Lever rifles"][0]
    titles = [v.title for v, _ in row.related_uploads] + [v.title for v in row.your_uploads]
    assert "Henry lever-action rifle first shots" in titles
    # a technology upload never counts for a firearms topic, even with similar wording
    assert "Lever action rifle phone mount" not in titles
    assert row.gap is False and "doesn't prove" not in row.reason
