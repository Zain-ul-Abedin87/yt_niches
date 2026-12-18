"""Linking saved searches to an Explore Niches category after they were saved (found in Milestone I).

His first live run saved six searches with --group but no --niche, so no category counted them: a category
counts a search only by exact seed text or by a niche named like the category. These tests cover the
`link-query` command and its service: it changes only the niche link, runs nothing, keeps research groups
apart, refuses unknown numbers without changing anything, and makes the category show the stored results.
MOCKED DATA only: a fake YouTube client and a temporary database.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from backend.app.models import DiscoveryHit, DiscoveryQuery, Niche
from backend.app.services import groups as G
from backend.app.services import niche_radar as NR
from backend.app.services.discovery import InvalidQuery, add_query, link_queries, run_discovery

TECH = "UC" + "t" * 22


def _iso(days_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _run_unlinked_tech_search(session, client, fake):
    """'best smartwatch 2026' saved with a group but no niche, then run once (like his #4)."""
    G.ensure_default_groups(session)
    fake.add_channel(TECH, "watchreviews")
    fake.add_video(TECH, "WWWWWWWWWW1", 1200, _iso(2), title="Best smartwatch 2026")
    fake.search_results["best smartwatch 2026"] = ["WWWWWWWWWW1"]
    q, _ = add_query(session, "best smartwatch 2026", group="technology")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    session.commit()
    return q


def _tech_card(session, group_slug="technology"):
    cat = NR.get_category(session, NR.slugify("Technology"))
    return NR.build_card(session, cat, G.get_group(session, group_slug))


def test_unlinked_search_is_not_counted_by_any_category(session, client, fake):
    _run_unlinked_tech_search(session, client, fake)
    card = _tech_card(session)
    assert card.status == NR.STATUS_NOT_RESEARCHED
    assert card.n_queries == 0


def test_link_makes_the_category_show_stored_results_without_any_call(session, client, fake):
    q = _run_unlinked_tech_search(session, client, fake)
    session.refresh(q)                                            # compare values as stored, not as set
    before = (q.query_text, q.region_code, q.relevance_language, q.schedule, q.group_id, q.last_run_at)
    hits_before = session.scalars(select(DiscoveryHit).where(DiscoveryHit.query_id == q.id)).all()
    calls_before = len(fake.calls)

    linked = link_queries(session, [q.id], "Technology")
    session.commit()

    assert [x.id for x in linked] == [q.id]
    assert len(fake.calls) == calls_before                      # linking calls nothing
    session.refresh(q)
    assert (q.query_text, q.region_code, q.relevance_language, q.schedule, q.group_id, q.last_run_at) == before
    assert session.scalars(select(DiscoveryHit).where(DiscoveryHit.query_id == q.id)).all() == hits_before
    niche = session.get(Niche, q.niche_id)
    assert niche.name == "Technology"
    assert niche.group_id == G.get_group(session, "technology").id

    card = _tech_card(session)
    assert card.status == NR.STATUS_RESEARCHED
    assert card.n_queries == 1
    assert [c.youtube_channel_id for c in card.channels] == [TECH]


def test_linked_search_stays_out_of_the_other_group(session, client, fake):
    q = _run_unlinked_tech_search(session, client, fake)
    link_queries(session, [q.id], "Technology")
    session.commit()
    assert _tech_card(session, "firearms-survival").status == NR.STATUS_NOT_RESEARCHED


def test_refuses_a_niche_from_another_group_and_changes_nothing(session, client, fake):
    q = _run_unlinked_tech_search(session, client, fake)
    add_query(session, "pcp air rifle", niche="Technology", group="firearms-survival")  # niche lands in firearms
    session.commit()
    with pytest.raises(InvalidQuery, match="another research group"):
        link_queries(session, [q.id], "Technology")
    session.rollback()
    assert session.get(DiscoveryQuery, q.id).niche_id is None


def test_refuses_mixed_groups_unknown_numbers_and_empty_niche(session, client, fake):
    q = _run_unlinked_tech_search(session, client, fake)
    gun, _ = add_query(session, "crossbow hunting", group="firearms-survival")
    session.commit()
    with pytest.raises(InvalidQuery, match="different research groups"):
        link_queries(session, [q.id, gun.id], "Technology")
    with pytest.raises(InvalidQuery, match="#999"):
        link_queries(session, [q.id, 999], "Technology")
    with pytest.raises(InvalidQuery, match="empty"):
        link_queries(session, [q.id], "  ")
    session.rollback()
    assert session.get(DiscoveryQuery, q.id).niche_id is None
    assert session.get(DiscoveryQuery, gun.id).niche_id is None


def test_cli_add_query_warns_then_link_query_links(session, client, fake, capsys):
    from backend.app import cli
    G.ensure_default_groups(session)
    session.commit()
    assert cli.main(["add-query", "ai gadgets 2026", "--group", "technology", "--schedule", "manual"]) == 0
    out = capsys.readouterr().out
    assert "no category counts this search" in out
    qid = session.scalar(select(DiscoveryQuery.id).where(DiscoveryQuery.query_text == "ai gadgets 2026"))
    assert f"link-query {qid} --niche Technology" in out

    assert cli.main(["link-query", str(qid), "--niche", "Technology"]) == 0
    out = capsys.readouterr().out
    assert f'Linked: #{qid} "ai gadgets 2026" -> niche "Technology"; Explore Niches categories: Technology' in out

    assert cli.main(["list-queries"]) == 0
    out = capsys.readouterr().out
    assert f'#{qid} [manual] "ai gadgets 2026"' in out and "group=technology niche=Technology" in out

    assert cli.main(["link-query", "4242", "--niche", "Technology"]) == 2
    assert "Nothing was changed" in capsys.readouterr().err


def test_cli_add_query_that_matches_a_seed_gives_no_warning(session, capsys):
    from backend.app import cli
    G.ensure_default_groups(session)
    session.commit()
    assert cli.main(["add-query", "pcp air rifle", "--group", "firearms-survival"]) == 0
    assert "no category counts" not in capsys.readouterr().out
