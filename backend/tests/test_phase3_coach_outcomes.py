"""Phase 3: Algorithm Coach (facts / observations / hypotheses / recommendations) and the idea-to-video feedback loop."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from backend.app.models import (Opportunity, OpportunityEvent, OwnAnalyticsRow, OwnAnalyticsRun, Video,
                                VideoSnapshot)
from backend.app.services import coach as C
from backend.app.services import outcomes as OUT
from backend.tests.test_research_context import NOW, tc, world  # noqa: F401  (pytest fixtures)


@pytest.mark.parametrize("raw,vid", [
    ("dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10", "dQw4w9WgXcQ"),
    ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
])
def test_parse_video_id(raw, vid):
    assert OUT.parse_video_id(raw) == vid


@pytest.mark.parametrize("raw", ["", "not a video", "https://example.com/watch?x=1", "abc"])
def test_parse_video_id_refuses_junk(raw):
    with pytest.raises(OUT.OutcomeError):
        OUT.parse_video_id(raw)


def _opp(session, group):
    o = Opportunity(group_id=group.id, title="Budget phone battery test", hypothesis="Battery tests may hold viewers")
    session.add(o)
    session.flush()
    return o


def test_link_records_history_and_shows_public_counts(session, world):
    v = session.scalar(select(Video).where(Video.channel_id == world["own_tech"].id))
    session.add(VideoSnapshot(video_id=v.id, collected_at=v.published_at + timedelta(hours=30), view_count=1234,
                              like_count=None, comment_count=7))
    o = _opp(session, world["tech"])
    OUT.link(session, o, f"https://youtu.be/{v.youtube_video_id}")
    ev = session.scalar(select(OpportunityEvent).where(OpportunityEvent.opportunity_id == o.id))
    assert ev.field == "published_video_id" and ev.new_value == v.youtube_video_id
    out = OUT.outcome(session, o)
    assert out.video.id == v.id and out.owned
    s = out.snapshots[0]
    assert s["views"] == 1234 and s["likes"] is None and round(s["hours_after"]) == 30
    assert out.private is None and any("authorize" in n for n in out.notes)


def test_unknown_video_is_said_not_fetched(session, world):
    o = _opp(session, world["tech"])
    OUT.link(session, o, "zzzzzzzzzzz")
    out = OUT.outcome(session, o)
    assert out.video is None and "isn't stored yet" in out.notes[0]


def test_competitor_video_never_reads_private_rows(session, world):
    v = session.scalar(select(Video).where(Video.channel_id == world["t1"].id))
    run = OwnAnalyticsRun(youtube_channel_id=world["t1"].youtube_channel_id, start_date=date(2026, 11, 1),
                          end_date=date(2026, 11, 28), status="succeeded")
    session.add(run)
    session.flush()
    session.add(OwnAnalyticsRow(run_id=run.id, youtube_channel_id=world["t1"].youtube_channel_id,
                                report="top_videos", dim_value=v.youtube_video_id, views=99))
    o = _opp(session, world["tech"])
    OUT.link(session, o, v.youtube_video_id)
    out = OUT.outcome(session, o)
    assert not out.owned and out.private is None
    assert any("not marked as yours" in n for n in out.notes)


def test_owned_video_shows_private_row_with_not_available(session, world):
    v = session.scalar(select(Video).where(Video.channel_id == world["own_tech"].id))
    cid = world["own_tech"].youtube_channel_id
    run = OwnAnalyticsRun(youtube_channel_id=cid, start_date=date(2026, 11, 1), end_date=date(2026, 11, 28),
                          status="succeeded")
    session.add(run)
    session.flush()
    session.add(OwnAnalyticsRow(run_id=run.id, youtube_channel_id=cid, report="top_videos",
                                dim_value=v.youtube_video_id, views=500, average_view_percentage=41.0))
    o = _opp(session, world["tech"])
    OUT.link(session, o, v.youtube_video_id)
    out = OUT.outcome(session, o)
    assert out.private["views"] == 500 and out.private["video_thumbnail_impressions_ctr"] is None
    assert out.private_period == "2026-11-01 to 2026-11-28"


def test_unlink(session, world):
    o = _opp(session, world["tech"])
    OUT.link(session, o, "dQw4w9WgXcQ")
    OUT.unlink(session, o)
    assert o.published_video_id is None and OUT.outcome(session, o) is None


def test_outcome_page_link_and_refusal(tc, session, world):
    o = _opp(session, world["tech"])
    session.commit()
    r = tc.post(f"/ui/opportunities/{o.id}/published", data={"video": "nonsense"}, follow_redirects=True)
    assert "11-character id" in r.text
    r = tc.post(f"/ui/opportunities/{o.id}/published", data={"video": "https://youtu.be/dQw4w9WgXcQ"},
                follow_redirects=True)
    assert r.status_code == 200 and 'id="outcome"' in r.text and "isn&#39;t stored yet" in r.text


# ---- Algorithm Coach -------------------------------------------------------------------------------

def test_facts_all_link_official_pages():
    assert len(C.FACTS) >= 15
    for text, url in C.FACTS.values():
        assert url.startswith(("https://support.google.com/youtube/", "https://www.youtube.com/howyoutubeworks/",
                               "https://developers.google.com/youtube/"))
        assert text and not any(w in text.lower() for w in ("guarantee", "viral", "will get"))


def test_coach_kinds_are_kept_apart_and_cite_real_facts(session, world):
    coaches = C.build(session, world["tech"], now=NOW)
    assert [c.channel.id for c in coaches] == [world["own_tech"].id]
    c = coaches[0]
    assert all(i.kind == "observation" for i in c.observations)
    assert all(i.kind == "hypothesis" for i in c.hypotheses)
    assert all(i.kind == "recommendation" for i in c.recommendations)
    for it in c.observations + c.hypotheses + c.recommendations:
        assert all(f in C.FACTS for f in it.facts)
    assert "5 uploads" in c.observations[0].text
    assert not c.private  # no private run stored


def test_coach_private_only_for_owned(session, world):
    cid = world["own_tech"].youtube_channel_id
    run = OwnAnalyticsRun(youtube_channel_id=cid, start_date=date(2026, 11, 1), end_date=date(2026, 11, 28),
                          status="succeeded")
    session.add(run)
    session.flush()
    session.add(OwnAnalyticsRow(run_id=run.id, youtube_channel_id=cid, report="top_videos", dim_value="x",
                                average_view_percentage=38.0, video_thumbnail_impressions_ctr=4.2))
    session.flush()
    c = C.coach_channel(session, world["own_tech"], NOW)
    assert c.private and any(i.source == "private" and "38%" in i.text for i in c.observations)
    comp = C.coach_channel(session, world["t1"], NOW)
    assert not comp.private


def test_coach_page_renders_labels(tc, world):
    r = tc.get("/coach")
    assert r.status_code == 200
    t = r.text
    for w in ("FACT", "OBSERVATION", "RECOMMENDATION", 'id="coach-facts"', "support.google.com/youtube/answer/141805"):
        assert w in t
    assert "FuturesTech" in t
