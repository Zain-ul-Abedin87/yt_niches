"""Milestone H: cross-milestone regression for the Stage 2 niche pages (spec §23).

MOCKED DATA only: a fake YouTube client and a temporary DB. In-process HTTP, not a browser.
Walks every niche page (detail, channels, Video Lab, ideas, refresh) for researched, misspelled-seed and
not-researched niches in both research groups, and checks the rules that must hold on all of them:
no page load calls the YouTube API, no server error, owned channels never appear, the other group sees
none of this group's channels, German and Arabic text round-trips, and no invented metric wording.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from backend.app.models import Channel
from backend.app.services import groups as G
from backend.app.services import niche_radar as NR
from backend.app.services.discovery import add_query, run_discovery

DE = "UC" + "d" * 22    # German history channel
AR = "UC" + "r" * 22    # Arabic documentary channel, hidden subscribers
OWN = "UC" + "o" * 22   # one of the owner's channels, also found by a search

PAGES = ("", "/channels", "/videos?window=all", "/ideas", "/refresh")
BANNED = ("viral", "outlier", "search volume", "keyword difficulty", "rpm", "revenue",
          "trending now", "views per day", "growth score", "breakout score")


def _iso(days_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ch(session, ycid):
    return session.scalar(select(Channel).where(Channel.youtube_channel_id == ycid))


@pytest.fixture()
def world(session, client, fake):
    G.ensure_default_groups(session)
    fake.add_channel(DE, "mittelalterdoku", country="DE")
    fake.add_channel(AR, "wathaiqi", hidden=True, country="EG")
    fake.add_channel(OWN, "futurestech")
    fake.add_video(DE, "DEDEDEDEDE1", 900, _iso(4), title="Die Schlacht bei Tannenberg – Dokumentation")
    fake.add_video(AR, "ARARARARAR9", 300, _iso(2), title="وثائقي: معركة حطين")
    fake.add_video(OWN, "OWNOWNOWN01", 50, _iso(1), title="Schlacht Doku (my own upload)")
    fake.search_results["Mittelalter Schlacht Doku"] = ["DEDEDEDEDE1", "OWNOWNOWN01"]
    fake.search_results["documentry battle"] = ["ARARARARAR9"]  # a misspelled seed still stores its hits

    hist = NR.get_category(session, "history")
    doc = NR.get_category(session, "documentary")
    biz = NR.get_category(session, "business")
    assert hist and doc and biz, "default categories History, Documentary and Business must exist"
    q1, _ = add_query(session, "Mittelalter Schlacht Doku", niche=hist.name, group="technology")
    q2, _ = add_query(session, "documentry battle", niche=doc.name, group="technology")
    session.commit()
    run_discovery(session, client, query_ids=[q1.id, q2.id])
    session.commit()
    _ch(session, DE).default_language = "de"
    _ch(session, AR).default_language = "ar"
    _ch(session, OWN).is_owned = True
    session.commit()
    return {"hist": hist, "doc": doc, "biz": biz}


@pytest.fixture()
def tc(client, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    return _tc(client, monkeypatch)


def _get(tc, slug, page, group):
    sep = "&" if "?" in page else "?"
    return tc.get(f"/niches/{slug}{page}{sep}group={group}")


def test_every_niche_page_loads_in_both_groups_without_calling_youtube(world, tc, fake):
    before = len(fake.calls)
    for key in ("hist", "doc", "biz"):
        for group in ("technology", "firearms-survival"):
            for page in PAGES:
                r = _get(tc, world[key].slug, page, group)
                assert r.status_code == 200, (key, group, page, r.status_code)
                assert "Traceback" not in r.text and "Internal Server Error" not in r.text
    assert len(fake.calls) == before, "a page load called the YouTube API"
    r = tc.get("/niches?group=technology")
    assert r.status_code == 200 and len(fake.calls) == before


def test_found_channels_show_in_their_group_only_and_owned_never(world, tc):
    hist = world["hist"].slug
    tech = _get(tc, hist, "/channels", "technology").text
    assert "mittelalterdoku" in tech.lower() or "Tannenberg" in tech
    assert "futurestech" not in tech.lower() and "my own upload" not in tech
    gun = _get(tc, hist, "/channels", "firearms-survival").text
    assert "mittelalterdoku" not in gun.lower() and "Tannenberg" not in gun
    lab = _get(tc, hist, "/videos?window=all", "technology").text
    assert "Die Schlacht bei Tannenberg – Dokumentation" in lab
    assert "my own upload" not in lab


def test_misspelled_seed_keeps_its_hits_and_arabic_text_round_trips(world, tc):
    doc = world["doc"].slug
    lab = _get(tc, doc, "/videos?window=all", "technology").text
    assert "وثائقي: معركة حطين" in lab
    chans = _get(tc, doc, "/channels", "technology").text
    assert "wathaiqi" in chans.lower()
    refresh = _get(tc, doc, "/refresh", "technology").text
    assert "documentry battle" in refresh  # shown as he typed it, never silently corrected


def test_not_researched_niche_says_so_on_every_page(world, tc):
    biz = world["biz"].slug
    assert 'id="ideas-not-researched"' in _get(tc, biz, "/ideas", "technology").text
    assert 'id="refresh-nothing"' in _get(tc, biz, "/refresh", "technology").text
    for page in ("/channels", "/videos?window=all"):
        text = _get(tc, biz, page, "technology").text
        assert "mittelalterdoku" not in text.lower() and "wathaiqi" not in text.lower()


def test_no_invented_metric_wording_on_the_data_parts_of_any_page(world, tc):
    for key in ("hist", "doc", "biz"):
        for page in ("/channels", "/videos?window=all", "/refresh"):
            text = _get(tc, world[key].slug, page, "technology").text
            # explanation paragraphs name these words only to say they are off; everything else must not
            data = re.sub(r'<p class="muted[^"]*">.*?</p>', "", text, flags=re.S).lower()
            for word in BANNED:
                assert word not in data, (key, page, word)
