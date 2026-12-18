"""Milestone I browser-audit findings F11-F15, reproduced with data shaped like the owner's live run.

MOCKED DATA only: a fake YouTube client and a temporary DB. In-process HTTP, not a browser, and not live
API validation. The shape copies the live Milestone I run on 18 Dec 2026: one discovery job that ran six
saved searches (three technology, three firearms-survival), each linked to its niche in its own group,
none of them using a category seed word for word.

F11  The Ideas page must use the same linked searches and stored results as Channels, Video Lab and
     Refresh: no "no search has been run" while searches have run, keywords only from shared wording.
F12  "pcp air rifle review", "crossbow hunting" and "survival gear review" must count for the Airguns,
     Crossbows and Survival gear sub-niches (related: every seed word is in the search).
F13  A title stored with an HTML entity ("&amp;") must show once-decoded everywhere, never "&amp;amp;".
F14  The Refresh run history must show this niche's own counts beside the whole run's totals.
F15  Channels and Video Lab filters: country, channel views, video count, video views, minutes,
     3-minutes-or-less length, and 60/90/180/365-day presets.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text

from backend.app.config import get_settings
from backend.app.models import Channel, DiscoveryHit
from backend.app.services import groups as G
from backend.app.services import niche_ideas as NI
from backend.app.services import niche_radar as NR
from backend.app.services import niche_refresh as NF
from backend.app.services import niche_tables as NT
from backend.app.services.discovery import add_query, run_discovery
from backend.tests.test_research_context import tc  # noqa: F401  (pytest fixture)

FIRE = "firearms-and-survival"
TECH = "technology"

# firearms-survival channels
AIR1, AIR2 = "UC" + "p" * 22, "UC" + "q" * 22
BOW = "UC" + "b" * 22
SUR1, SUR2 = "UC" + "s" * 22, "UC" + "t" * 22
# technology channels
TW1, TW2, DEW = "UC" + "w" * 22, "UC" + "v" * 22, "UC" + "d" * 22


def _iso(days_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _grp(session, slug):
    return G.get_group(session, slug)


@pytest.fixture
def live(session, client, fake):
    """Six saved searches run in ONE job, as on the owner's PC (job 8)."""
    G.ensure_default_groups(session)
    fake.add_channel(AIR1, "airgunbench", subs="41000", country="US")
    fake.add_channel(AIR2, "pcpnation", subs="9000", country="GB")
    fake.add_channel(BOW, "boltandbow", subs="3000", country="US")
    fake.add_channel(SUR1, "packlight", subs="120000", country="CA")
    fake.add_channel(SUR2, "bugoutbasics", subs="700", country="US")
    fake.add_channel(TW1, "wristtech", subs="56000", country="US")
    fake.add_channel(TW2, "gadgetdesk", subs="15000", country="US")
    fake.add_channel(DEW, "uhrentest", subs="22000", country="DE")
    # Shared wording across two channels ("pcp air rifle", "survival gear") is what an observed keyword needs.
    fake.add_video(AIR1, "AIRAIRAIR01", 81000, _iso(3), title="PCP Air Rifle Unboxing & Test")
    fake.add_video(AIR1, "AIRAIRAIR02", 400, _iso(120), duration="PT0M45S", title="PCP air rifle quick shot")
    fake.add_video(AIR2, "AIRAIRAIR03", 15000, _iso(5), duration="PT22M10S", title="Best PCP air rifle under 500")
    fake.add_video(BOW, "BOWBOWBOW01", 2300, _iso(9), duration="PT12M0S", title="Crossbow hunting whitetail")
    fake.add_video(SUR1, "SURSURSUR01", 250000, _iso(2), duration="PT15M0S", title="Survival gear I trust")
    fake.add_video(SUR2, "SURSURSUR02", 900, _iso(200), duration="PT2M30S", title="Cheap survival gear haul")
    fake.add_video(TW1, "TECTECTEC01", 60000, _iso(4), title="Smartwatch battery test 2026")
    fake.add_video(TW2, "TECTECTEC02", 7000, _iso(6), title="AI gadgets on my desk")
    fake.add_video(DEW, "TECTECTEC03", 12000, _iso(8), title="Beste Smartwatch 2026 im Test")
    fake.search_results["pcp air rifle review"] = ["AIRAIRAIR01", "AIRAIRAIR02", "AIRAIRAIR03"]
    fake.search_results["crossbow hunting"] = ["BOWBOWBOW01"]
    fake.search_results["survival gear review"] = ["SURSURSUR01", "SURSURSUR02"]
    fake.search_results["best smartwatch 2026"] = ["TECTECTEC01"]
    fake.search_results["ai gadgets 2026"] = ["TECTECTEC02"]
    fake.search_results["beste smartwatch 2026"] = ["TECTECTEC03"]
    ids = []
    for t in ("best smartwatch 2026", "ai gadgets 2026"):
        ids.append(add_query(session, t, niche="Technology", group="technology")[0].id)
    ids.append(add_query(session, "beste smartwatch 2026", niche="Technology", group="technology",
                         region_code="DE", relevance_language="de")[0].id)
    for t in ("pcp air rifle review", "survival gear review", "crossbow hunting"):
        ids.append(add_query(session, t, niche="Firearms and survival", group="firearms-survival")[0].id)
    session.commit()
    run_discovery(session, client, query_ids=ids)
    session.commit()
    return {"fire": NR.get_category(session, FIRE), "tech": NR.get_category(session, TECH),
            "fg": _grp(session, "firearms-survival"), "tg": _grp(session, "technology")}


