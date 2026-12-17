"""Video Lab windows and Next-Level Ideas evidence packs: stored data only, groups kept apart, no
derived figures, creative parts left to Claude (off)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from backend.app.models import AudienceQuestion, CommentFetch, Video, VideoSnapshot
from backend.app.services.idea_blueprint import CREATIVE_PENDING, build_ideas
from backend.app.services.research_context import build_context
from backend.app.services.video_lab import WindowError, video_lab, window_bounds
from backend.tests.test_research_context import NOW, tc, world  # noqa: F401  (fixtures)


def test_window_bounds_presets_and_custom():
    lo, hi = window_bounds("7d", now=NOW)
    assert hi == NOW and lo == NOW - timedelta(days=7)
    lo, hi = window_bounds("24h", now=NOW)
    assert lo == NOW - timedelta(hours=24)
    lo, hi = window_bounds("custom", "2026-12-01", "2026-12-03", now=NOW)
    assert lo == datetime(2026, 12, 1, tzinfo=timezone.utc) and hi == datetime(2026, 12, 4, tzinfo=timezone.utc)


@pytest.mark.parametrize("w,a,b", [("custom", "", ""), ("custom", "2026-12-05", "2026-12-01"),
                                   ("custom", "yesterday", "2026-12-01"), ("90d", "", "")])
def test_window_errors(w, a, b):
    with pytest.raises(WindowError):
        window_bounds(w, a, b, now=NOW)


def test_video_lab_window_and_group_separation(session, world):
    ctx = build_context(session, "https://www.youtube.com/@survivalpulsezone")
    rows = video_lab(session, ctx, "7d", now=NOW)
    titles = [r.video.title for r in rows]
    assert titles and all("phone" not in t.lower() for t in titles)          # tech group kept out
    assert all(NOW - timedelta(days=7) <= r.video.published_at.replace(tzinfo=timezone.utc) for r in rows)
    one_day = video_lab(session, ctx, "24h", now=NOW)
    assert len(one_day) < len(rows)
    assert any(r.owned for r in rows) and all(r.owned == (r.video.channel_id == world["own_gun"].id) for r in rows)


def test_video_lab_sort_by_raw_views(session, world):
    ctx = build_context(session, "lever action rifle")
    rows = video_lab(session, ctx, "30d", now=NOW)
    assert len(rows) >= 3
    for i, r in enumerate(rows):
        session.add(VideoSnapshot(video_id=r.video.id, view_count=(i + 1) * 100, like_count=None,
                                  comment_count=5, collected_at=NOW))
    session.commit()
    by_views = video_lab(session, ctx, "30d", sort="views", now=NOW)
    counts = [r.snapshot.view_count for r in by_views]
    assert counts == sorted(counts, reverse=True)
    newest = video_lab(session, ctx, "30d", sort="newest", now=NOW)
    dates = [r.video.published_at for r in newest]
    assert dates == sorted(dates, reverse=True)


def test_video_lab_page_has_no_derived_labels(tc, world):
    t = tc.get("/research/videos", params={"q": "lever action rifle", "window": "30d"}).text.lower()
    assert "lever action rifle" in t and "collected (utc)" in t
    body = t.split("<main", 1)[-1]
    for word in ("viral video", "outlier score", "views per day:", "trending now"):
        assert word not in body
    bad = tc.get("/research/videos", params={"q": "rifle", "window": "custom", "start": "x", "end": "y"})
    assert bad.status_code == 200 and "custom dates need" in bad.text.lower()


def test_ideas_from_owned_channel_have_all_parts(session, world):
    ctx = build_context(session, "https://www.youtube.com/@survivalpulsezone")
    ideas = build_ideas(session, ctx)
    assert ideas and all(i.source == "opportunity" for i in ideas)
    i = next(x for x in ideas if "suppressor" in x.subniche)
    assert i.topic and i.niche and i.fit.startswith("Your channel Survival Pulse Zone")
    assert i.audience_hypothesis.startswith("Hypothesis, not measured")
    assert i.references and all(r.url.startswith("https://www.youtube.com/watch?v=") for r in i.references)
    assert {r.channel for r in i.references} <= {"Rifle Bench", "Lever Gun Life"}       # never Phone Lab
    assert "stored videos from" in i.evidence[0] and i.gap and i.angle and i.structure and i.research_needed
    assert any("not YouTube search volume" in x for x in i.limitations) and i.next_action
    assert i.titles == [] and i.hooks == [] and i.thumbnails == [] and i.creative_note == CREATIVE_PENDING
    # no copied reference titles anywhere in the idea's own words
    own_text = " ".join([i.topic, i.angle, *i.structure])
    assert not any(r.title.lower() in own_text.lower() for r in i.references)


def test_ideas_without_own_channel_use_phrases_and_say_so(session, world):
    ctx = build_context(session, "chicken curry")
    ideas = build_ideas(session, ctx)
    assert ideas == [] or all(i.source == "phrase" and "Not compared with your uploads" in i.gap for i in ideas)
    ctx2 = build_context(session, "lever action rifle")
    for i in build_ideas(session, ctx2):
        assert "Phone Lab" not in {r.channel for r in i.references} or ctx2.group is None


def test_ideas_quote_stored_viewer_questions(session, world):
    ctx = build_context(session, "https://www.youtube.com/@survivalpulsezone")
    first = build_ideas(session, ctx)[0]
    vid = first.references[0].url.rsplit("=", 1)[1]
    f = CommentFetch(youtube_video_id=vid, fetched_at=NOW, outcome="ok")
    session.add(f)
    session.flush()
    session.add(AudienceQuestion(fetch_id=f.id, youtube_video_id=vid, youtube_comment_id="c1",
                                 text=f"Does {first.subniche} work with a scope?", position=0))
    session.commit()
    again = build_ideas(session, build_context(session, "https://www.youtube.com/@survivalpulsezone"))[0]
    assert again.audience_interest == [f"Does {first.subniche} work with a scope?"]


def test_ideas_write_nothing(session, world):
    before = session.scalar(select(func.count()).select_from(Video))
    build_ideas(session, build_context(session, "https://www.youtube.com/@survivalpulsezone"))
    assert session.scalar(select(func.count()).select_from(Video)) == before
    assert not session.new and not session.dirty


def test_ideas_page(tc, world):
    t = tc.get("/research/ideas", params={"q": "https://www.youtube.com/@survivalpulsezone"}).text
    assert "Next-Level Ideas" in t and "Reference videos" in t and "Claude is off" in t
    assert "Phone Lab" not in t
    assert "/research/ideas?q=" in tc.get("/research", params={"q": "https://www.youtube.com/@survivalpulsezone"}).text
