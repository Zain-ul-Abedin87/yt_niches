"""Made-up demo data for browser checks and screenshots. Never touches a real database.

    python -m backend.tests.demo_data <new-file.db>

Creates a NEW SQLite file (refuses an existing path, so data\\yti.db can't be overwritten) and fills
it with invented channels, searches, topics, reports, quota rows and notes. Every channel ID is fake
(UCdemo…). The three owned channels use the owner's channel names only so the pages look real; their
IDs and figures are invented. Technology and firearms/survival stay in separate research groups.
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# A plain grey 16:9 picture stored inline, so demo thumbnails show in the browser without any request
# leaving the computer (the browser suite's privacy check counts outside requests).
DEMO_THUMBNAIL = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='320' height='180'%3E"
                  "%3Crect width='320' height='180' fill='%23888'/%3E%3C/svg%3E")


def _fake_id(n: int) -> str:
    return "UCdemo" + str(n).rjust(16, "0")


def seed(session, now: datetime | None = None) -> dict:
    from ..app.models import (
        AppSetting, Channel, ChannelSnapshot, DiscoveryEvent, DiscoveryHit, DiscoveryQuery, QuotaUsage, Report,
        ResearchJob, ResearchNote, ResearchTopic, Video, VideoSnapshot,
    )
    from ..app.services import groups as G
    from ..app.ui import PRIVACY_KEY, PRIVACY_VERSION

    now = now or datetime.now(timezone.utc)
    G.ensure_default_groups(session)
    gun_g, tech_g = G.resolve_scope(session, "firearms-survival"), G.resolve_scope(session, "technology")
    if session.get(AppSetting, PRIVACY_KEY) is None:
        session.add(AppSetting(key=PRIVACY_KEY, value=f"{PRIVACY_VERSION}|{now:%Y-%m-%d %H:%M} UTC (demo)"))
    n = iter(range(1, 1000))

    def channel(title, handle, *, owned=False, cls="unclassified", status="tracked", subs=None, hidden=False,
                videos=None, views=None, found_days=None, created_days=800, snapshots=2):
        ch = Channel(youtube_channel_id=_fake_id(next(n)), title=title, handle=handle, is_owned=owned,
                     classification="owned" if owned else cls, tracking_status="owned" if owned else status,
                     channel_created_at=now - timedelta(days=created_days), country="US",
                     discovered_at=now - timedelta(days=found_days) if found_days is not None else None,
                     discovery_source="search" if found_days is not None else None, last_scanned_at=now)
        session.add(ch)
        session.flush()
        for i in range(snapshots):
            session.add(ChannelSnapshot(channel_id=ch.id, collected_at=now - timedelta(days=snapshots - 1 - i),
                                        subscriber_count=None if hidden else subs, subscriber_count_hidden=hidden,
                                        view_count=views, video_count=videos))
        return ch

    owned = {
        "spz": channel("Survival Pulse Zone", "@survivalpulsezone", owned=True, subs=1200, videos=45, views=90_000),
        "tsl": channel("The Survival Legacy", "@TheSurvivalLegacy", owned=True, subs=800, videos=30, views=52_000),
        "ft": channel("FuturesTech", "@FuturesTech", owned=True, subs=2100, videos=60, views=150_000),
    }
    G.link_channel(session, owned["spz"], gun_g, "owned", reason="demo")
    G.link_channel(session, owned["tsl"], gun_g, "owned", reason="demo")
    G.link_channel(session, owned["ft"], tech_g, "owned", reason="demo")

    gun_rivals = [channel(f"Demo Rifle Bench {i}", f"@demorifle{i}", cls="direct_competitor", subs=40_000 * i,
                          videos=200 + i, views=3_000_000 * i) for i in (1, 2)]
    gun_rivals.append(channel("Demo Crossbow Lab", "@democrossbow", cls="niche_competitor", hidden=True, videos=90,
                              views=800_000))
    tech_rivals = [channel("Demo Gadget Desk", "@demogadget", cls="direct_competitor", subs=310_000, videos=700,
                           views=40_000_000)]
    for c in gun_rivals:
        G.link_channel(session, c, gun_g, "competitor", reason="demo: same topics")
    for c in tech_rivals:
        G.link_channel(session, c, tech_g, "competitor", reason="demo: same topics")
    ref = channel("Demo Edit Studio", "@demoedit", cls="creative_reference", subs=55_000, videos=150, views=9_000_000)
    G.link_channel(session, ref, tech_g, "reference", reason="demo: editing style")

    q_gun = DiscoveryQuery(query_text="lever action rifle", region_code="US", relevance_language="en",
                           schedule="weekly", group_id=gun_g.id, last_run_at=now - timedelta(days=1))
    q_tech = DiscoveryQuery(query_text="budget drone review", region_code="US", relevance_language="en",
                            schedule="weekly", group_id=tech_g.id, last_run_at=now - timedelta(days=2))
    session.add_all([q_gun, q_tech])
    session.flush()
    emerging = [
        channel("Demo New Hunter", "@demohunter", status="discovered", subs=950, videos=14, views=40_000, found_days=2,
                created_days=120, snapshots=1),
        channel("Demo Hidden Prepper", "@demoprepper", status="discovered", hidden=True, videos=33, views=70_000,
                found_days=5, created_days=300, snapshots=1),
        channel("Demo Drone Rookie", "@demodrone", status="reviewed", subs=4_300, videos=22, views=120_000,
                found_days=9, created_days=60),
        channel("Demo Unseen Channel", "@demounseen", status="discovered", found_days=1, snapshots=0),
    ]
    for ch, q in zip(emerging, (q_gun, q_gun, q_tech, q_gun)):
        session.add(DiscoveryEvent(channel_id=ch.id, youtube_channel_id=ch.youtube_channel_id, method="search",
                                   query_id=q.id, query_text=q.query_text, region_code="US", group_id=q.group_id,
                                   observed_at=ch.discovered_at, was_new=True))
    # The discovery run that found these results, shaped like a live run: one job that ran both groups'
    # searches, with the job id on every result (the niche Keep up to date page reads both).
    hit_pairs = [(q_gun, gun_rivals[0]), (q_gun, emerging[0]), (q_tech, tech_rivals[0]), (q_tech, emerging[2]),
                 (q_gun, gun_rivals[1])]
    disc_job = ResearchJob(job_type="discovery", status="succeeded", started_at=now - timedelta(days=1),
                           finished_at=now - timedelta(days=1), items_processed=len(hit_pairs),
                           detail_json=json.dumps({"queries_run": [q_gun.query_text, q_tech.query_text],
                                                   "hits_recorded": len(hit_pairs),
                                                   "new_channel_ids": [emerging[0].youtube_channel_id,
                                                                       emerging[2].youtube_channel_id]}))
    session.add(disc_job)
    session.flush()
    for i, (q, ch) in enumerate(hit_pairs):
        vid = f"demovid{i:04d}"
        # search.list returns titles HTML-escaped; result 2 is written that way, and the column decodes it on write.
        hit_title = f"Demo video {i} for {q.query_text}" + (" &amp; night test" if i == 2 else "")
        session.add(DiscoveryHit(query_id=q.id, job_id=disc_job.id, youtube_video_id=vid,
                                 youtube_channel_id=ch.youtube_channel_id,
                                 video_title=hit_title, result_position=i + 1,
                                 video_published_at=now - timedelta(days=3 * i + 1), observed_at=now - timedelta(days=1)))
        v = Video(youtube_video_id=vid, channel_id=ch.id, title=f"Demo video {i} for {q.query_text}",
                  published_at=now - timedelta(days=3 * i + 1), duration_seconds=600 + 60 * i)
        session.add(v)
        session.flush()
        session.add(VideoSnapshot(video_id=v.id, collected_at=now, view_count=1000 * (i + 1), like_count=50,
                                  comment_count=7))
    # Topic videos for the one-input research pages: wording two or more channels share inside each group,
    # plus the owner's own uploads, so the Video Lab, phrases, content opportunities and ideas have evidence.
    topic = [(owned["spz"], "Lever action rifle for beginners"), (owned["spz"], "Survival knife sharpening"),
             (owned["ft"], "Budget drone review for beginners"),
             (gun_rivals[0], "Henry lever action rifle suppressor height"),
             (gun_rivals[1], "Lever action rifle suppressor height test"),
             (emerging[0], "Lever action rifle scope mount guide"), (gun_rivals[0], "Lever action rifle scope mount"),
             (tech_rivals[0], "Budget drone review night flight test"), (emerging[2], "Budget drone night flight test")]
    for i, (ch, title) in enumerate(topic):
        v = Video(youtube_video_id=f"demotopic{i:03d}", channel_id=ch.id, title=title,
                  published_at=now - timedelta(days=i + 1, hours=2), duration_seconds=480 + 30 * i,
                  thumbnail_url=DEMO_THUMBNAIL)
        session.add(v)
        session.flush()
        session.add(VideoSnapshot(video_id=v.id, collected_at=now, view_count=1500 * (i + 2), like_count=40,
                                  comment_count=5))
    session.add_all([ResearchTopic(title="72-hour kit", query_id=q_gun.id, group_id=gun_g.id),
                     ResearchTopic(title="Drone under $300", query_id=q_tech.id, group_id=tech_g.id)])
    for d in range(4):
        session.add(Report(report_type="daily_research", title=f"Daily research {(now - timedelta(days=d * 6)):%Y-%m-%d}",
                           body_markdown="# Demo report\n\n- made-up content for the browser check",
                           created_at=now - timedelta(days=d * 6), params_json='{"group": null}'))
        session.add(QuotaUsage(quota_day=(now - timedelta(days=d * 6)).date(), endpoint="channels.list", calls=3,
                               units=3))
        session.add(ResearchJob(job_type="daily", status=("succeeded", "partial", "failed", "succeeded")[d],
                                started_at=now - timedelta(days=d * 6), finished_at=now - timedelta(days=d * 6),
                                items_processed=10 + d))
    session.add_all([ResearchNote(subject_type="channel", subject_id=gun_rivals[0].id, kind="observation",
                                  body="Demo: posts every Tuesday"),
                     ResearchNote(subject_type="channel", subject_id=tech_rivals[0].id, kind="hypothesis",
                                  body="Demo: short titles work for them"),
                     ResearchNote(subject_type="general", kind="note", body="Demo: general idea list")])
    session.commit()
    return {"owned": owned, "gun_rivals": gun_rivals, "tech_rivals": tech_rivals, "emerging": emerging}


def make_demo_db(path: str | Path) -> Path:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from ..app.migrate import upgrade_to_head
    p = Path(path).resolve()
    if p.exists():
        raise SystemExit(f"{p} already exists. The demo database is only ever written to a new file.")
    url = f"sqlite:///{p.as_posix()}"
    upgrade_to_head(url)  # the same migrations the app uses, so the dashboard opens it without changes
    eng = create_engine(url)
    with sessionmaker(bind=eng, expire_on_commit=False)() as s:
        seed(s)
    eng.dispose()
    return p


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m backend.tests.demo_data <new-file.db>")
    print(f"Demo database written: {make_demo_db(sys.argv[1])}")
