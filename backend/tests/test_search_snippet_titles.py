"""search.list returns video titles HTML-escaped; stored hit titles must read as plain text.

Found on his PC (18 Dec 2026, Milestone I): the niche page showed "Unboxing &amp; Test". MOCKED DATA and a
temporary DB only."""
from __future__ import annotations


from sqlalchemy import select, text

from backend.app.models import DiscoveryHit, DiscoveryQuery
from backend.app.services.discovery import add_query, run_discovery

CID = "UC" + "q" * 22


def test_new_hits_store_plain_titles(session, client, fake):
    fake.add_channel(CID, "pcpshop")
    fake.add_video(CID, "AMPAMPAMP01", 10, "2026-11-27T00:00:00Z", title="Unboxing & Test of Joe's <PCP>")
    fake.search_results["pcp air rifle review"] = ["AMPAMPAMP01"]
    q, _ = add_query(session, "pcp air rifle review")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    session.commit()
    raw = session.execute(text("SELECT video_title FROM discovery_hits")).scalar_one()
    assert raw == "Unboxing & Test of Joe's <PCP>"
    assert session.scalar(select(DiscoveryHit.video_title)) == "Unboxing & Test of Joe's <PCP>"


def test_rows_saved_before_the_fix_read_plain(session):
    q = DiscoveryQuery(query_text="old search")
    session.add(q)
    session.commit()
    session.execute(text(
        "INSERT INTO discovery_hits (query_id, youtube_video_id, youtube_channel_id, video_title, result_position, "
        "observed_at) VALUES (:q, 'OLDOLDOLD01', :c, 'Unboxing &amp; Test &#39;24', 1, :t)"),
        {"q": q.id, "c": CID, "t": "2026-12-18 02:43:17"})
    session.commit()
    session.expire_all()
    assert session.scalar(select(DiscoveryHit.video_title)) == "Unboxing & Test '24"


def test_niche_page_shows_the_ampersand_once(session, client, fake, monkeypatch):
    """In-process HTTP, not a browser."""
    from backend.app.services import groups as G
    from backend.tests.test_opportunity_evidence import _tc
    G.ensure_default_groups(session)
    fake.add_channel(CID, "pcpshop")
    fake.add_video(CID, "AMPAMPAMP02", 10, "2026-11-27T00:00:00Z", title="Unboxing & Test")
    fake.search_results["pcp air rifle review"] = ["AMPAMPAMP02"]
    q, _ = add_query(session, "pcp air rifle review", niche="Firearms and survival", group="firearms-survival")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    session.commit()
    page = _tc(client, monkeypatch).get("/niches/firearms-and-survival?group=firearms-survival").text
    assert "Unboxing &amp; Test" in page
    assert "&amp;amp;" not in page
