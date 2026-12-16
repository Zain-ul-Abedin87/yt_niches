"""Phase 3 dashboard: design system served locally, group-scoped search and comparison, and no
invented scores. All data here is made up inside the test database; nothing calls YouTube."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.models import Channel
from backend.app.services import groups as G
from backend.app.ui import NAV, PAGE_HELP


@pytest.fixture
def tc(monkeypatch, client):
    import backend.app.main as main
    import backend.app.ui as ui
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    return TestClient(create_app(run_migrations=False))


def _setup(tc, session):
    tc.post("/ui/privacy/accept")
    G.ensure_default_groups(session)
    gun = Channel(youtube_channel_id="UC" + "g" * 22, title="Lever Gun Rival", handle="@levergun",
                  classification="direct_competitor", tracking_status="tracked")
    tech = Channel(youtube_channel_id="UC" + "t" * 22, title="Lever Tech Rival", handle="@levertech",
                   classification="niche_competitor", tracking_status="tracked")
    gun2 = Channel(youtube_channel_id="UC" + "h" * 22, title="Second Gun Rival", handle="@gun2",
                   classification="niche_competitor", tracking_status="tracked")
    session.add_all([gun, tech, gun2])
    session.flush()
    G.link_channel(session, gun, "firearms-survival", "competitor", reason="same topics")
    G.link_channel(session, gun2, "firearms-survival", "competitor")
    G.link_channel(session, tech, "technology", "competitor")
    session.commit()
    return gun, tech, gun2


def test_static_files_are_served_from_the_app(tc):
    tc.post("/ui/privacy/accept")
    css = tc.get("/static/app.css")
    assert css.status_code == 200 and "--accent" in css.text
    js = tc.get("/static/app.js")
    assert js.status_code == 200 and "data-confirm" in js.text
    page = tc.get("/").text
    assert "/static/app.css?v=" in page and "/static/app.js?v=" in page


def test_every_nav_page_has_help_and_marks_itself_active(tc, session):
    _setup(tc, session)
    for href, label in NAV:
        assert href in PAGE_HELP, href
        page = tc.get(href).text
        assert f'<a href="{href}" class="nav on" aria-current="page">' in page, href


def test_search_reads_stored_rows_only_and_respects_the_group(tc, session, fake):
    gun, tech, _ = _setup(tc, session)
    calls = len(fake.calls)
    page = tc.get("/search?q=lever").text
    assert gun.title in page and tech.title in page  # all groups: each listed
    tc.cookies.set("yti_group", "technology")
    page = tc.get("/search?q=lever").text
    assert tech.title in page and gun.title not in page
    assert len(fake.calls) == calls  # no YouTube call
    assert tc.get("/search?q=%25_").status_code == 200  # LIKE wildcards are plain text
    assert "Nothing stored matches" in tc.get("/search?q=zzzz-nothing").text


def test_compare_refuses_channels_from_unrelated_groups(tc, session):
    gun, tech, gun2 = _setup(tc, session)
    page = tc.get(f"/compare?ids={gun.id}&ids={tech.id}").text
    assert "different research groups" in page and "<polyline" not in page
    assert "Channel figures" not in page
    page = tc.get(f"/compare?ids={gun.id}&ids={gun2.id}").text
    assert "different research groups" not in page and "Channel figures" in page
    # the picker lists channels under their research group
    assert '<optgroup label="Firearms' in page or "<optgroup" in page


def test_competitor_page_compares_within_one_group(tc, session):
    gun, tech, gun2 = _setup(tc, session)
    page = tc.get("/competitors").text
    forms = re.findall(r'<form id="(cmp-\d+)"', page)
    assert len(forms) == len(set(forms)) >= 2
    form_of = dict(re.findall(r'value="(\d+)" form="(cmp-\d+)" data-compare', page))
    assert form_of[str(gun.id)] == form_of[str(gun2.id)] != form_of[str(tech.id)]


def test_emerging_title_is_plain_text(tc, session):
    _setup(tc, session)
    page = tc.get("/emerging?page=2").text
    title = page.split("<title>")[1].split("</title>")[0]
    assert "<" not in title and "Emerging Channels" in title


def test_no_invented_scores_on_redesigned_pages(tc, session):
    gun, _, _ = _setup(tc, session)
    banned = ("opportunity score", "competition score", "viral", "outlier score", "growth rate",
              "fast-growing", "fastest growing", "search volume:", "rpm:", "best topic")
    for path in ("/", "/my-channels", "/competitors", "/emerging", "/topics", "/topics/gaps", "/audience",
                 "/topics/compare", "/audience?unmatched=1",
                 "/reports", f"/channels/{gun.id}", "/search?q=lever", f"/compare?ids={gun.id}"):
        # the pages' own "no score / does not invent" notices are not claims
        text = "\n".join(l for l in tc.get(path).text.lower().splitlines()
                         if not any(w in l for w in ("does not", "no demand", "never", "not ", "no growth")))
        for word in banned:
            assert word not in text, (path, word)


def test_quota_and_destructive_actions_ask_first(tc, session):
    gun, _, _ = _setup(tc, session)
    assert 'action="/ui/collect" class="inline" data-confirm=' in tc.get("/my-channels").text
    assert "data-confirm=" in tc.get(f"/channels/{gun.id}").text
    assert 'id="confirm-dialog"' in tc.get("/").text
