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

    _age_check_db(folder, 21)
    d2 = lc.run_live_check(now=t0 + timedelta(hours=21), **kw)
    text2 = "\n".join(d2.lines)
    assert d2.day == 2 and d2.exit_code == lc.EXIT_PASS, text2
    assert f"[PASS] second channel snapshot {SPZ}: 2 raw snapshots stored" in text2
    assert f"[PASS] second video snapshots {SPZ}: 60 of 60 videos" in text2
    assert "[PASS] query #1 ran again on Day 2: results recorded from 2 separate runs" in text2
    assert "[PASS] daily report says what changed since the previous one" in text2
    assert "[PASS] discovered channels shown as raw observations, not growth" in text2
    assert "Secret Rival Video Title" not in d2.summary_path.read_text(encoding="utf-8")

    done = lc.run_live_check(now=t0 + timedelta(hours=30), **kw)
    assert done.exit_code == lc.EXIT_WAIT and "both passed" in done.lines[0]
    again = lc.run_live_check(now=t0 + timedelta(hours=30), restart=True, **kw)
    assert again.day == 1 and again.exit_code == lc.EXIT_PASS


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
