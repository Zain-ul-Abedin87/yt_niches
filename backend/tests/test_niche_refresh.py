"""Milestone G: keep one niche up to date without Windows Task Scheduler. MOCKED DATA only: a fake YouTube
client and a temporary database. Nothing here calls YouTube for real, registers a scheduled task or spends
live quota. The page checks are in-process HTTP, not a browser.

Covers the per-search states (never, recent, due, ready, off), the worst-case quota estimate against what is
left today, bulk schedule changes (no quota), group separation, run history read from the job record, the
refresh page, and the Run button's three refusals (nothing to run, over the estimate, box not ticked) before
it runs only the searches the plan listed.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

import pytest
from sqlalchemy import select

from backend.app.collectors.quota import UNIT_COST, quota_day
from backend.app.config import get_settings
from backend.app.models import DiscoveryQuery, QuotaUsage
from backend.app.services import groups as G
from backend.app.services import niche_radar as NR
from backend.app.services import niche_refresh as NF
from backend.app.services.discovery import add_query
from backend.tests.test_niche_radar import _researched_tech


def _grp(session, slug):
    return G.get_group(session, slug)


def _plan(session, cat, group="technology", now=None, settings=None):
    return NF.refresh_plan(session, cat, _grp(session, group) if group else None,
                           settings or get_settings(), now=now)


# ---------------------------------------------------------------- states and estimate

def test_states_follow_last_run_schedule_and_enabled(session, client, fake):
    cat, q = _researched_tech(session, client, fake)
    q2, _ = add_query(session, "robot mop", niche="Robot vacuums", group="technology", schedule="daily")
    q3, _ = add_query(session, "lidar", niche="Robot vacuums", group="technology", schedule="weekly")
    q4, _ = add_query(session, "robot vacuum vs", niche="Robot vacuums", group="technology")
    now = datetime.now(timezone.utc)
    q2.last_run_at = now - timedelta(hours=21)   # daily: due after 20 h
    q3.last_run_at = now - timedelta(days=2)     # weekly: past the guard, not yet due
    q4.enabled = False
    session.commit()

    p = _plan(session, cat, now=now)
    by = {s.query.query_text: s for s in p.searches}
    assert by["robot vacuum review"].state == "recent"     # just ran in _researched_tech
    assert by["robot mop"].state == "due"
    assert by["lidar"].state == "ready"
    assert by["lidar"].next_due_at is not None and by["lidar"].next_due_at > now
    assert by["robot vacuum vs"].state == "off"
    assert {s.query.query_text for s in p.to_run} == {"robot mop", "lidar"}
    assert by["robot vacuum review"].last_results == 3     # the three fake videos it recorded
    assert by["robot mop"].last_results == 0
    assert p.last_researched is not None and p.age_days(now) == 0
    assert NF.runnable_ids(p) == [s.query.id for s in p.to_run]
    # a never-run search is runnable; the state text is plain words
    q5, _ = add_query(session, "robot vacuum cheap", niche="Robot vacuums", group="technology")
    session.commit()
    p = _plan(session, cat, now=now)
    s5 = next(s for s in p.searches if s.query.id == q5.id)
    assert s5.state == "never" and s5.runnable and s5.state_text == "Never run"


def test_estimate_is_worst_case_from_configured_costs_and_quota_left(session, client, fake):
    cat, q = _researched_tech(session, client, fake)
    a, _ = add_query(session, "robot mop", niche="Robot vacuums", group="technology", max_results=50)
    b, _ = add_query(session, "lidar", niche="Robot vacuums", group="technology", max_results=30)
    session.commit()
    s = get_settings()
    p = _plan(session, cat)
    e = p.estimate
    assert e.search_calls == 2 and e.search_units == 2 * s.search_unit_cost
    pages = -(-80 // 50)  # ceil(80 / 50) = 2
    assert e.default_units_max == pages * UNIT_COST["channels.list"] + pages * UNIT_COST["videos.list"]
    assert e.search_budget == s.search_daily_budget and e.default_budget == s.daily_quota_budget
    # what the earlier fake run used today is subtracted (the fake run wrote quota rows)
    used_search = session.scalar(select(QuotaUsage.units).where(
        QuotaUsage.quota_day == quota_day(), QuotaUsage.endpoint == "search.list")) or 0
    assert used_search >= 1
    assert e.search_left == s.search_daily_budget - used_search
    assert e.fits

    # a smaller search budget than the plan needs: does not fit
    tight = s.model_copy(update={"search_daily_budget": used_search + 1})
    assert not _plan(session, cat, settings=tight).estimate.fits
    # nothing runnable: an empty estimate that trivially fits
    for x in (a, b):
        x.enabled = False
    session.commit()
    e0 = _plan(session, cat).estimate
    assert (e0.search_calls, e0.search_units, e0.default_units_max) == (0, 0, 0)


def test_unsaved_seeds_notes_and_empty_niche(session, client, fake):
    cat, q = _researched_tech(session, client, fake)
    p = _plan(session, cat)
    assert "robot mop" in p.unsaved_seeds and "robot vacuum review" not in p.unsaved_seeds
    assert any("30 days" in n or f"{get_settings().snapshot_retention_days} days" in n for n in p.notes)
    assert not any("daily research job" in n for n in p.notes)   # all manual so far
    q.schedule = "daily"
    session.commit()
    assert any("Windows scheduled task you set up" in n for n in _plan(session, cat).notes)

    empty = NR.save_category(session, name="Hand planes", seeds="hand plane restoration")
    session.commit()
    pe = _plan(session, empty)
    assert pe.searches == [] and pe.last_researched is None and pe.age_days(datetime.now(timezone.utc)) is None
    assert any("no saved searches yet" in n for n in pe.notes)
    assert pe.unsaved_seeds == ["hand plane restoration"]


def test_set_schedule_changes_only_this_niche_in_this_group(session, client, fake):
    cat, q = _researched_tech(session, client, fake)
    other, _ = add_query(session, "robot mop", group="firearms-survival")  # a seed, in the other group
    unrelated, _ = add_query(session, "lever action", niche="Lever guns", group="technology")
    session.commit()
    n = NF.set_schedule(session, cat, _grp(session, "technology"), "weekly")
    assert n == 1
    session.refresh(q), session.refresh(other), session.refresh(unrelated)
    assert (q.schedule, other.schedule, unrelated.schedule) == ("weekly", "manual", "manual")
    assert NF.set_schedule(session, cat, _grp(session, "technology"), "weekly") == 0   # already set
    with pytest.raises(ValueError):
        NF.set_schedule(session, cat, _grp(session, "technology"), "hourly")
    session.refresh(q)
    assert q.schedule == "weekly"
    # the firearms group's plan sees only its own search
    pf = _plan(session, cat, group="firearms-survival")
    assert [s.query.id for s in pf.searches] == [other.id]
    assert pf.history == []                           # its search never ran


def test_history_reads_discovery_jobs_for_this_niche_only(session, client, fake):
    from backend.app.services.discovery import run_discovery
    cat, q = _researched_tech(session, client, fake)
    fake.search_results["lever action"] = []
    lq, _ = add_query(session, "lever action", niche="Lever guns", group="firearms-survival")
    session.commit()
    run_discovery(session, client, query_ids=[lq.id])
    session.commit()
    h = _plan(session, cat).history
    assert len(h) == 1
    assert h[0].searches == ["robot vacuum review"] and h[0].results == 3 and h[0].new_channels == 3
    assert h[0].status in ("succeeded", "partial")


# ---------------------------------------------------------------- pages and the Run button

@pytest.fixture()
def tc(client, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    return _tc(client, monkeypatch)


def test_refresh_page_shows_freshness_estimate_and_no_invented_metrics(session, client, fake, tc):
    cat, q = _researched_tech(session, client, fake)
    add_query(session, "robot mop", niche="Robot vacuums", group="technology")
    session.commit()
    r = tc.get(f"/niches/{cat.slug}/refresh?group=technology")
    assert r.status_code == 200
    for anchor in ('id="refresh-freshness"', 'id="refresh-estimate"', 'id="refresh-searches"',
                   'id="refresh-schedule-form"', 'id="refresh-history"', 'id="refresh-run-form"',
                   'name="confirm"', 'class="refresh-search-units"', 'class="refresh-default-units"'):
        assert anchor in r.text, anchor
    assert 'data-state="recent"' in r.text and 'data-state="never"' in r.text
    assert "Run 1 search" in r.text
    low = r.text.lower()
    for word in ("viral", "outlier", "search volume", "rpm", "revenue", "trending now", "growth score"):
        assert word not in low, word
    page = tc.get(f"/niches/{cat.slug}?group=technology")
    assert f"/niches/{cat.slug}/refresh" in page.text
    assert tc.get("/niches/no-such-thing/refresh", follow_redirects=False).status_code == 303


def test_run_refuses_without_confirm_then_runs_only_runnable_searches(session, client, fake, tc):
    cat, q = _researched_tech(session, client, fake)
    fake.add_video("UC" + "e" * 22, "ESESESESES2", 10, "2026-12-01T00:00:00Z", title="robot mop prueba")
    fake.search_results["robot mop"] = ["ESESESESES2"]
    m, _ = add_query(session, "robot mop", niche="Robot vacuums", group="technology")
    session.commit()
    before = len(fake.calls)
    r = tc.post(f"/ui/niches/{cat.slug}/run?group=technology", data={}, follow_redirects=False)
    assert r.status_code == 303 and "tick the box" in unquote(r.headers["location"])
    assert len(fake.calls) == before

    r = tc.post(f"/ui/niches/{cat.slug}/run?group=technology", data={"confirm": "1"}, follow_redirects=False)
    assert r.status_code == 303 and "Search" in r.headers["location"]
    searched = [p.get("q") for res, p in fake.calls[before:] if res == "search"]
    assert searched == ["robot mop"], fake.calls[before:]
    session.expire_all()
    assert session.get(DiscoveryQuery, m.id).last_run_at is not None

    # now every search ran recently: nothing to run, no calls
    after = len(fake.calls)
    r = tc.post(f"/ui/niches/{cat.slug}/run?group=technology", data={"confirm": "1"}, follow_redirects=False)
    assert "Nothing to run" in unquote(r.headers["location"])
    assert len(fake.calls) == after


def test_run_refuses_when_estimate_does_not_fit(session, client, fake, tc, monkeypatch):
    import backend.app.ui as ui
    cat, q = _researched_tech(session, client, fake)
    add_query(session, "robot mop", niche="Robot vacuums", group="technology")
    session.commit()
    s = get_settings()
    monkeypatch.setattr(ui, "get_settings", lambda: s.model_copy(update={"search_daily_budget": 0}))
    before = len(fake.calls)
    r = tc.post(f"/ui/niches/{cat.slug}/run?group=technology", data={"confirm": "1"}, follow_redirects=False)
    assert "more than the quota left today" in unquote(r.headers["location"])
    assert len(fake.calls) == before


def test_schedule_post_changes_schedule_and_runs_nothing(session, client, fake, tc):
    cat, q = _researched_tech(session, client, fake)
    session.commit()
    before = len(fake.calls)
    r = tc.post(f"/ui/niches/{cat.slug}/schedule?group=technology", data={"schedule": "daily"},
                follow_redirects=False)
    loc = unquote(r.headers["location"])
    assert "Nothing ran and no quota was used" in loc and "1 saved search" in loc
    session.expire_all()
    assert session.get(DiscoveryQuery, q.id).schedule == "daily"
    bad = tc.post(f"/ui/niches/{cat.slug}/schedule?group=technology", data={"schedule": "hourly"},
                  follow_redirects=False)
    assert "Schedule must be one of" in unquote(bad.headers["location"])
    assert len(fake.calls) == before


def test_refresh_link_shows_on_a_niche_with_nothing_stored(session, client, fake, tc):
    cat = NR.save_category(session, name="Hand planes", seeds="hand plane restoration")
    session.commit()
    page = tc.get(f"/niches/{cat.slug}")
    assert page.status_code == 200 and f'href="/niches/{cat.slug}/refresh"' in page.text
    r = tc.get(f"/niches/{cat.slug}/refresh")
    assert r.status_code == 200 and 'id="refresh-nothing"' in r.text and "no saved searches yet" in r.text
