"""Master execution prompt, milestone 2 (16 Dec 2026): provider status columns, emerging-channel categories with
owner-chosen windows, the daily run report and skipped runs, and your own tags on research channels.
MOCKED: fake YouTube client, in-memory DB. These prove the rules (no thresholds of our own, "not set" is never
"no", nothing is called growing, groups kept apart, owned channels never tagged), not research quality."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from backend.app.models import ChannelReviewEvent, ChannelTag, ResearchJob
from backend.app.services import groups as G
from backend.app.services import intelligence as I
from backend.app.services.discovery import CategoryWindows, emerging_categories, list_emerging
from backend.app.services.user_data import export_user_data, import_user_data
from backend.tests.test_groups_phase2 import GUN, NEWB, SPZ, TECH, _world
from backend.tests.test_research_workflow import _call, _payload
from backend.tests.test_user_data_v2 import _fresh


def _cats(view, **kw):
    return {c["key"]: c for c in emerging_categories(view, CategoryWindows(**kw))}


# ---- provider status --------------------------------------------------------------------------------
def test_provider_status_columns_kind_and_last_verified_call(session):
    from backend.app.config import get_settings
    from backend.app.services.providers import DATA_KINDS, providers_status
    st = providers_status(get_settings(), session)
    items = {p["key"]: p for p in st["providers"]} if "providers" in st else {p["key"]: p for p in st["items"]}
    for p in items.values():
        for k in ("configuration_status", "authorization_status", "connection_status", "last_verified_successful_call",
                  "data_kind", "data_source", "markets", "limitations"):
            assert k in p, (p["key"], k)
        assert p["data_kind"] in DATA_KINDS
    assert items["youtube_data_api"]["data_kind"] == "observed"
    assert items["google_trends_website"]["data_kind"] == "relative"
    assert items["vidiq"]["data_kind"] == "estimated"
    assert items["google_ads_keyword_planner"]["data_kind"] == "unavailable"
    # no call on record: never "verified", whatever is configured
    for p in items.values():
        if p["last_verified_successful_call"] is None:
            assert not p["connection_status"].startswith("verified"), p
    # owner-recorded readings are shown as yours, not as a connection
    I.record_keyword_evidence(session, "lever action scope", source_type="google_trends_relative",
                              observation="Interest rose in November (relative scale)", group="firearms-survival",
                              region_code="US", source_url="https://trends.google.com/", observed_on=date(2026, 12, 10))
    session.commit()
    items = {p["key"]: p for p in (providers_status(get_settings(), session).get("providers")
                                   or providers_status(get_settings(), session)["items"])}
    tw = items["google_trends_website"]
    assert tw["recorded_by_you"]["rows"] == 1 and tw["recorded_by_you"]["latest_reading"] == "2026-12-10"
    assert not tw["connection_status"].startswith("verified")


# ---- emerging categories ----------------------------------------------------------------------------
def test_emerging_categories_not_set_windows_small_and_never_growing(session, client, fake):
    _world(session, client, fake)
    views = {v.channel.youtube_channel_id: v for v in list_emerging(session)}
    v = views[NEWB]
    unset = _cats(v)
    for k in ("newly_discovered", "recently_created", "small", "recently_active"):
        assert unset[k]["applies"] is None and unset[k]["rule"].startswith("not set")
    assert unset["verified_growing"]["applies"] is None
    assert unset["insufficient_growth_evidence"]["applies"] is True
    cats = _cats(v, discovered_within_days=7, active_within_days=7, small_max_subscribers=10 ** 9)
    assert cats["newly_discovered"]["applies"] is True and "7 days" in cats["newly_discovered"]["rule"]
    assert cats["recently_active"]["applies"] is True  # its video was published 2 days ago
    assert cats["verified_growing"]["applies"] is None  # derived metrics off: never a yes
    # a hidden or missing subscriber count never counts as small
    if v.latest is not None:
        v.latest.subscriber_count_hidden = True
    assert _cats(v, small_max_subscribers=10 ** 9)["small"]["applies"] is None
    # a window in the future-proof sense: found "now" but window 0 days back is still checked, not guessed
    later = emerging_categories(v, CategoryWindows(discovered_within_days=1),
                                now=datetime.now(timezone.utc) + timedelta(days=30))
    assert {c["key"]: c for c in later}["newly_discovered"]["applies"] is False
    # derived approval recorded still builds no growth number
    g = {c["key"]: c for c in emerging_categories(v, CategoryWindows(), derived_metrics_approved=True)}
    assert g["verified_growing"]["applies"] is None and "no growth calculation" in g["verified_growing"]["rule"]


def test_mcp_emerging_categories_and_bad_windows(session, client, fake):
    _world(session, client, fake)
    session.commit()
    items = _payload(_call("list_emerging_channels", {"discovered_within_days": 7}))["items"]
    assert items and all("categories" in i for i in items)
    keys = [c["key"] for c in items[0]["categories"]]
    assert keys[:4] == ["newly_discovered", "recently_created", "small", "recently_active"]
    res = _call("list_emerging_channels", {"small_max_subscribers": -1})
    assert res.is_error and "can't be below 0" in res.content[0].text


def test_emerging_page_shows_windows_and_rejects_bad_numbers(session, client, fake, monkeypatch):
    from fastapi.testclient import TestClient

    import backend.app.main as main
    import backend.app.ui as ui
    from backend.app.main import create_app
    _world(session, client, fake)
    session.commit()
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    tc = TestClient(create_app(run_migrations=False))
    tc.post("/ui/privacy/accept")
    page = tc.get("/emerging").text
    assert "How the categories were decided" in page and "not set" in page
    page = tc.get("/emerging", params={"cat_found": "7"}).text
    assert "within the last 7 days" in page
    bad = tc.get("/emerging", params={"cat_small": "lots"})
    assert bad.status_code == 200 and "must be a whole number" in bad.text


# ---- daily run report and skipped runs ------------------------------------------------------------
def test_daily_run_report_has_all_sections_and_no_made_up_advice(session, client, fake):
    from backend.app.config import get_settings
    from backend.app.models import Report
    from backend.app.services.automation import run_daily
    from backend.app.services.reports import DAILY_RUN_SECTIONS
    out = run_daily(session, client, get_settings())
    assert out["status"] in ("succeeded", "partial"), json.dumps(out, default=str)
    rep = session.get(Report, out["daily_report_id"])
    assert rep.report_type == "daily_run"
    for sec in DAILY_RUN_SECTIONS:
        assert f"## {sec}" in rep.body_markdown, sec
    # no queries, no evidence: next actions say so instead of inventing content ideas
    nxt = rep.body_markdown.split("## Recommended next actions", 1)[1]
    assert "video idea" not in nxt.lower() and "viral" not in nxt.lower()
    assert set(out["step_counts"]) == {"succeeded", "partial", "failed", "skipped"}
    assert sum(out["step_counts"].values()) >= 1
    assert "daily_run" not in {r["type"] for r in out["reports"]}


def test_skipped_runs_are_recorded_and_ignored_by_daily_status(session):
    from backend.app.config import get_settings
    from backend.app.services.automation import daily_status, record_skipped_run
    for _ in range(5):
        record_skipped_run(session, "today's run already succeeded")
    session.commit()
    jobs = list(session.scalars(select(ResearchJob).where(ResearchJob.status == "skipped")))
    assert len(jobs) == 5 and all(j.error_summary.startswith("skipped") for j in jobs)
    needed, why = daily_status(session, get_settings())
    assert needed is True and why == "no run yet today"  # skips never count toward the 3-a-day limit


def test_cli_daily_if_needed_records_a_skip(session, client, fake, monkeypatch, capsys):
    from backend.app import cli
    from backend.app.services import automation as A
    monkeypatch.setattr(A, "daily_status", lambda *a, **k: (False, "today's run #1 succeeded"))
    monkeypatch.setattr(cli, "daily_status", lambda *a, **k: (False, "today's run #1 succeeded"), raising=False)
    cli.main(["daily", "--if-needed"])
    capsys.readouterr()
    skipped = list(session.scalars(select(ResearchJob).where(ResearchJob.status == "skipped")))
    assert skipped and "succeeded" in skipped[-1].error_summary


# ---- tags ---------------------------------------------------------------------------------------------
def test_tags_per_group_owned_refused_history_and_export(session, client, fake):
    w = _world(session, client, fake)
    fs, tech = G.get_group(session, "firearms-survival"), G.get_group(session, "technology")
    assert G.add_tag(session, w["gun"], "  Lever   GUNS ", group=fs) is True
    assert G.add_tag(session, w["gun"], "lever guns", group=fs) is False  # same tag, deduped
    G.add_tag(session, w["tech"], "drones", group=tech)
    with pytest.raises(G.GroupError, match="own channels"):
        G.add_tag(session, w["spz"], "mine", group=fs)
    with pytest.raises(G.GroupError):
        G.add_tag(session, w["gun"], "x" * 49, group=fs)
    session.commit()
    assert G.tags_of(session, [w["gun"].id, w["tech"].id], fs) == {w["gun"].id: ["lever guns"]}
    assert G.group_tags(session, tech) == ["drones"] and G.group_tags(session, fs) == ["lever guns"]
    ev = [e for e in session.scalars(select(ChannelReviewEvent)) if e.field == "tag"]
    assert {(e.channel_id, e.new_value) for e in ev} == {(w["gun"].id, "lever guns"), (w["tech"].id, "drones")}
    assert G.remove_tag(session, w["gun"], "LEVER guns", group=fs) is True
    assert G.tags_of(session, [w["gun"].id], fs) == {}
    G.add_tag(session, w["gun"], "lever guns", group=fs)
    session.commit()

    doc = export_user_data(session)
    tags = doc["data"]["channel_tags"]
    assert {(t["youtube_channel_id"], t["group"], t["tag"]) for t in tags} == \
        {(GUN, "firearms-survival", "lever guns"), (TECH, "technology", "drones")}
    eng, s2 = _fresh()
    G.ensure_default_groups(s2)
    s2.commit()
    import_user_data(s2, json.loads(json.dumps(doc)), dry_run=False)
    s2.commit()
    assert len(list(s2.scalars(select(ChannelTag)))) == 2
    res = import_user_data(s2, json.loads(json.dumps(doc)), dry_run=False)  # again: nothing new
    s2.commit()
    assert len(list(s2.scalars(select(ChannelTag)))) == 2 and res
    # a tag on an owned channel in a hand-edited file is skipped with a warning, not imported
    bad = json.loads(json.dumps(doc))
    bad["data"]["channel_tags"].append({"youtube_channel_id": SPZ, "group": "firearms-survival", "tag": "mine"})
    bad["data"]["channels"].append({"youtube_channel_id": SPZ, "title": "Survival Pulse Zone"})
    r3 = import_user_data(s2, bad, dry_run=False)
    assert any("own channels" in w_ or "not found" in w_ for w_ in r3.warnings)
    assert all(t.tag != "mine" for t in s2.scalars(select(ChannelTag)))


def test_tag_page_route_filter_and_group_isolation(session, client, fake, monkeypatch):
    from fastapi.testclient import TestClient

    import backend.app.main as main
    import backend.app.ui as ui
    from backend.app.main import create_app
    w = _world(session, client, fake)
    session.commit()
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    tc = TestClient(create_app(run_migrations=False))
    tc.post("/ui/privacy/accept")
    r = tc.post(f"/ui/channels/{w['gun'].id}/tags",
                data={"tag": "budget picks", "group": "firearms-survival", "action": "add", "back": "/competitors"},
                follow_redirects=False)
    assert r.status_code in (302, 303)
    session.expire_all()
    assert [t.tag for t in session.scalars(select(ChannelTag))] == ["budget picks"]
    page = tc.get("/competitors").text
    assert "budget picks" in page
    only = tc.get("/competitors", params={"tag": "budget picks"}).text
    assert "gunrival" in only and "techrival" not in only
    # the owned channel can't be tagged through the page either
    tc.post(f"/ui/channels/{w['spz'].id}/tags",
            data={"tag": "x", "group": "firearms-survival", "action": "add", "back": "/competitors"})
    session.expire_all()
    assert [t.tag for t in session.scalars(select(ChannelTag))] == ["budget picks"]
    # an outside redirect target is not followed
    r = tc.post(f"/ui/channels/{w['gun'].id}/tags",
                data={"tag": "budget picks", "group": "firearms-survival", "action": "remove",
                      "back": "https://evil.example/"}, follow_redirects=False)
    assert "evil.example" not in r.headers.get("location", "")


def test_migration_f1b3_channel_tags_up_and_down(tmp_path):
    from alembic import command
    from sqlalchemy import create_engine, inspect

    from backend.app.migrate import _config, upgrade_to_head
    url = f"sqlite:///{tmp_path / 'm.db'}"
    upgrade_to_head(url)
    assert "channel_tags" in inspect(create_engine(url)).get_table_names()
    cfg = _config(url)
    command.downgrade(cfg, "e7a9c1d3f5b7")
    assert "channel_tags" not in inspect(create_engine(url)).get_table_names()
    command.upgrade(cfg, "head")
    assert "channel_tags" in inspect(create_engine(url)).get_table_names()


# ---- acceptance scenarios A-H ---------------------------------------------------------------------------
def _acc():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "scripts" / "acceptance.py"
    spec = importlib.util.spec_from_file_location("acceptance_m2", path)
    acc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(acc)
    return acc


def test_acceptance_scenarios_a_to_h_say_what_they_prove(session, client, fake):
    from backend.app.config import get_settings
    from backend.tests.test_research_workflow import _fp, _setup, _titles
    from backend.app.services import research_workflow as W
    acc = _acc()
    w, t = _setup(session, client, fake)
    sc = {r[0]: r for r in acc.scenarios(session, get_settings())}
    assert list(sc) == list("ABCDEFGH")
    assert sc["A"][2] == "NOT YET" and sc["D"][2] == "NOT YET" and sc["E"][2] == "NOT YET"
    assert sc["F"][2] == sc["H"][2] == "NOT CHECKED HERE"  # never a pass from this script
    assert sc["G"][2] == "PASS" and "not here" in sc["G"][4]
    assert sc["B"][2] == "NOT YET" and "stages pass" in sc["B"][4]
    W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                 report_markdown="See V1.", titles=_titles(["V1"]))
    session.commit()
    assert {r[0]: r for r in acc.scenarios(session, get_settings())}["A"][2] == "PASS"
    # a tag forced onto an owned channel (bypassing the service) is a policy FAIL
    fs = G.get_group(session, "firearms-survival")
    session.add(ChannelTag(channel_id=w["spz"].id, group_id=fs.id, tag="mine"))
    session.commit()
    g = {r[0]: r for r in acc.scenarios(session, get_settings())}["G"]
    assert g[2] == "FAIL" and "your channels" in g[4]


def test_scheduled_check_records_skip_only_when_asked(session, monkeypatch, capsys):
    from pathlib import Path

    from backend.app import cli
    from backend.app.services import automation as A
    monkeypatch.setattr(A, "daily_status", lambda *a, **k: (False, "today's run #1 succeeded"))
    assert cli.main(["daily", "--check"]) == 3
    assert not list(session.scalars(select(ResearchJob)))  # plain --check stays read-only
    assert cli.main(["daily", "--check", "--record-skip"]) == 3
    capsys.readouterr()
    jobs = list(session.scalars(select(ResearchJob)))
    assert [j.status for j in jobs] == ["skipped"] and "succeeded" in jobs[0].error_summary
    ps1 = (Path(__file__).resolve().parents[2] / "scripts" / "run_daily.ps1").read_text(encoding="utf-8")
    assert "daily --check --record-skip" in ps1


def test_doctor_and_start_page_ignore_skipped_tries(tmp_path, session):
    import sqlite3

    from backend.app.config import REPO_ROOT, Settings, get_settings
    from backend.app.migrate import upgrade_to_head
    from backend.app.services.automation import record_skipped_run
    from backend.app.services.doctor import check_database
    from backend.app.services.setup_status import setup_steps
    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    db = tmp_path / "d.db"
    url = f"sqlite:///{db}"
    upgrade_to_head(url)
    con = sqlite3.connect(db)
    con.execute("INSERT INTO research_jobs (job_type, status, started_at, quota_units_used, items_processed) "
                "VALUES ('daily', 'succeeded', ?, 0, 0)", ((now - timedelta(hours=3)).isoformat(),))
    con.execute("INSERT INTO research_jobs (job_type, status, started_at, quota_units_used, items_processed) "
                "VALUES ('daily', 'skipped', ?, 0, 0)", ((now - timedelta(hours=1)).isoformat(),))
    con.commit()
    con.close()
    st = Settings(_env_file=None, youtube_api_key="AIza" + "x" * 35, local_utc_offset_hours=5, database_url=url)
    c = {x.name: x for x in check_database(st, REPO_ROOT, now)}
    assert c["Last daily run"].status == "PASS" and c["Last daily run"].detail.startswith("succeeded")
    # the Start page's "daily run" step reads the last real run too, not a skip
    from backend.app.models import ResearchJob as RJ
    session.add(RJ(job_type="daily", status="succeeded", started_at=datetime.now(timezone.utc)))
    session.commit()
    record_skipped_run(session, "today's run already succeeded")
    session.commit()
    daily = [s_ for s_ in setup_steps(session, get_settings()) if "daily" in s_.title.lower()]
    assert daily and all("skipped" not in s_.detail for s_ in daily)
