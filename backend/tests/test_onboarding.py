"""Start here checklist, page help lines and the one-click suggestions list."""
import json
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.models import Channel, DiscoveryQuery
from backend.app.services import suggestions as sug
from backend.app.services.doctor import Check
from backend.app.services.setup_status import next_step, setup_steps
from backend.app.ui import NAV, PAGE_HELP

R1 = "UC" + "r" * 22


@pytest.fixture
def tc(monkeypatch, client):
    import backend.app.main as main
    import backend.app.ui as ui
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    return TestClient(create_app(run_migrations=False))


@pytest.fixture
def mini(tmp_path, monkeypatch):
    data = {"name": "Test set", "researched": "2026-12-15", "how": "by hand",
            "channels": [{"id": "ch:rival", "handle": "@Rival", "name": "Rival", "group": "airguns", "for": "both",
                          "classification": "direct_competitor", "why": "same topics"},
                         {"id": "ch:ghost", "handle": "@Ghost", "name": "Ghost", "group": "airguns", "for": "pulse",
                          "classification": "niche_competitor", "why": "x"}],
            "searches": [{"id": "q:best pcp", "query": "best pcp", "group": "airguns", "for": "legacy"}]}
    (tmp_path / "suggestions_test.json").write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(sug, "DATA_DIR", tmp_path)
    return tmp_path


def test_shipped_suggestion_file_is_clean():
    sets = sug.load_sets()
    assert sets, "the survival suggestions file must ship with the app"
    ids, handles = set(), set()
    for s in sets:
        for c in s["channels"]:
            assert c["handle"].startswith("@") and " " not in c["handle"]
            assert c["group"] in sug.GROUP_LABELS and c["for"] in sug.FOR_LABELS
            assert c["classification"] in ("direct_competitor", "niche_competitor", "emerging_competitor",
                                           "creative_reference", "thumbnail_reference", "inspiration")
            assert c["handle"].lower() not in handles
            handles.add(c["handle"].lower())
            ids.add(c["id"])
        for q in s["searches"]:
            assert q["group"] in sug.GROUP_LABELS and q["query"].strip() == q["query"]
            ids.add(q["id"])
    assert len(ids) == sum(len(s["channels"]) + len(s["searches"]) for s in sets)
    # His own channels are never suggested as competitors.
    assert not handles & {"@thesurvivallegacy", "@survivalpulsezone", "@futurestech"}


def test_setup_steps_empty_database(session):
    s = Settings(_env_file=None, youtube_api_key="", local_utc_offset_hours=0)
    steps = setup_steps(session, s, platform="linux")
    assert [x.done for x in steps][:7] == [False] * 7
    assert steps[-1].done is None  # scheduled task: only checked on Windows
    assert next_step(steps).title == "Add your YouTube API key"


def test_setup_steps_windows_task_check(session):
    s = Settings(_env_file=None, youtube_api_key="k" * 39, local_utc_offset_hours=5)
    missing = lambda: [Check("Scheduled task", "FAIL", "'YouTubeIntelligence-Daily' is not registered",
                             'In PowerShell in the repo folder: .\\scripts\\register_task.ps1 -Time "09:15"')]
    steps = setup_steps(session, s, platform="win32", task_check=missing)
    task = steps[-1]
    assert task.done is False and task.command.startswith(".\\scripts\\register_task.ps1")
    assert steps[0].done and steps[1].done
    assert next_step(steps).title == "Add your own channels"
    ok = lambda: [Check("Scheduled task", "PASS", "runs at 09:15, 13:30")]
    assert setup_steps(session, s, platform="win32", task_check=ok)[-1].done is True


def test_start_page_and_help_lines(tc):
    page = tc.get("/start").text
    assert "Setup checklist" in page and "Next step:" in page and "What each page is for" in page
    for href, _ in NAV:
        r = tc.get(href)
        assert r.status_code == 200, href
        assert PAGE_HELP[href].split(".")[0].replace("'", "&#39;") in r.text, href
    assert "Start here" in tc.get("/").text


def test_suggestions_add_one_hide_and_add_all(tc, fake, session, mini):
    fake.add_channel(R1, "Rival")
    page = tc.get("/suggestions").text
    assert "Rival" in page and "best pcp" in page and "3 waiting" in page

    r = tc.post("/ui/suggestions/add", data={"ids": ["ch:rival"]}, follow_redirects=False)
    assert r.status_code == 303 and "Added%201" in r.headers["location"]
    session.expire_all()
    ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == R1))
    assert ch.classification == "direct_competitor" and ch.tracking_status == "tracked"
    assert ch.niche_label == "Air rifles and air pistols"

    tc.post("/ui/suggestions/hide", data={"ids": ["ch:ghost"]})
    page = tc.get("/suggestions").text
    tiles = re.findall(r'<div class="k">(\w+)</div><div class="v">(\d+)</div>', page)
    assert tiles == [("Waiting", "1"), ("Added", "1"), ("Hidden", "1")] and "Ghost" not in page
    assert "Ghost" in tc.get("/suggestions?show_hidden=1").text
    tc.post("/ui/suggestions/hide", data={"ids": ["ch:ghost"], "undo": "1"})

    # Add all: the search is saved as the user's; the unknown handle fails without stopping the rest.
    r = tc.post("/ui/suggestions/add", data={"ids": ["ch:rival", "ch:ghost", "q:best pcp"]},
                follow_redirects=False)
    loc = r.headers["location"]
    assert "Added%201" in loc and "1%20not%20added" in loc and "Ghost" in loc
    session.expire_all()
    q = session.scalar(select(DiscoveryQuery).where(DiscoveryQuery.query_text == "best pcp"))
    assert (q.created_by, q.schedule, q.region_code, q.relevance_language, q.published_within_days) == \
        ("user", "weekly", "US", "en", 365)
    assert q.last_run_at is None  # saving runs nothing; the daily job or the user runs it
    assert "0 waiting" not in tc.get("/suggestions").text  # Ghost still waits
    # Adding again changes nothing.
    tc.post("/ui/suggestions/add", data={"ids": ["q:best pcp"]})
    session.expire_all()
    assert len(session.scalars(select(DiscoveryQuery)).all()) == 1


def test_nothing_is_added_without_a_click(tc, session, mini):
    tc.get("/suggestions")
    tc.get("/start")
    session.expire_all()
    assert session.scalars(select(Channel)).all() == []
    assert session.scalars(select(DiscoveryQuery)).all() == []


def test_channel_suggestion_needs_key(session, mini):
    added, problems = sug.approve(session, None, ["ch:rival", "q:best pcp"])
    assert added == ["best pcp"] and problems == ["Rival: no API key set"]
    assert session.scalars(select(Channel)).all() == []
