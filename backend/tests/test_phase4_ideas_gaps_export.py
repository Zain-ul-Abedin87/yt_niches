"""Phase 4: daily ideas, keyword families, content gaps and research export, across unrelated niches.

MOCKED: made-up channels and titles in a throwaway database. The niches (history, travel, business, fitness,
gardening, Spanish-language cooking, a brand-new channel with no uploads) are test data only; nothing in the app
names them. Proves: ideas stay inside their research group, don't repeat, can be dismissed or saved; observed and
generated keywords stay apart; gaps are called leads, not demand; exports hold no secrets and no copied YouTube text."""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from itertools import count

import pytest
from sqlalchemy import select

from backend.app.config import get_settings
from backend.app.models import Channel, DailyIdeaPick, Opportunity, Video
from backend.app.services import content_gaps as CG
from backend.app.services import creator_profile as CP
from backend.app.services import daily_ideas as DI
from backend.app.services import groups as G
from backend.app.services import keyword_families as KF
from backend.app.services import research_export as RE
from backend.app.services import watchlist as W

_n = count(5000)
NOW = datetime.now(timezone.utc)

NICHES = {
    "history": ("Ancient Echoes", [
        ("Roman Legion Files", ["Roman legion training explained", "Roman legion armor history", "Fall of the roman empire"]),
        ("Old Empire Stories", ["Roman legion tactics at war", "Roman empire collapse documentary", "Medieval castle siege"]),
        ("Past Lens", ["Roman legion daily life", "Fall of the roman empire timeline", "Medieval castle life"]),
    ], ["Ancient coins explained", "Egyptian pyramids mystery"]),
    "travel": ("Cheap Wander", [
        ("Budget Nomad", ["Budget travel tips for europe", "Cheap flights hack 2026", "Japan rail pass guide"]),
        ("Backpack Planet", ["Budget travel tips asia", "Japan rail pass worth it", "Solo female travel safety"]),
        ("Hostel Hopper", ["Budget travel tips for students", "Japan rail pass explained", "Solo female travel tips"]),
    ], ["Packing light carry on", "Budget travel tips for couples"]),
    "business": ("Side Hustle Lab", [
        ("Money Moves", ["Personal finance basics for beginners", "Index fund investing explained", "Side hustle ideas 2026"]),
        ("Small Biz School", ["Personal finance mistakes to avoid", "Email marketing for small business", "Index fund investing mistakes"]),
        ("Founder Notes", ["Email marketing automation guide", "Personal finance budgeting app", "Index fund investing for beginners"]),
    ], ["Side hustle ideas that work", "Personal finance for students"]),
    "fitness": ("Home Strong", [
        ("Calisthenics Daily", ["Home workout no equipment", "Pull up progression guide", "Mobility routine morning"]),
        ("Lift Smarter", ["Home workout for beginners", "Pull up progression mistakes", "Protein meal prep"]),
        ("Fit Over Forty", ["Home workout full body", "Mobility routine for runners", "Pull up progression program"]),
    ], ["Push up variations", "Home workout small spaces"]),
    "gardening": ("Green Balcony", [
        ("Veg Patch", ["Container gardening tomatoes", "Raised bed soil mix", "Companion planting guide"]),
        ("Grow It Small", ["Container gardening for beginners", "Raised bed soil mistakes", "Seed starting indoors"]),
        ("Allotment Life", ["Container gardening herbs", "Companion planting chart", "Raised bed soil recipe"]),
    ], ["Balcony herb garden"]),
    "cocina": ("Cocina Facil", [
        ("Sabor Casero", ["Receta de pollo al horno", "Tortilla de patatas perfecta", "Paella de mariscos facil"]),
        ("Mesa Latina", ["Receta de pollo con arroz", "Tortilla de patatas jugosa", "Pan casero sin horno"]),
        ("Chef en Casa", ["Receta de pollo al curry", "Paella de mariscos tradicional", "Tortilla de patatas con cebolla"]),
    ], ["Arroz con leche casero", "Receta de pollo frito"]),
}


def _channel(session, title, owned=False):
    c = Channel(youtube_channel_id="UC" + str(next(_n)).rjust(22, "p"), title=title, handle="@" + title.replace(" ", "").lower(),
                is_owned=owned, classification="owned" if owned else "unclassified",
                tracking_status="owned" if owned else "tracked")
    session.add(c)
    session.flush()
    return c