# ---------------------------------------------------------------- F12 sub-niche mapping

def test_seed_relation_is_exact_or_every_word_never_a_partial_overlap():
    assert NR.seed_relation("pcp air rifle", "PCP  air rifle") == "exact"
    assert NR.seed_relation("pcp air rifle", "pcp air rifle review") == "related"
    assert NR.seed_relation("crossbow review", "crossbow hunting") == "related"   # "review" is not a topic word
    assert NR.seed_relation("survival gadgets", "survival gear review") is None   # "gadget" is missing
    assert NR.seed_relation("rifle review", "air rifle") == "related"
    assert NR.seed_relation("glock", "lever action rifle") is None


def test_live_searches_map_to_their_sub_niches(session, live):
    cat = live["fire"]
    m = {x.query.query_text: x for x in NI.niche_ideas(session, cat, live["fg"]).searches}
    assert m["pcp air rifle review"].sub_niches == ["Airguns"]          # most words matched wins over "rifle"
    assert m["crossbow hunting"].sub_niches == ["Crossbows"]
    assert m["survival gear review"].sub_niches == ["Survival gear"]   # by the sub-niche's own name
    assert all(x.kind == "related" for x in m.values())
    assert m["survival gear review"].top_seed == "survival gear"
    card = NR.build_card(session, cat, live["fg"])
    assert card.sub_status == {"Airguns": NR.STATUS_RESEARCHED, "Crossbows": NR.STATUS_RESEARCHED,
                               "Survival gear": NR.STATUS_RESEARCHED, "Firearms reviews": NR.STATUS_NOT_RESEARCHED}


def test_sub_niche_filter_uses_the_same_mapping(session, live):
    t = NT.niche_channels(session, live["fire"], live["fg"], sub_niche="Airguns")
    assert {r.channel.youtube_channel_id for r in t.rows} == {AIR1, AIR2}
    rows = NT.niche_videos(session, live["fire"], live["fg"], window="all", sub_niche="Crossbows")
    assert [r.youtube_video_id for r in rows] == ["BOWBOWBOW01"]


# ---------------------------------------------------------------- F11 Ideas page

def test_ideas_agree_with_refresh_that_the_niche_was_researched(session, live):
    for key, grp in (("fire", "fg"), ("tech", "tg")):
        i = NI.niche_ideas(session, live[key], live[grp])
        p = NF.refresh_plan(session, live[key], live[grp], get_settings())
        assert i.researched and i.searches_run == 3
        assert sum(1 for s in p.searches if s.last_run_at) == 3
        assert i.evidence_videos > 0 and i.evidence_channels > 0


