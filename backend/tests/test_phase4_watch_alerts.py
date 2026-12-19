"""Phase 4: watchlists, the watch scheduler, competitor upload monitoring and alerts.

MOCKED: fake YouTube client (conftest.FakeYouTube) and a throwaway in-memory database. No quota, no AI, no Windows
task. Proves the rules: opt-in, allowance before spend, no duplicate runs, recovery after a crash, limited retries,
cancellation, no AI calls, group isolation, and alerts that appear once."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from backend.app.config import get_settings
from backend.app.models import Alert, Channel, DiscoveryQuery, ResearchJob, Video, VideoSnapshot, WatchItem, utcnow
from backend.app.services import alerts as A
from backend.app.services import groups as G
from backend.app.services import upload_monitor as UM
from backend.app.services import watch_scheduler as WS
from backend.app.services import watchlist as W
from backend.tests.test_research_context import _ch, _vids, world  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def no_ai(monkeypatch):
    """Any attempt to reach a paid model during these tests fails loudly."""
    from backend.app.services import ai_assistant as AIA

    def boom(*a, **k):
        raise AssertionError("Phase 4 watching must never call an AI model")
    for name in ("call_claude", "generate_brief", "_call"):
        if hasattr(AIA, name):
            monkeypatch.setattr(AIA, name, boom)


def _settings(**kw):
    s = get_settings().model_copy(update=kw)
    return s


# ---------------------------------------------------------------------------- watchlist
def test_add_items_of_every_kind_and_refuse_duplicates(session, world):
    gun = world["gun"]
    ch = W.add_item(session, kind="channel", value=str(world["r1"].id), group=gun)
    kw = W.add_item(session, kind="keyword", value="Lever action  rifle", group=gun, schedule="daily")
    assert ch.label == "Rifle Bench" and ch.target_key == world["r1"].youtube_channel_id
    assert kw.query_id is not None and session.get(DiscoveryQuery, kw.query_id).schedule == "manual"
    with pytest.raises(W.WatchError, match="already watch"):
        W.add_item(session, kind="keyword", value="lever action rifle", group=gun)
    with pytest.raises(W.WatchError, match="already watch"):
        W.add_item(session, kind="channel", value=world["r1"].handle, group=gun)
    # the same keyword in another research group is a different item
    W.add_item(session, kind="keyword", value="lever action rifle", group=world["tech"])
    with pytest.raises(W.WatchError, match="your own channel"):
        W.add_item(session, kind="channel", value=str(world["own_gun"].id), group=gun)
    with pytest.raises(W.WatchError, match="isn't stored"):
        W.add_item(session, kind="channel", value="@nobody-here", group=gun)
    with pytest.raises(W.WatchError, match="Type what"):
        W.add_item(session, kind="topic", value="   ", group=gun)
    with pytest.raises(W.WatchError):
        W.add_item(session, kind="unknown", value="x", group=gun)
    assert [i.label for i in W.items(session, gun)] == ["Rifle Bench", "Lever action rifle"]


def test_status_shows_schedule_freshness_cost_and_blocks(session, world):
    s = _settings()
    gun = world["gun"]
    it = W.add_item(session, kind="channel", value=str(world["r1"].id), group=gun, schedule="daily")
    now = utcnow()
    st = W.status(session, it, s, now)
    assert st.fresh_key == "never" and st.units == W.CHANNEL_RUN_UNITS and st.due_now
    assert "Tracking is off" not in st.blocked   # discovered channels are enabled by default
    world["r1"].is_enabled = False
    assert "Tracking is off" in W.status(session, it, s, now).blocked
    it.last_success_at = now - timedelta(days=8)
    assert W.status(session, it, s, now).fresh_key == "stale"
    it.last_success_at = now - timedelta(hours=2)
    st = W.status(session, it, s, now)
    assert st.fresh_key == "fresh" and not st.due_now and st.next_due > now
    W.set_paused(it, True)
    assert W.status(session, it, s, now).next_due is None
    kw = W.add_item(session, kind="keyword", value="survival knife", group=gun)
    st = W.status(session, kw, s, now)
    assert st.search_units == 1 and st.next_due is None   # manual: never scheduled


def test_items_are_kept_inside_their_research_group(session, world):
    it = W.add_item(session, kind="keyword", value="budget phone", group=world["tech"])
    with pytest.raises(W.WatchError):
        W.get_item(session, it.id, world["gun"])
    assert W.get_item(session, it.id, world["tech"]) is it
    assert W.items(session, world["gun"]) == []


# ---------------------------------------------------------------------------- scheduler
def _channel_world(fake, session, world):
    """r1 as a real channel in the fake API with one new upload."""
    r1 = world["r1"]
    fake.add_channel(r1.youtube_channel_id, "riflebench")
    r1.uploads_playlist_id = "UU" + r1.youtube_channel_id[2:]
    fake.add_video(r1.youtube_channel_id, "newvid00001", 1234,
                   (utcnow() - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ"), title="Brand new lever review")
    session.commit()
    return r1


def test_scheduled_run_does_nothing_until_switched_on(session, world, client, fake):
    s = _settings()
    W.add_item(session, kind="channel", value=str(world["r1"].id), group=world["gun"], schedule="daily")
    session.commit()
    res = WS.run_watches(session, client, s, scheduled=True)
    assert res.status == "skipped" and "off" in res.reason
    assert fake.calls == []
    with pytest.raises(W.WatchError, match="above 0"):
        WS.save_settings(session, enabled=True, daily_units=0, settings=s)
    with pytest.raises(W.WatchError, match="can't be more"):
        WS.save_settings(session, enabled=True, daily_units=s.daily_quota_budget + 1, settings=s)


def test_manual_run_needs_an_allowance_and_a_key(session, world, client, fake):
    s = _settings()
    it = W.add_item(session, kind="channel", value=str(world["r1"].id), group=world["gun"])
    session.commit()
    assert WS.run_watches(session, client, s, item_ids=[it.id], group=world["gun"], allowance_units=0).status == "refused"
    assert WS.run_watches(session, None, s, item_ids=[it.id], group=world["gun"], allowance_units=10).status == "refused"
    assert fake.calls == []


def test_manual_channel_run_collects_and_alerts_once(session, world, client, fake):
    s = _settings()
    _channel_world(fake, session, world)
    it = W.add_item(session, kind="channel", value=str(world["r1"].id), group=world["gun"])
    session.commit()   # uploads stored before you followed the channel are not news; the new one is
    res = WS.run_watches(session, client, s, item_ids=[it.id], group=world["gun"], allowance_units=10)
    assert res.status == "succeeded", res
    assert res.outcomes[0].new_results == 1 and 1 <= res.units_used <= W.CHANNEL_RUN_UNITS
    it = session.get(WatchItem, it.id)
    assert it.last_success_at is not None and it.consecutive_failures == 0
    ups = [a for a in session.scalars(select(Alert).where(Alert.category == "upload"))]
    assert len(ups) == 1 and "published" in ups[0].message and "collected" in ups[0].message
    assert ups[0].group_id == world["gun"].id
    assert A.refresh_alerts(session, s) == 0      # nothing new: never a second copy
    job = session.scalar(select(ResearchJob).where(ResearchJob.job_type == "watch"))
    assert job.status == "succeeded" and json.loads(job.detail_json)["units_used"] == res.units_used


def test_allowance_is_checked_before_any_call(session, world, client, fake):
    s = _settings()
    _channel_world(fake, session, world)
    it = W.add_item(session, kind="channel", value=str(world["r1"].id), group=world["gun"])
    session.commit()
    res = WS.run_watches(session, client, s, item_ids=[it.id], group=world["gun"], allowance_units=1)
    assert res.outcomes[0].status == "skipped" and "allowance" in res.outcomes[0].reason
    assert fake.calls == [] and res.units_used == 0


def test_items_of_another_group_are_never_run(session, world, client, fake):
    s = _settings()
    it = W.add_item(session, kind="channel", value=str(world["t1"].id), group=world["tech"])
    session.commit()
    res = WS.run_watches(session, client, s, item_ids=[it.id], group=world["gun"], allowance_units=50)
    assert res.outcomes == [] and fake.calls == []


def test_keyword_run_uses_discovery_and_repeat_guard(session, world, client, fake):
    s = _settings()
    r1 = _channel_world(fake, session, world)
    fake.search_results["pcp air rifle"] = ["newvid00001"]
    it = W.add_item(session, kind="keyword", value="pcp air rifle", group=world["gun"])
    session.commit()
    res = WS.run_watches(session, client, s, item_ids=[it.id], group=world["gun"], allowance_units=20)
    assert res.outcomes[0].status == "succeeded" and res.outcomes[0].new_results == 1
    n_calls = len(fake.calls)
    again = WS.run_watches(session, client, s, item_ids=[it.id], group=world["gun"], allowance_units=20)
    assert again.outcomes[0].status == "skipped" and "20 hours" in again.outcomes[0].reason
    assert len(fake.calls) == n_calls      # the repeat guard spent nothing
    assert session.scalar(select(func.count(Alert.id)).where(Alert.category == "research")) == 1


def test_second_run_is_refused_while_one_runs_and_a_dead_run_is_recovered(session, world, client, fake):
    s = _settings()
    it = W.add_item(session, kind="channel", value=str(world["r1"].id), group=world["gun"])
    session.add(ResearchJob(job_type="watch", status="running", started_at=utcnow()))
    session.commit()
    res = WS.run_watches(session, client, s, item_ids=[it.id], group=world["gun"], allowance_units=10)
    assert res.status == "refused" and "in progress" in res.reason and fake.calls == []
    # the PC slept: a run left "running" for 7 hours no longer blocks, and is marked failed
    job = session.scalar(select(ResearchJob).where(ResearchJob.job_type == "watch"))
    job.started_at = utcnow() - timedelta(hours=7)
    session.commit()
    _channel_world(fake, session, world)
    res = WS.run_watches(session, client, s, item_ids=[it.id], group=world["gun"], allowance_units=10)
    assert res.status == "succeeded"
    assert session.get(ResearchJob, job.id).status == "failed"


def test_scheduled_failures_are_limited_then_the_item_pauses(session, world, client, fake):
    s = _settings()
    WS.save_settings(session, enabled=True, daily_units=100, settings=s)
    r1 = world["r1"]
    r1.uploads_playlist_id = "UUnothing"
    fake.add_channel(r1.youtube_channel_id, "riflebench")
    it = W.add_item(session, kind="channel", value=str(r1.id), group=world["gun"], schedule="daily")
    session.commit()
    for i in range(W.MAX_FAILURES):
        fake.fail_next = [(500, "backendError")] * 10
        it = session.get(WatchItem, it.id)
        it.last_attempt_at, it.last_success_at = None, None   # due again
        session.commit()
        res = WS.run_watches(session, client, s, scheduled=True)
        assert res.outcomes and res.outcomes[0].status == "failed", res
    it = session.get(WatchItem, it.id)
    assert it.paused and it.consecutive_failures == W.MAX_FAILURES
    assert "Paused after" in res.outcomes[0].reason
    fails = session.scalars(select(Alert).where(Alert.category == "collection")).all()
    assert fails and any("paused" in a.message for a in fails)
    # paused: the next scheduled run takes nothing
    assert WS.run_watches(session, client, s, scheduled=True).outcomes == []
    W.set_paused(it, False)
    assert it.consecutive_failures == 0


def test_daily_allowance_is_shared_across_scheduled_runs(session, world, client, fake, monkeypatch):
    s = _settings()
    WS.save_settings(session, enabled=True, daily_units=3, settings=s)
    W.add_item(session, kind="channel", value=str(world["r1"].id), group=world["gun"], schedule="daily")
    session.commit()
    monkeypatch.setattr(WS, "watch_units_today", lambda *a, **k: 3)
    res = WS.run_watches(session, client, s, scheduled=True)
    assert res.status == "skipped" and "used up" in res.reason and fake.calls == []


def test_stop_is_honoured_between_items(session, world, client, fake, monkeypatch):
    s = _settings()
    a = W.add_item(session, kind="channel", value=str(world["r1"].id), group=world["gun"])
    b = W.add_item(session, kind="channel", value=str(world["r2"].id), group=world["gun"])
    session.commit()
    real = WS._run_one

    def first_then_stop(session_, *args, **kw):
        out = real(session_, *args, **kw)
        WS.request_cancel(session_)
        return out
    monkeypatch.setattr(WS, "_run_one", first_then_stop)
    _channel_world(fake, session, world)
    res = WS.run_watches(session, client, s, item_ids=[a.id, b.id], group=world["gun"], allowance_units=50)
    assert res.cancelled and len(res.outcomes) == 1


def test_quota_left_today_is_respected(session, world, client, fake):
    s = _settings(daily_quota_budget=2)
    it = W.add_item(session, kind="channel", value=str(world["r1"].id), group=world["gun"])
    session.commit()
    res = WS.run_watches(session, client, s, item_ids=[it.id], group=world["gun"], allowance_units=50)
    assert res.outcomes[0].status == "skipped" and "quota" in res.outcomes[0].reason.lower()
    assert fake.calls == []


# ---------------------------------------------------------------------------- uploads
def test_followed_uploads_windows_keep_published_and_collected_apart(session, world):
    gun = world["gun"]
    r1 = world["r1"]
    W.add_item(session, kind="channel", value=str(r1.id), group=gun)
    now = utcnow()
    v_new = Video(youtube_video_id="pub2hoursAgo", channel_id=r1.id, title="Two hours old",
                  published_at=now - timedelta(hours=2), first_seen_at=now - timedelta(minutes=30))
    v_old = Video(youtube_video_id="pub10daysAgo", channel_id=r1.id, title="Ten days old",
                  published_at=now - timedelta(days=10), first_seen_at=now - timedelta(days=9))
    session.add_all([v_new, v_old])
    session.flush()
    session.add(VideoSnapshot(video_id=v_new.id, collected_at=now - timedelta(minutes=30), view_count=4321))
    session.commit()
    rows = UM.followed_uploads(session, gun, "6h", now=now)
    assert [r.video.title for r in rows] == ["Two hours old"]
    r = rows[0]
    assert r.views_at_collection == 4321 and r.collected_at > r.published_at and r.is_new
    assert r.url.endswith("pub2hoursAgo")
    assert [x.video.title for x in UM.followed_uploads(session, gun, "1h", now=now)] == []
    assert "Ten days old" in [x.video.title for x in UM.followed_uploads(session, gun, "30d", now=now)]
    # another group follows nobody: nothing leaks
    assert UM.followed_uploads(session, world["tech"], "30d", now=now) == []
    UM.mark_seen(session, gun, now)
    assert not UM.followed_uploads(session, gun, "6h", now=now)[0].is_new
    with pytest.raises(ValueError):
        UM.followed_uploads(session, gun, "2y")


# ---------------------------------------------------------------------------- alerts
def test_alert_kinds_prefs_scope_read_and_dismiss(session, world):
    s = _settings()
    gun, tech = world["gun"], world["tech"]
    now = utcnow()
    it = W.add_item(session, kind="keyword", value="survival knife", group=gun, schedule="daily")
    it.last_success_at, it.last_new_results = now - timedelta(days=9), 4
    it.last_attempt_at, it.last_error = now - timedelta(hours=1), "quotaExceeded"
    t = W.add_item(session, kind="keyword", value="budget phone", group=tech)
    t.last_success_at, t.last_new_results = now, 2
    session.commit()
    added = A.refresh_alerts(session, s, now=now)
    cats = {A.category_of(a) for a in session.scalars(select(Alert))}
    assert {"research", "collection", "stale"} <= cats and added >= 4
    assert A.refresh_alerts(session, s, now=now) == 0
    gun_rows = A.list_alerts(session, gun)
    assert gun_rows and all(r.alert.group_id in (gun.id, None) for r in gun_rows)
    assert not any("budget phone" in r.alert.message for r in gun_rows)
    tech_ids = [r.alert.id for r in A.list_alerts(session, tech)]
    assert A.mark_read(session, tech_ids, gun) == 0         # another group's alerts can't be touched
    assert A.mark_read(session, [gun_rows[0].alert.id], gun) == 1
    assert A.dismiss(session, [gun_rows[1].alert.id], gun) == 1
    assert gun_rows[1].alert.id not in [r.alert.id for r in A.list_alerts(session, gun)]
    assert A.mark_all_read(session, gun) >= 1 and A.unread_count(session, gun) == 0
    # preferences: switched-off kinds add nothing new
    research_tech = select(func.count(Alert.id)).where(Alert.category == "research", Alert.group_id == tech.id)
    before = session.scalar(research_tech)
    A.save_prefs(session, tech, {"upload"})
    t.last_success_at = now + timedelta(minutes=5)
    session.commit()
    A.refresh_alerts(session, s, now=now + timedelta(minutes=6))
    assert session.scalar(research_tech) == before == 1
    assert A.load_prefs(session, tech)["research"] is False and A.load_prefs(session, gun)["research"] is True


def test_quota_and_saved_idea_alerts(session, world, monkeypatch):
    from backend.app.services import intelligence as I
    s = _settings(daily_quota_budget=100)
    monkeypatch.setattr(WS, "units_used_today", lambda *a, **k: 90)
    vid = session.scalar(select(Video).where(Video.channel_id == world["r1"].id))
    o = I.create_opportunity(session, title="Lever action rifle ammo guide", group="firearms-survival",
                             evidence=[{"kind": "video", "ref": vid.youtube_video_id}])
    o.updated_at = utcnow() - timedelta(days=20)
    session.commit()
    A.refresh_alerts(session, s)
    cats = [A.category_of(a) for a in session.scalars(select(Alert))]
    assert "quota" in cats and "idea" in cats
    # links are app paths only
    assert all((a.link or "/").startswith("/") for a in session.scalars(select(Alert)))


def test_legacy_alerts_still_show_and_old_mark_read_works(session, world):
    session.add(Alert(alert_type="new_channel", channel_id=world["r1"].id, message="New channel found"))
    session.commit()
    rows = A.list_alerts(session, world["gun"])
    assert rows and rows[0].category == "review" and rows[0].link == f"/channels/{world['r1'].id}"


# ---------------------------------------------------------------------------- migration and CLI
def test_migration_keeps_old_alerts_and_downgrades_cleanly(tmp_path):
    import sqlite3

    from alembic import command
    from alembic.config import Config

    from backend.app.migrate import upgrade_to_head
    url = f"sqlite:///{tmp_path / 'm.db'}"
    from backend.app import migrate as M
    cfg = M._config(url) if hasattr(M, "_config") else None
    if cfg is None:
        pytest.skip("migrate has no config helper")
    command.upgrade(cfg, "c6e8a0b2d4f6")
    con = sqlite3.connect(tmp_path / "m.db")
    con.execute("INSERT INTO alerts (alert_type, message, created_at, delivered_via) "
                "VALUES ('new_channel', 'old alert', '2026-12-18 10:00:00', 'in_app')")
    con.commit()
    con.close()
    upgrade_to_head(url)
    con = sqlite3.connect(tmp_path / "m.db")
    assert con.execute("SELECT message, category, dedupe_key FROM alerts").fetchall() == [("old alert", None, None)]
    assert {"watch_items", "daily_idea_picks"} <= {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
    con.close()
    command.downgrade(cfg, "c6e8a0b2d4f6")
    con = sqlite3.connect(tmp_path / "m.db")
    names = {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
    assert "watch_items" not in names and con.execute("SELECT message FROM alerts").fetchall() == [("old alert",)]
    con.close()


def test_cli_watch_run_is_off_by_default(monkeypatch, capsys):
    from backend.app import cli
    rc = cli.main(["watch-run", "--check"])
    out = capsys.readouterr().out
    assert rc == 3 and "scheduled watching: off" in out