def _videos(session, ch, titles):
    for i, t in enumerate(titles):
        session.add(Video(youtube_video_id=f"p{next(_n):010d}"[:11], channel_id=ch.id, title=t,
                          published_at=NOW - timedelta(days=i + 1), category_id="27"))
    session.flush()


@pytest.fixture
def niches(session):
    G.ensure_default_groups(session)
    out = {}
    for slug, (own_title, comps, own_titles) in NICHES.items():
        grp = G.create_group(session, slug, slug.title())
        own = _channel(session, own_title, owned=True)
        G.link_channel(session, own, grp, "owned", reason="test")
        _videos(session, own, own_titles)
        for title, titles in comps:
            c = _channel(session, title)
            G.link_channel(session, c, grp, "competitor", reason="test")
            _videos(session, c, titles)
        out[slug] = (grp, own)
    grp = G.create_group(session, "brandnew", "Brand new channel")
    fresh = _channel(session, "Brand New Channel", owned=True)
    G.link_channel(session, fresh, grp, "owned", reason="test")
    out["brandnew"] = (grp, fresh)
    session.commit()
    return out


def _recs(session, niches, slug, **kw):
    grp, own = niches[slug]
    prof = CP.get(session, grp.slug, channel_id=own.id)
    return DI.todays(session, get_settings(), group=grp, owned=own, profile=prof, **kw)


# ---------------------------------------------------------------------------- daily ideas
@pytest.mark.parametrize("slug,words", [
    ("history", {"roman", "legion", "empire", "medieval", "castle"}),
    ("travel", {"budget", "travel", "japan", "rail", "solo"}),
    ("business", {"personal", "finance", "index", "fund", "email", "marketing"}),
    ("fitness", {"home", "workout", "pull", "progression", "mobility"}),
    ("gardening", {"container", "gardening", "raised", "bed", "soil", "companion", "planting"}),
    ("cocina", {"receta", "pollo", "tortilla", "patatas", "paella", "mariscos"}),
])
def test_daily_ideas_fit_each_unrelated_niche_and_stay_in_their_group(session, niches, slug, words):
    recs = _recs(session, niches, slug)
    assert 1 <= len(recs) <= DI.DEFAULT_COUNT
    for r in recs:
        assert set(r.topic.lower().split()) & words, r.topic
        # all 14 parts are present
        assert r.angle and r.fit and r.why_chosen and r.evidence and r.titles and r.hook and r.thumbnail
        assert r.references and r.structure and r.production and r.overlap and r.limitations and r.next_action
        others = {t for s, (o, comps, ot) in NICHES.items() if s != slug for _, ts in comps for t in ts}
        assert not any(ref["title"] in others for ref in r.references)
    # the topic words of other niches never appear
    assert not any("roman" in r.topic.lower() for r in recs) or slug == "history"


def test_daily_list_is_stable_and_does_not_repeat_the_next_day(session, niches):
    first = _recs(session, niches, "travel")
    again = _recs(session, niches, "travel")
    assert [r.topic for r in first] == [r.topic for r in again] and all(r.pick_id for r in again)
    tomorrow = _recs(session, niches, "travel", now=NOW + timedelta(days=1))
    assert not {r.topic for r in tomorrow} & {r.topic for r in first}
    # near-same wording counts as a repeat
    assert DI.near_same("Budget travel tips", "budget travel tips for europe")
    assert not DI.near_same("Budget travel tips", "Japan rail pass")


def test_dismiss_save_and_regenerate(session, niches):
    grp, own = niches["fitness"]
    recs = _recs(session, niches, "fitness")
    p0 = DI.get_pick(session, recs[0].pick_id, grp)
    DI.dismiss(session, p0)
    if len(recs) > 1:
        o = DI.save_as_idea(session, DI.get_pick(session, recs[1].pick_id, grp), grp)
        assert o.group_id == grp.id and json.loads(o.evidence_json)[0]["kind"] == "video"
        assert DI.save_as_idea(session, DI.get_pick(session, recs[1].pick_id, grp), grp).id == o.id   # no double save
    session.commit()
    shown = _recs(session, niches, "fitness")
    assert recs[0].topic not in [r.topic for r in shown]
    with pytest.raises(W.WatchError):
        DI.get_pick(session, recs[0].pick_id, niches["travel"][0])   # another group's pick
    fresh = _recs(session, niches, "fitness", regenerate=True)
    saved_topics = {o.title for o in session.scalars(select(Opportunity))}
    assert not {r.topic for r in fresh if r.status == "shown"} & saved_topics