def test_ideas_keywords_come_only_from_wording_two_channels_share(session, live):
    i = NI.niche_ideas(session, live["fire"], live["fg"])
    phrases = {k.s.phrase.lower(): k for k in i.observed}
    assert "pcp air rifle" in phrases and "survival gear" in phrases
    k = phrases["pcp air rifle"]
    assert k.s.channels >= 2 and k.s.source.startswith("observed")
    # wording only one channel used is not offered as a keyword
    assert "crossbow hunting whitetail" not in phrases and "battery test" not in phrases
    # nothing from the other group leaks in
    assert not any("smartwatch" in p for p in phrases)


def test_ideas_say_so_instead_of_inventing_keywords_when_evidence_is_thin(session, live):
    i = NI.niche_ideas(session, live["tech"], live["tg"])   # three channels, no shared wording
    assert i.researched
    assert not any("smartwatch 2026" == k.s.phrase.lower() and k.s.channels < 2 for k in i.observed)
    if not i.observed:
        assert any("Nothing is made up" in n for n in i.notes)


def test_opportunity_counts_a_related_search_as_run(session, live):
    i = NI.niche_ideas(session, live["fire"], live["fg"])
    opp = {o.seed: o for o in i.opportunities}
    sg = opp["survival gear"]
    assert sg.run and ("survival gear review", "related") in sg.via
    assert sg.niche_channels == 2
    assert opp["pcp air rifle"].run and opp["crossbow review"].run
    assert not opp["rifle review"].via or all(rel == "related" for _, rel in opp["rifle review"].via)


def test_ideas_page_shows_searches_and_no_contradiction(session, live, tc):
    r = tc.get(f"/niches/{FIRE}/ideas", params={"group": "firearms-survival"})
    assert r.status_code == 200
    t = r.text
    assert 'id="ideas-not-researched"' not in t
    assert 'id="ideas-searches"' in t and t.count('class="niche-search') == 3
    assert 'data-match="related"' in t and "pcp air rifle review" in t


# ---------------------------------------------------------------- F14 Refresh counts

def test_refresh_history_gives_each_niche_its_own_counts(session, live):
    s = get_settings()
    fh = NF.refresh_plan(session, live["fire"], live["fg"], s).history[0]
    th = NF.refresh_plan(session, live["tech"], live["tg"], s).history[0]
    assert fh.job_id == th.job_id and fh.results == th.results == 9   # the same whole-run totals
    assert fh.other_searches == th.other_searches == 3
    assert fh.niche_results == 6 and fh.niche_new_channels == 5
    assert th.niche_results == 3 and th.niche_new_channels == 3
    assert fh.niche_results + th.niche_results == fh.results


def test_refresh_counts_are_unknown_once_the_stored_results_are_gone(session, live):
    session.execute(text("DELETE FROM discovery_hits"))   # what the 30-day retention does to old results
    session.commit()
    h = NF.refresh_plan(session, live["fire"], live["fg"], get_settings()).history[0]
    assert h.niche_results is None and h.niche_new_channels is None
    assert h.results == 9   # the job record still has the whole-run totals


def test_refresh_page_labels_niche_and_whole_run(session, live, tc):
    t = tc.get(f"/niches/{FIRE}/refresh", params={"group": "firearms-survival"}).text
    assert "This niche: 6 stored results, 5 new channels" in t
    assert "Whole run, including 3 other searches: 9 results" in t


# ---------------------------------------------------------------- F13 entities

def _store_raw_escaped_title(session):
    """Write the search title the way code before 17f1163 stored it: HTML-escaped once by search.list,
    bypassing the column type. The videos table keeps videos.list's own title, which YouTube doesn't escape."""
    session.execute(text("UPDATE discovery_hits SET video_title = :t WHERE youtube_video_id = 'AIRAIRAIR01'"),
                    {"t": "PCP Air Rifle Unboxing &amp; Test"})
    session.commit()
    session.expire_all()


def test_entity_stored_by_old_code_reads_back_decoded(session, live):
    _store_raw_escaped_title(session)
    h = session.scalar(select(DiscoveryHit).where(DiscoveryHit.youtube_video_id == "AIRAIRAIR01"))
    assert h.video_title == "PCP Air Rifle Unboxing & Test"


