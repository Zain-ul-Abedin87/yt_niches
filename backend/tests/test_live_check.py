"""The one-command live check, run against the fake API (this proves the workflow, not the
real API: that only happens on the owner's PC with the owner's key)."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone

import httpx

from backend.app.collectors.quota import QuotaTracker
from backend.app.collectors.youtube_client import YouTubeClient
from backend.app.migrate import upgrade_to_head
from backend.app.services import live_check as lc

SPZ, TSL, FUT, RIVAL = "UC3mTsRpmU2NX3nlN2x1ojSA", "UCjEnj2fYaflPDtcA5ZY-Rew", "UCz_Myes574ihap2wmMDd45Q", "UC" + "r" * 22
KEY = "AIzaTESTKEY-live-check-0123456789"


def _iso(days_ago: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _world(fake):
    fake.add_channel(SPZ, "SurvivalPulseZone")
    fake.add_channel(TSL, "TheSurvivalLegacy")
    fake.add_channel(FUT, "futurestech")
    fake.add_channel(RIVAL, "RivalSecretTitle")
    for i in range(70):
        fake.add_video(SPZ, f"S{i:010d}", 100 + i, _iso(i + 1))
    fake.channels[SPZ]["statistics"]["videoCount"] = "70"
    for i in range(3):
        fake.add_video(TSL, f"T{i:010d}", 50, _iso(i + 1))
    for i in range(3):  # FuturesTech is owned since 2026-12-15, so its uploads are collected too
        fake.add_video(FUT, f"F{i:010d}", 70, _iso(i + 1))
    fake.add_video(RIVAL, "R0000000001", 900, _iso(2))
    fake.videos["R0000000001"]["snippet"]["title"] = "Secret Rival Video Title"
    fake.search_results["bug out bag"] = ["R0000000001"]


def _factory(fake):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("x-goog-api-key") != KEY:
            return httpx.Response(400, json={"error": {"message": "API key not valid",
                                                       "errors": [{"reason": "keyInvalid"}]}})
        return fake.handler(request)

    def make(key):
        return YouTubeClient(key, QuotaTracker(9000, 100, 1), http=httpx.Client(transport=httpx.MockTransport(handler)),
                             backoff_seconds=0)
    return make


def _real_db(tmp_path):
    url = f"sqlite:///{(tmp_path / 'yti.db').as_posix()}"
    upgrade_to_head(url)
    con = sqlite3.connect(tmp_path / "yti.db")
    con.execute("INSERT INTO discovery_queries (query_text, region_code, relevance_language, published_within_days, "
                "max_results, \"order\", schedule, enabled, created_by, created_at) VALUES "
                "('bug out bag', 'US', 'en', 30, 25, 'relevance', 'manual', 1, 'user', '2026-12-01 00:00:00')")
    con.commit()
    con.close()
    return url


def _age_check_db(folder, hours):
    con = sqlite3.connect(folder / "validation.db")
    for table in ("channel_snapshots", "video_snapshots"):
        con.execute(f"UPDATE {table} SET collected_at = datetime(collected_at, '-{hours} hours')")
    con.commit()
    con.close()


def test_two_day_live_check_end_to_end(fake, tmp_path):
    _world(fake)
    real = _real_db(tmp_path)
    folder = tmp_path / "live_check"
    t0 = datetime.now(timezone.utc)
    kw = dict(key=KEY, key_source=".env file", real_db_url=real, folder=folder, client_factory=_factory(fake),
              repo=tmp_path)

    d1 = lc.run_live_check(now=t0, **kw)
    text = "\n".join(d1.lines)
    assert d1.day == 1 and d1.exit_code == lc.EXIT_PASS, text
    assert "[PASS] resolve channel survivalpulsezone: added, channel ID " + SPZ in text
    assert "[PASS] resolve channel futurestech: added, channel ID " + FUT in text
    assert "confirm this ID is the channel you meant" not in text  # every channel now has an expected ID
    assert f"[PASS] uploads stored {SPZ}: 60 stored of 60 requested" in text and "second playlist page" in text
    assert "your saved query #1 (text not shown here)" in text
    assert "[PASS] no derived figures in the output" in text
    assert "[PASS] invalid key is rejected cleanly: HTTP 400 keyInvalid" in text
    assert "[PASS] key absent from check database" in text
    # paste-safe: no key, no API titles
    summary = d1.summary_path.read_text(encoding="utf-8")
    for secret in (KEY, "Secret Rival Video Title", "Channel RivalSecretTitle", "Video S0000000001"):
        assert secret not in summary
    assert KEY not in d1.report_path.read_text(encoding="utf-8")
    # after a passing Day 1 the owner's own database got the channels (fill-empty only)
    assert "survivalpulsezone: added, channel ID " + SPZ in summary
    con = sqlite3.connect(tmp_path / "yti.db")
    assert con.execute("SELECT COUNT(*) FROM channel_profiles").fetchone()[0] == 3
    con.close()

    early = lc.run_live_check(now=t0 + timedelta(hours=5), **kw)
    assert early.exit_code == lc.EXIT_WAIT and "Day 2 can run from" in "\n".join(early.lines)

    from backend.app.config import get_settings
    t2 = lc.day2_ready(t0, get_settings().local_utc_offset_hours) + timedelta(minutes=1)
    _age_check_db(folder, int((t2 - t0).total_seconds() // 3600) + 1)
    d2 = lc.run_live_check(now=t2, **kw)
    text2 = "\n".join(d2.lines)
    assert d2.day == 2 and d2.exit_code == lc.EXIT_PASS, text2
    assert f"[PASS] second channel snapshot {SPZ}: 2 raw snapshots stored" in text2
    assert f"[PASS] second video snapshots {SPZ}: 60 of 60 videos" in text2
    assert "[PASS] query #1 ran again on Day 2: results recorded from 2 separate runs" in text2
    assert "[PASS] daily report says what changed since the previous one" in text2
    assert "[PASS] discovered channels shown as raw observations, not growth" in text2
    assert "Secret Rival Video Title" not in d2.summary_path.read_text(encoding="utf-8")

    done = lc.run_live_check(now=t2 + timedelta(hours=9), **kw)
    assert done.exit_code == lc.EXIT_WAIT and "both passed" in done.lines[0]
    again = lc.run_live_check(now=t2 + timedelta(hours=9), restart=True, **kw)
    assert again.day == 1 and again.exit_code == lc.EXIT_PASS


def test_day2_waits_for_a_later_local_day_and_a_retry_still_passes(fake, tmp_path, monkeypatch):
    """Found on the owner's PC (16 Dec): Day 1 ran just after local midnight, so a Day 2 20+ hours
    later fell on the same local date. The daily job then (rightly) didn't build a second daily report
    that day, and a Day 2 retry found the query already run by the earlier Day 2 try. Both checks
    failed though nothing was wrong with the data. Day 2 now waits for a later local day, and both
    checks are judged against Day 1, not against the current try."""
    from backend.app.config import get_settings
    t0 = datetime.now(timezone.utc)
    hour = t0.hour + t0.minute / 60
    offset = round(((0.5 - hour + 12) % 24) - 12, 4)  # Day 1 at 00:30 local time
    if offset > 14:
        offset -= 24
    monkeypatch.setenv("YTI_LOCAL_UTC_OFFSET_HOURS", str(offset))
    get_settings.cache_clear()
    try:
        _world(fake)
        real = _real_db(tmp_path)
        folder = tmp_path / "live_check"
        kw = dict(key=KEY, key_source=".env file", real_db_url=real, folder=folder,
                  client_factory=_factory(fake), repo=tmp_path)
        d1 = lc.run_live_check(now=t0, **kw)
        assert d1.exit_code == lc.EXIT_PASS, "\n".join(d1.lines)

        same_day = lc.run_live_check(now=t0 + timedelta(hours=21), **kw)  # 21:30 local, same date
        text = "\n".join(same_day.lines)
        assert same_day.exit_code == lc.EXIT_WAIT and "later local day" in text, text
        ready = lc.day2_ready(t0, offset)
        assert timedelta(hours=23, minutes=29) <= ready - t0 <= timedelta(hours=23, minutes=31)

        t2 = ready + timedelta(minutes=5)
        _age_check_db(folder, 24)
        d2 = lc.run_live_check(now=t2, **kw)
        text2 = "\n".join(d2.lines)
        assert d2.exit_code == lc.EXIT_PASS, text2
        assert "(in this run)" in text2

        # A Day 2 try that failed on something else leaves the query run and today's report built.
        state_path = folder / "state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state.pop("day2_passed")
        state_path.write_text(json.dumps(state), encoding="utf-8")
        retry = lc.run_live_check(now=t2 + timedelta(hours=1), **kw)
        text3 = "\n".join(retry.lines)
        assert retry.exit_code == lc.EXIT_PASS, text3
        assert "no scheduled queries due" in text3
        assert "[PASS] query #1 ran again on Day 2: results recorded from 2 separate runs" in text3
        assert "(in an earlier Day 2 try)" in text3
        assert "[PASS] daily report says what changed since the previous one" in text3
    finally:
        get_settings.cache_clear()


def test_day2_check_fails_when_nothing_ran_after_day1(fake, tmp_path):
    """The checks still fail when Day 2 truly didn't search again or build a new report."""
    _world(fake)
    real = _real_db(tmp_path)
    folder = tmp_path / "live_check"
    t0 = datetime.now(timezone.utc)
    kw = dict(key=KEY, key_source=".env file", real_db_url=real, folder=folder, client_factory=_factory(fake),
              repo=tmp_path)
    assert lc.run_live_check(now=t0, **kw).exit_code == lc.EXIT_PASS
    con = sqlite3.connect(folder / "validation.db")
    con.execute("UPDATE discovery_queries SET enabled = 0")  # the search is not run on Day 2
    con.commit()
    con.close()
    from backend.app.config import get_settings
    t2 = lc.day2_ready(t0, get_settings().local_utc_offset_hours) + timedelta(minutes=1)
    _age_check_db(folder, int((t2 - t0).total_seconds() // 3600) + 1)
    d2 = lc.run_live_check(now=t2, **kw)
    text = "\n".join(d2.lines)
    assert d2.exit_code == lc.EXIT_FAIL
    assert "[FAIL] query #1 ran again on Day 2: results recorded from 1 separate runs" in text
    assert "Day 2 needs a run at least 20 hours after Day 1" in text


def test_failed_day1_is_reported_and_retried(fake, tmp_path):
    _world(fake)
    fake.channels.pop(TSL)  # one owned channel can't be resolved
    fake.handles.pop("thesurvivallegacy")
    real = _real_db(tmp_path)
    folder = tmp_path / "live_check"
    kw = dict(key=KEY, key_source="environment variable", real_db_url=real, folder=folder,
              client_factory=_factory(fake), repo=tmp_path)
    d1 = lc.run_live_check(**kw)
    assert d1.exit_code == lc.EXIT_FAIL
    assert "[FAIL] resolve channel thesurvivallegacy: not_found" in "\n".join(d1.lines)
    assert "paste this summary back" in d1.lines[-1]
    con = sqlite3.connect(tmp_path / "yti.db")  # a failing Day 1 doesn't touch the owner's database
    assert con.execute("SELECT COUNT(*) FROM channels").fetchone()[0] == 0
    con.close()
    assert json.loads((folder / "state.json").read_text())["day1_passed"] is False
    again = lc.run_live_check(**kw)  # runs Day 1 again rather than waiting for Day 2
    assert again.day == 1


def test_no_key_and_no_query(fake, tmp_path):
    out = lc.run_live_check(key="", key_source="built-in default", real_db_url="sqlite:///:memory:",
                            folder=tmp_path / "lc")
    assert out.exit_code == lc.EXIT_FATAL and "Never paste the key into a chat" in "\n".join(out.lines)
    _world(fake)
    out = lc.run_live_check(key=KEY, key_source=".env file", real_db_url="sqlite:///:memory:",
                            folder=tmp_path / "lc2", client_factory=_factory(fake), repo=tmp_path)
    assert "[SKIP] discovery query" in "\n".join(out.lines)
    assert out.exit_code == lc.EXIT_PASS


def test_purge_old_files(tmp_path):
    folder = tmp_path / "lc"
    folder.mkdir()
    old = datetime.now(timezone.utc) - timedelta(days=31)
    (folder / "state.json").write_text(json.dumps({"day1_at": old.isoformat(), "day1_passed": True}))
    (folder / "validation.db").write_text("x")
    (folder / "day1_report_old.json").write_text("{}")
    os.utime(folder / "day1_report_old.json", (old.timestamp(), old.timestamp()))
    (folder / "day1_summary.txt").write_text("fresh")
    assert lc.purge_old_files(folder) == 3
    assert [p.name for p in folder.iterdir()] == ["day1_summary.txt"]


def _track_engines(monkeypatch):
    """Record every engine the live check opens and whether it was disposed. On Windows an engine
    that is never disposed keeps validation.db (or the owner's yti.db) open, so a later delete fails
    with WinError 32. Linux lets you delete an open file, so the test checks dispose() directly."""
    from backend.app import db

    made: list[dict] = []
    real_make = db.make_engine

    def make(url):
        engine = real_make(url)
        entry = {"url": str(url), "disposed": False}
        original = engine.dispose

        def dispose(*a, **k):
            entry["disposed"] = True
            return original(*a, **k)

        engine.dispose = dispose
        made.append(entry)
        return engine

    monkeypatch.setattr(db, "make_engine", make)
    return made


def _assert_all_released(made):
    assert made, "the live check opened no engine through make_engine"
    open_ones = [m["url"] for m in made if not m["disposed"]]
    assert not open_ones, f"engines left open (file stays locked on Windows): {open_ones}"


def test_live_check_releases_every_database_handle(fake, tmp_path, monkeypatch):
    from backend.app import db

    made = _track_engines(monkeypatch)
    _world(fake)
    real = _real_db(tmp_path)
    folder = tmp_path / "live_check"
    before = db.get_engine()
    t0 = datetime.now(timezone.utc)
    kw = dict(key=KEY, key_source=".env file", real_db_url=real, folder=folder, client_factory=_factory(fake),
              repo=tmp_path)

    d1 = lc.run_live_check(now=t0, **kw)
    assert d1.exit_code == lc.EXIT_PASS
    _assert_all_released(made)
    assert any("yti.db" in m["url"] for m in made)  # the seed into the owner's database was released too
    assert db.get_engine() is before
    # the file can be renamed and put back straight away (this is what failed on Windows)
    (folder / "validation.db").rename(folder / "moved.db")
    (folder / "moved.db").rename(folder / "validation.db")

    made.clear()
    again = lc.run_live_check(now=t0 + timedelta(hours=30), restart=True, **kw)
    assert again.day == 1 and again.exit_code == lc.EXIT_PASS
    _assert_all_released(made)


def test_failed_day1_retry_releases_handles(fake, tmp_path, monkeypatch):
    made = _track_engines(monkeypatch)
    _world(fake)
    fake.channels.pop(TSL)
    fake.handles.pop("thesurvivallegacy")
    real = _real_db(tmp_path)
    kw = dict(key=KEY, key_source="environment variable", real_db_url=real, folder=tmp_path / "live_check",
              client_factory=_factory(fake), repo=tmp_path)
    assert lc.run_live_check(**kw).exit_code == lc.EXIT_FAIL
    _assert_all_released(made)
    assert lc.run_live_check(**kw).day == 1
    _assert_all_released(made)


def test_remove_db_files_retries_a_briefly_locked_file(tmp_path, monkeypatch):
    from pathlib import Path

    (tmp_path / "validation.db").write_bytes(b"x")
    (tmp_path / "validation.db-wal").write_bytes(b"x")
    calls = {"n": 0}
    real_unlink = Path.unlink

    def flaky(self, missing_ok=False):
        calls["n"] += 1
        if calls["n"] <= 2:  # Windows: antivirus or the indexer still holds the file for a moment
            raise PermissionError(32, "The process cannot access the file")
        return real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", flaky)
    monkeypatch.setattr(lc.time, "sleep", lambda s: None)
    lc._remove_db_files(tmp_path)
    assert not list(tmp_path.glob("validation.db*"))


def test_remove_db_files_gives_up_on_a_file_that_stays_locked(tmp_path, monkeypatch):
    import pytest
    from pathlib import Path

    (tmp_path / "validation.db").write_bytes(b"x")

    def locked(self, missing_ok=False):
        raise PermissionError(32, "The process cannot access the file")

    monkeypatch.setattr(Path, "unlink", locked)
    monkeypatch.setattr(lc.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError):
        lc._remove_db_files(tmp_path)