def test_new_channel_without_uploads_and_thin_evidence(session, niches):
    recs = _recs(session, niches, "brandnew")
    assert recs == []          # nothing stored to build on: no invented ideas
    grp, own = niches["brandnew"]
    CP.save(session, grp.slug, {"niche": "container gardening", "format": "faceless"}, channel_id=own.id)
    seeds = DI.seeds_for(session, grp, own, CP.get(session, grp.slug, channel_id=own.id))
    assert [s.why for s in seeds][:1] == ["your channel Brand New Channel"]
    assert any("profile" in s.why for s in seeds)


def test_watched_keywords_feed_daily_ideas(session, niches):
    grp, own = niches["gardening"]
    W.add_item(session, kind="keyword", value="seed starting indoors", group=grp)
    session.commit()
    seeds = DI.seeds_for(session, grp, own, CP.get(session, grp.slug, channel_id=own.id))
    assert any(s.raw == "seed starting indoors" and "keyword you watch" in s.why for s in seeds)


def test_daily_ideas_never_call_ai(session, niches, monkeypatch):
    from backend.app.services import next_ideas as NI
    monkeypatch.setattr(NI, "generate", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no AI")))
    assert _recs(session, niches, "history")


# ---------------------------------------------------------------------------- keyword families
def test_seed_families_keep_observed_and_generated_apart(session, niches):
    grp, _ = niches["travel"]
    fams, notes = KF.families_for_seed(session, "budget travel", grp)
    phrases = [p for f in fams for p in f.phrases]
    assert phrases and any(p.observed for p in phrases)
    for p in phrases:
        assert ("generated" in p.basis.lower() or "rule" in p.basis.lower()) != p.observed or p.observed
    assert all("volume" not in p.basis.lower() for p in phrases)


def test_group_topic_families_and_coverage(session, niches):
    grp, own = niches["history"]
    fams = KF.group_topic_families(session, grp)
    names = {f.name for f in fams}
    assert "legion" in names or "roman" in names, names
    fam = next(f for f in fams if f.name in ("legion", "roman"))
    assert fam.channels >= 2 and fam.coverage == "none"
    assert KF.related_sub_niches(fams) == [f for f in fams if len(f.observed) >= 2]
    # Spanish function words never become a family
    es = {f.name for f in KF.group_topic_families(session, niches["cocina"][0])}
    assert not es & {"de", "con", "al", "la"} and es & {"pollo", "tortilla", "patata", "paella", "receta"}


def test_confirming_a_family_saves_a_keyword_list(session, niches):
    grp, _ = niches["fitness"]
    kl = KF.confirm_family(session, grp, "pull ups", ["pull up progression", "pull up program for beginners"],
                           {"pull up program for beginners"})
    items = {i.phrase: i for i in kl.items}
    assert kl.group_id == grp.id and items["pull up progression"].source == "Observed in stored titles"
    assert items["pull up program for beginners"].source == "Generated by a rule"
    assert {i.cluster for i in kl.items} == {"pull ups"}
    again = KF.confirm_family(session, grp, "pull ups", ["pull up progression"])
    assert again.id == kl.id and len(again.items) == 2
    with pytest.raises(ValueError):
        KF.confirm_family(session, grp, "", [])


# ---------------------------------------------------------------------------- content gaps
def test_content_gaps_are_leads_not_demand(session, niches):
    grp, own = niches["gardening"]
    rep = CG.report(session, grp, owned_channel=own)
    assert rep.uncovered and not rep.notes
    text = " ".join(g.recommendation for g in rep.uncovered).lower()
    assert "lead" in text and "demand" not in text.replace("not proof", "")
    assert any("not proof" in l for l in rep.limitations)
    # a competitor title is never the recommendation
    comp_titles = {t.lower() for _, ts in NICHES["gardening"][1] for t in ts}
    assert not any(g.recommendation.lower() in comp_titles for g in rep.uncovered)


def test_gaps_see_saved_ideas_series_and_new_channels(session, niches):
    from backend.app.services import intelligence as I
    grp, own = niches["history"]
    _videos(session, own, ["Viking longship history part 2", "Viking longship history myths"])
    vid = session.scalar(select(Video).where(Video.title == "Roman legion training explained"))
    I.create_opportunity(session, title="Roman legion training", group=grp.slug,
                         evidence=[{"kind": "video", "ref": vid.youtube_video_id}])
    session.commit()
    rep = CG.report(session, grp, owned_channel=own)
    assert rep.unpublished and any("viking longship" in s.phrase.lower() for s in rep.series)
    assert any(g.saved_idea is not None for g in rep.uncovered + rep.partly)
    new = CG.report(session, niches["brandnew"][0], owned_channel=niches["brandnew"][1])
    assert any("No upload of your channel" in n for n in new.notes)


# ---------------------------------------------------------------------------- export
def test_export_has_own_work_no_secrets_no_copied_youtube_text(session, niches):
    from backend.app.services import intelligence as I
    grp, own = niches["business"]
    recs = _recs(session, niches, "business")
    vid = session.scalar(select(Video).where(Video.title == "Index fund investing explained"))
    o = I.create_opportunity(session, title="My index fund explainer", group=grp.slug,
                             evidence=[{"kind": "video", "ref": vid.youtube_video_id}])
    o.creative_json = json.dumps({"titles": ["Index funds in 8 minutes"], "hook": "My hook",
                                  "references": [{"title": "Index fund investing explained"}]})
    KF.confirm_family(session, grp, "index funds", ["index fund investing"])
    W.add_item(session, kind="keyword", value="email marketing", group=grp)
    session.commit()
    doc = RE.bundle(session, grp, list(RE.KINDS))
    blob = json.dumps(doc)
    assert "My index fund explainer" in blob and "Index funds in 8 minutes" in blob and "index fund investing" in blob
    assert vid.youtube_video_id in blob and "watch?v=" in blob
    comp_titles = [t for _, ts in NICHES["business"][1] for t in ts]
    assert not any(t in blob for t in comp_titles), "copied YouTube titles must not be exported"
    for secret in ("api_key", "token", "password", "client_secret", "yti.db", "sqlite:"):
        assert secret not in blob.lower()
    # another group's work stays out
    other = RE.bundle(session, niches["travel"][0], list(RE.KINDS))
    assert "My index fund explainer" not in json.dumps(other)
    assert len(doc["data"]["daily_ideas"]) == len(recs)


def test_csv_is_excel_safe_and_refuses_forbidden_keys():
    text = RE.to_csv([{"phrase": "=HYPERLINK(\"x\")", "note": "Urdu: آزمائش"}, {"phrase": "+1", "extra": "z"}])
    assert text.startswith("\ufeff")
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    assert rows[0] == ["phrase", "note", "extra"] and rows[1][0].startswith("'=") and rows[2][0] == "'+1"
    assert "آزمائش" in text
    with pytest.raises(ValueError):
        RE._check({"data": [{"refresh_token": "x"}]})


def test_cut_off_topics_get_their_leading_word_back():
    titles = ["Lever action rifle scope mount guide", "Best lever action rifle scope 2026"]
    assert DI.complete_topic("Action rifle scope", titles) == "Lever action rifle scope"
    assert DI.complete_topic("Action rifle scope", ["Lever action rifle scope", "Cheap action rifle scope"]) == \
        "Action rifle scope"                      # the titles disagree: unchanged
    assert DI.complete_topic("Rifle scope", ["The rifle scope guide", "The rifle scope test"]) == "Rifle scope"  # stopword


def test_topics_keep_their_function_words_and_titles_vary_by_rank(session, niches):
    assert DI.natural_wording("Tortilla patatas", ["Tortilla de patatas perfecta", "Tortilla de patatas jugosa"]) \
        == "Tortilla de patatas"
    assert DI.natural_wording("Japan rail pass", ["Japan rail pass guide"]) == "Japan rail pass"
    recs = _recs(session, niches, "cocina")
    assert any(" de " in r.topic for r in recs), [r.topic for r in recs]
    firsts = [r.titles[0].replace(r.topic, "X") for r in _recs(session, niches, "fitness")]
    assert len(set(firsts)) == len(firsts), firsts