@pytest.mark.parametrize("path", ["", "/channels", "/videos?window=all", "/ideas", "/refresh"])
def test_niche_pages_never_double_escape(session, live, tc, path):
    _store_raw_escaped_title(session)
    sep = "&" if "?" in path else "?"
    t = tc.get(f"/niches/{FIRE}{path}{sep}group=firearms-survival").text
    assert "&amp;amp;" not in t
    if path in ("/channels", "/videos?window=all"):
        assert "Unboxing &amp; Test" in t   # escaped exactly once in the HTML source, shown as "&"


@pytest.mark.parametrize("path", ["/research?q=pcp+air+rifle&group=firearms-survival", "/research/videos?q=pcp+air+rifle",
                                  "/keywords", "/keywords/markets", "/trends", "/emerging", "/keywords/{qid}"])
def test_search_and_keyword_pages_never_double_escape(session, live, tc, path):
    _store_raw_escaped_title(session)
    qid = session.scalar(select(DiscoveryHit.query_id).where(DiscoveryHit.youtube_video_id == "AIRAIRAIR01"))
    r = tc.get(path.replace("{qid}", str(qid)))
    assert r.status_code == 200
    assert "&amp;amp;" not in r.text


def test_channel_page_never_double_escapes(session, live, tc):
    _store_raw_escaped_title(session)
    cid = session.scalar(select(Channel.id).where(Channel.youtube_channel_id == AIR1))
    t = tc.get(f"/channels/{cid}").text
    assert "&amp;amp;" not in t


# ---------------------------------------------------------------- F15 filters

def test_video_presets_include_60_90_180_365_days(session, live):
    for k in ("60d", "90d", "180d", "365d"):
        assert k in NT.VIDEO_WINDOWS
    ids = lambda w: {r.youtube_video_id for r in NT.niche_videos(session, live["fire"], live["fg"], window=w)}
    assert "AIRAIRAIR02" not in ids("90d") and "AIRAIRAIR02" in ids("180d")   # published 120 days ago
    assert "SURSURSUR02" not in ids("180d") and "SURSURSUR02" in ids("365d")  # published 200 days ago


def test_video_views_minutes_and_length_filters(session, live):
    f = lambda **k: [r.youtube_video_id for r in NT.niche_videos(session, live["fire"], live["fg"],
                                                                     window="all", **k)]
    assert set(f(min_views="10000")) == {"AIRAIRAIR01", "AIRAIRAIR03", "SURSURSUR01"}
    assert set(f(max_views="1000")) == {"AIRAIRAIR02", "SURSURSUR02"}
    assert set(f(min_minutes="10", max_minutes="20")) == {"BOWBOWBOW01", "SURSURSUR01"}
    assert set(f(length="short")) == {"AIRAIRAIR02", "SURSURSUR02"}            # 45 s and 2 min 30 s
    assert "AIRAIRAIR02" not in f(length="long")
    with pytest.raises(NT.TableError):
        f(min_views="500", max_views="10")
    with pytest.raises(NT.TableError):
        f(length="vertical")


def test_channel_country_views_and_video_count_filters(session, live):
    t = lambda **k: {r.channel.youtube_channel_id for r in NT.niche_channels(session, live["fire"], live["fg"],
                                                                              **k).rows}
    assert t(country="us") == {AIR1, BOW, SUR2}
    assert t(country="GB, CA") == {AIR2, SUR1}
    assert t(min_views="1") == {AIR1, AIR2, BOW, SUR1, SUR2}        # fake channels report 50,000 views
    assert t(max_views="100") == set()
    assert t(min_videos="4") == set()                                  # fake channels report 3 videos
    bad = NT.niche_channels(session, live["fire"], live["fg"], country="USA")
    assert bad.errors and "two-letter" in bad.errors[0]


def test_filter_pages_explain_their_limits(session, live, tc):
    v = tc.get(f"/niches/{FIRE}/videos", params={"group": "firearms-survival", "window": "365d",
                                                  "length": "short"}).text
    assert 'id="video-range-note"' in v and "doesn't say which videos are Shorts" in v
    assert 'id="video-retention-note"' in v and "30 days" in v
    assert "AIRAIRAIR02" in v and "AIRAIRAIR03" not in v
    c = tc.get(f"/niches/{FIRE}/channels", params={"group": "firearms-survival", "country": "DE"}).text
    assert 'id="channel-country-note"' in c
