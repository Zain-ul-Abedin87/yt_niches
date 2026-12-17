"""Discovery relevance check: deterministic, no API, no AI."""
from __future__ import annotations

import json
import os

from sqlalchemy import select

from backend.app.models import Alert, Channel, ChannelLabel, DiscoveryHit, DiscoveryQuery, Video
from backend.app.services import relevance as R
from backend.tests.demo_data import make_demo_db, seed
from backend.tests.subprocess_utf8 import run_cli


def test_query_terms_drop_filler_and_fold_plurals():
    assert R.query_terms("best budget survival knives 2026") == ["budget", "survival", "knif"]
    assert [R.needed_matches(n) for n in (1, 2, 3, 4, 5)] == [1, 2, 2, 2, 3]


def test_partial_match_in_wrong_category_is_off_topic():
    h = R.check_hit("lever action rifle", "Stock market action today: what happens next", None, "25",
                    "Daily Markets", "Economy news", {"26", "19"})
    assert not h.on_topic
    assert h.matched == ["action"]
    assert any("1 of the search words" in r for r in h.reasons)
    assert any("News & Politics" in r for r in h.reasons)


def test_one_word_search_needs_the_groups_category():
    news = R.check_hit("survival", "Can the economy survive? Survival of the high street", None, "25", "", "",
                       {"26"})
    own = R.check_hit("survival", "Survival kit build for winter", None, "26", "", "", {"26"})
    assert not news.on_topic and own.on_topic


def test_full_multi_word_match_outweighs_category_and_tags_count():
    h = R.check_hit("lever action rifle", "Range day", json.dumps(["lever action", "rifle"]), "22", "", "",
                    {"26"})
    assert h.on_topic and h.category_ok is False


def test_no_category_evidence_falls_back_to_words():
    assert R.check_hit("budget drone review", "Budget drone tested", None, None, "", "", None).on_topic
    assert not R.check_hit("budget drone review", "Budget cooking", None, None, "", "", None).on_topic


def _add_off_topic(session, out):
    """A news channel found by the gun search, with a video in News & Politics."""
    q = session.scalars(select(DiscoveryQuery).where(DiscoveryQuery.query_text == "lever action rifle")).one()
    ch = Channel(youtube_channel_id="UCnewsdemo000000000000000", title="Demo Market News", is_owned=False,
                 tracking_status="discovered", classification="unclassified")
    session.add(ch)
    session.flush()
    session.add(DiscoveryHit(query_id=q.id, youtube_video_id="newsvid0001", youtube_channel_id=ch.youtube_channel_id,
                             video_title="Stock market action: rates and jobs"))
    session.add(Video(youtube_video_id="newsvid0001", channel_id=ch.id, title="Stock market action: rates and jobs",
                      category_id="25"))
    for c in out["owned"].values():  # own uploads give each group its categories
        for i in range(3):
            session.add(Video(youtube_video_id=f"own{c.id}{i}", channel_id=c.id, title="own upload",
                              category_id="26" if c.title != "FuturesTech" else "28"))
    session.commit()
    return ch


def test_assess_flags_the_news_channel_and_keeps_demo_channels(session):
    out = seed(session)
    news = _add_off_topic(session, out)
    gc = R.group_categories(session)
    assert {"26"} in gc.values() and {"28"} in gc.values()
    verdicts = {v.channel.id: v for v in R.assess_channels(session)}
    assert verdicts[news.id].off_topic
    for ch in out["emerging"]:
        assert not verdicts[ch.id].off_topic  # demo hits contain every search word
    assert all(not v.channel.is_owned for v in verdicts.values())

    assert R.label_off_topic(session, list(verdicts.values())) == 1
    lab = session.scalars(select(ChannelLabel).where(ChannelLabel.channel_id == news.id)).one()
    assert lab.label == R.OFF_TOPIC_LABEL and lab.set_by == "system" and "News & Politics" in lab.reason
    assert R.label_off_topic(session, list(verdicts.values())) == 0  # idempotent
    # Channel and its evidence are kept.
    assert session.get(Channel, news.id) is not None


def test_owner_cannot_set_the_system_label_by_hand(session):
    from backend.app.services import groups as G
    out = seed(session)
    ch = out["emerging"][0]
    try:
        G.set_labels(session, ch, add=[R.OFF_TOPIC_LABEL])
    except G.GroupError as exc:
        assert "likely_off_topic" in str(exc)
    else:
        raise AssertionError("system label accepted from the owner")


def test_overview_hides_off_topic_from_recently_discovered(session):
    from fastapi.testclient import TestClient
    from backend.app.main import create_app
    out = seed(session)
    news = _add_off_topic(session, out)
    R.label_off_topic(session, R.assess_channels(session))
    html = TestClient(create_app()).get("/").text
    assert "Demo New Hunter" in html
    assert news.title not in html


def test_new_channel_alert_marked_read_for_off_topic(session):
    from datetime import datetime, timezone
    from backend.app.services.discovery import _mark_off_topic
    out = seed(session)
    news = _add_off_topic(session, out)
    session.add(Alert(alert_type="new_channel", channel_id=news.id, message="New channel"))
    session.commit()
    _mark_off_topic(session, [news.youtube_channel_id], datetime.now(timezone.utc))
    a = session.scalars(select(Alert).where(Alert.channel_id == news.id)).one()
    assert a.read_at is not None
    assert session.scalars(select(ChannelLabel.label).where(ChannelLabel.channel_id == news.id)).all() == [
        R.OFF_TOPIC_LABEL]


def _on_topic_hit(session, ch, vid="gunvid0001"):
    """A later search meets the same channel again, this time with a real lever action video."""
    q = session.scalars(select(DiscoveryQuery).where(DiscoveryQuery.query_text == "lever action rifle")).one()
    session.add(DiscoveryHit(query_id=q.id, youtube_video_id=vid, youtube_channel_id=ch.youtube_channel_id,
                             video_title="Lever action rifle range test"))
    session.add(Video(youtube_video_id=vid, channel_id=ch.id, title="Lever action rifle range test", category_id="26"))
    session.commit()


def _labels(session, ch):
    return sorted(session.scalars(select(ChannelLabel.label).where(ChannelLabel.channel_id == ch.id)))


def test_known_channel_met_again_is_rechecked(session):
    """Audit F7: a channel already stored and labelled off topic loses the system label when a later
    search finds an on-topic video of it, without the owner running relevance-check by hand."""
    from datetime import datetime, timezone
    from backend.app.services.discovery import _mark_off_topic
    out = seed(session)
    news = _add_off_topic(session, out)
    now = datetime.now(timezone.utc)
    _mark_off_topic(session, [news.youtube_channel_id], now)
    assert _labels(session, news) == [R.OFF_TOPIC_LABEL]
    _on_topic_hit(session, news)
    _mark_off_topic(session, [], now, touched_ids=[news.youtube_channel_id])
    assert _labels(session, news) == []


def test_known_channel_with_only_off_topic_hits_gets_the_label(session):
    from datetime import datetime, timezone
    from backend.app.services.discovery import _mark_off_topic
    out = seed(session)
    news = _add_off_topic(session, out)  # stored before this check existed, never labelled
    assert _labels(session, news) == []
    _mark_off_topic(session, [], datetime.now(timezone.utc), touched_ids=[news.youtube_channel_id])
    assert _labels(session, news) == [R.OFF_TOPIC_LABEL]


def test_recheck_leaves_owner_labelled_tracked_and_owned_channels_alone(session):
    from datetime import datetime, timezone
    from backend.app.services.discovery import _mark_off_topic
    out = seed(session)
    news = _add_off_topic(session, out)
    session.add(ChannelLabel(channel_id=news.id, label="not_relevant", set_by="user"))
    tracked = Channel(youtube_channel_id="UCtrackeddemo00000000000", title="Tracked One", is_owned=False,
                      tracking_status="tracking", classification="unclassified")
    session.add(tracked)
    session.commit()
    q = session.scalars(select(DiscoveryQuery).where(DiscoveryQuery.query_text == "lever action rifle")).one()
    session.add(DiscoveryHit(query_id=q.id, youtube_video_id="trk01", youtube_channel_id=tracked.youtube_channel_id,
                             video_title="Stock market action"))
    session.add(Video(youtube_video_id="trk01", channel_id=tracked.id, title="Stock market action", category_id="25"))
    session.commit()
    owned = list(out["owned"].values())
    _mark_off_topic(session, [], datetime.now(timezone.utc),
                    touched_ids=[news.youtube_channel_id, tracked.youtube_channel_id] + [c.youtube_channel_id for c in owned])
    assert _labels(session, news) == ["not_relevant"]
    assert _labels(session, tracked) == []
    for c in owned:
        assert R.OFF_TOPIC_LABEL not in _labels(session, c)


def test_run_discovery_rechecks_channels_it_meets_again(session):
    """End to end through run_discovery with a fake client: no network, no quota."""
    from datetime import datetime, timedelta, timezone
    from backend.app.services.discovery import _mark_off_topic, run_discovery
    out = seed(session)
    news = _add_off_topic(session, out)
    now = datetime.now(timezone.utc)
    _mark_off_topic(session, [news.youtube_channel_id], now - timedelta(days=2))
    assert _labels(session, news) == [R.OFF_TOPIC_LABEL]
    session.add(Video(youtube_video_id="gunvid0002", channel_id=news.id, title="Lever action rifle range test",
                      category_id="26"))
    session.commit()
    q = session.scalars(select(DiscoveryQuery).where(DiscoveryQuery.query_text == "lever action rifle")).one()

    class Fake:
        def search_videos(self, *a, **k):
            return [{"id": {"videoId": "gunvid0002"},
                     "snippet": {"channelId": news.youtube_channel_id, "title": "Lever action rifle range test",
                                 "publishedAt": "2026-12-01T00:00:00Z"}}]

        def __getattr__(self, name):
            raise AssertionError(f"unexpected YouTube call {name}")

    import backend.app.services.discovery as D
    orig = D._record_channels_and_videos
    D._record_channels_and_videos = lambda *a, **k: None  # the channel and video are already stored
    try:
        r = run_discovery(session, Fake(), query_ids=[q.id], force=True, now=now)
    finally:
        D._record_channels_and_videos = orig
    assert r.status == "succeeded", r.errors
    assert _labels(session, news) == []


def test_cli_relevance_check_is_read_only_by_default(tmp_path):
    db = make_demo_db(tmp_path / "demo.db")
    before = db.read_bytes()
    env = {**os.environ, "YTI_DATABASE_URL": f"sqlite:///{db.as_posix()}"}
    r = run_cli("relevance-check", "--all", env=env)
    assert r.returncode == 0, r.stderr
    assert "read-only" in r.stdout and "likely off topic: 0" in r.stdout
    assert db.read_bytes() == before
    assert not list(tmp_path.glob("*.db-wal"))


# Cases taken from the owner's real read-only run (titles paraphrased, no stored data copied).
GUN_VOCAB = {"pistol", "handgun", "ammo", "rifle", "gun", "holster", "survival", "prepper", "carry"}
GUN_CATS = {"28", "17"}


def test_letters_and_digits_split():
    assert R._words("GLOCK17 vs Glock 19X") == ["glock", "17", "vs", "glock", "19", "x"]
    h = R.check_hit("glock", "GLOCK17 range test", json.dumps(["pistol", "handgun"]), "28", "", "", GUN_CATS,
                    GUN_VOCAB)
    assert h.matched == ["glock"] and h.on_topic


def test_gun_channel_in_autos_is_on_topic_through_shared_words():
    h = R.check_hit("glock", "Glock 19 Gen 6 review", json.dumps(["handgun", "pistol", "ccw"]), "2",
                    "Firearm Insider", "Gun reviews", GUN_CATS, GUN_VOCAB)
    assert h.on_topic and h.category_ok is False
    assert {"handgun", "pistol", "gun"} <= set(h.shared)


def test_rap_and_gaming_hits_need_shared_words():
    rap = R.check_hit("glock", "Key Glock - new single (official audio)", json.dumps(["rap", "memphis"]), "10",
                      "Rap Music", "", GUN_CATS, GUN_VOCAB)
    game = R.check_hit("glock", "CS2 Glock skin opening", json.dumps(["cs2", "skins", "case"]), "20",
                       "Beastwz", "", GUN_CATS, GUN_VOCAB)
    assert not rap.on_topic and not game.on_topic
    assert any("rarely fits" in r for r in rap.reasons)
    # Even a full multi-word match does not rescue Music without shared niche words.
    song = R.check_hit("glock pistol", "Glock pistol (music video)", None, "10", "", "", GUN_CATS, GUN_VOCAB)
    assert not song.on_topic


def test_one_word_entertainment_hit_without_shared_words_is_off_topic():
    news = R.check_hit("amazon", "Amazon earnings: what it means", None, "24", "Bloomberg", "Markets",
                       {"28"}, {"laptop", "phone", "gadget", "review", "unboxing"})
    assert not news.on_topic
    assert any("shares 0 word" in r for r in news.reasons)


def test_group_vocab_from_own_uploads(session):
    out = seed(session)
    for c in out["owned"].values():
        words = ("Pistol ammo test", "Handgun holster pistol", "Ammo storage prepper") if c.title != "FuturesTech" \
            else ("Laptop review", "Phone gadget review", "Laptop battery test")
        for i, t in enumerate(words):
            session.add(Video(youtube_video_id=f"voc{c.id}{i}", channel_id=c.id, title=t, category_id="28"))
    session.commit()
    vocab = R.group_vocab(session)
    assert any({"pistol", "ammo"} <= v for v in vocab.values())
    assert any("laptop" in v for v in vocab.values())
    assert all("test" not in v or len(v) > 0 for v in vocab.values())
    # Groups stay separate: gun words never appear in the technology group's vocabulary.
    tech = [v for v in vocab.values() if "laptop" in v][0]
    assert "pistol" not in tech and "ammo" not in tech


def test_click_bait_words_are_not_niche_words(session):
    """His second run: rap and gaming uploads passed on words like 'insane', 'latest', 'forever'."""
    out = seed(session)
    gun = [c for c in out["owned"].values() if c.title != "FuturesTech"][0]
    titles = ["INSANE latest pistol test", "Ultimate handgun list forever", "Next powerful pistol ammo",
              "Crazy extreme handgun carry", "Latest ammo prices ranked", "Insane carry gear"]
    for i, t in enumerate(titles):
        session.add(Video(youtube_video_id=f"cb{gun.id}{i}", channel_id=gun.id, title=t, category_id="28"))
    session.commit()
    vocab = set().union(*R.group_vocab(session).values())
    assert {"pistol", "handgun", "ammo", "carry"} <= vocab
    assert not vocab & {"insane", "latest", "ultimate", "forever", "next", "powerful", "crazy", "ranked", "list"}
    rap = R.check_hit("glock", "Hardest Mix: Key Glock, latest and powerful", None, "10", "Rap Music", "",
                      {"28"}, vocab)
    assert not rap.on_topic and rap.shared == []
    assert R._stem("prices") == "price" and R._stem("guns") == "gun" and R._stem("analysis") == "analysis"


# Audit F5: his read-only run on 17 Dec 2026 (943faaa). Titles, categories and shared words as his
# output printed them. His firearms group vocabulary: the 25 most used words his output listed plus
# every shared word it reported. Channel descriptions are not in his output, so they are empty here.
REAL_GUN_VOCAB = set("""
gear survival gun firearm tactical amazon weapon rifle pistol gadget technology lethal defense outdoor
find handgun equipment tool self hunting shooting release modern prepper preparedness showcase armory
defensive folding gen ban performance ruger deadly police optic safety caliber carry concealed auto
""".split())
REAL_GUN_CATS = {"28", "17"}
REAL_GLOCK_RUN = [  # (channel, video title, category, expected verdict after F5)
    ("Beastwz", "The GLOCK Meta Is INSANE On Rebirth Island", "20", "off"),
    ("Court 24X", "He Dodged a Glock Switch Charge — Then Judge Raquel West Gave Him 6 Ye", "24", "off"),
    ("GLOCK JATT YT", "BGMI WEEKLY SCRIMS LIVE | ₹700 PRIZE POOL | GLOCK JATT YT", "24", "off"),
    ("Glock9", "7 Days To Die - The Ostrich Challenge EP7 (I Got Wood)", "20", "off"),
    ("Juliano Peretti", "Glock Brasil vs USA.", "22", "unsure"),
    ("Justice Is A Process!!!!", "A Third DNA Profile on the Glock With Daniel Negrete and Fatima | Full", "25",
     "off"),
    ("Rap Music", "Moneybagg Yo Hardest Mix Key Glock, GloRilla, Lil Durk, DaBaby, 42 D", "10", "off"),
    ("The FatFish Podcast", "Glock Dookie w/ DoKnow & Jakarta | EP 108 | FatFish Podcast", "23", "off"),
    ("Tr4pperj0hn", "The ULTIMATE CS2 Glock Skin Tier List!", "20", "off"),
    ("Uknowbckmonk", "Crashing out with a arp,draco,and a glock switch in GTA lV", "20", "off"),
    ("Young forever", "Lil Durk - Glock in My Hoodie (Unreleased)", "10", "off"),
    ("Big Man Hobby Shop And Journey", "Dalawang GLOCK17 sino ang maytaglay na matinding setup showcase", "17", "on"),
    ("Countdown Armory", "KelTec, Glock & XD-M Are Going CRAZY in 2027! (16 Guns) armory defensive firearm folding gen",
     "24", "on"),
    ("Firearm Insider", "GLOCK Just Dropped 5 New 2027 Pistols firearm gen handgun performance ruger", "2", "on"),
    ("Gun Capital", "Glock 19 vs 9 Deadly Animals: What Actually Stops Them gun", "24", "on"),
    ("Jack toy gun", "Special police weapon toy set unboxing | Barrett sniper rifle | hunting pistol gun", "22",
     "off"),
    ("Marc Anthony", "Klarik optics installed on my Glock 45 gen5 gun", "22", "on"),
    ("Randy Reviews It", "2011's have peaked why people are going back to Glock gear gun", "24", "on"),
    ("Recoil Ledger", "15 Handguns Compared: Glock 19 Gen 5 armory caliber carry concealed defense firearm",
     "28", "on"),
    ("Special Operations Equipment (SOE)", "Surefire, Fix Your Stuff, a Glock 19 Will Work equipment gear", "26",
     "on"),
    ("Triple A Coach", "TriggerTech Just Changed the Game for Glock Generation 6 carry concealed defense", "25",
     "on"),
]


def _real_verdict(channel, title, cat):
    h = R.check_hit("glock", title, None, cat, channel, "", REAL_GUN_CATS, REAL_GUN_VOCAB)
    return "on" if h.on_topic else ("unsure" if h.unsure else "off"), h


def test_f5_his_glock_run_juliano_unsure_jack_off_rest_unchanged():
    """Only two outcomes change from his run: Juliano Peretti becomes 'unsure' (too little text to judge)
    and Jack toy gun becomes off topic (a toy). Every other channel keeps its verdict."""
    got = {ch: _real_verdict(ch, t, c)[0] for ch, t, c, _ in REAL_GLOCK_RUN}
    assert got == {ch: want for ch, _, _, want in REAL_GLOCK_RUN}
    _, jack = _real_verdict("Jack toy gun", REAL_GLOCK_RUN[15][1], "22")
    assert any("mentions toy" in r for r in jack.reasons)
    _, jul = _real_verdict("Juliano Peretti", "Glock Brasil vs USA.", "22")
    assert any("too little to judge" in r for r in jul.reasons)


def test_imitation_word_counts_when_the_owners_own_uploads_use_it():
    """An owner who reviews airsoft or toy guns is never filtered out by the imitation list."""
    toy = "Toy pistol unboxing gun"
    assert not R.check_hit("pistol", toy, None, "22", "", "", GUN_CATS, GUN_VOCAB).on_topic
    assert R.check_hit("pistol", toy, None, "22", "", "", GUN_CATS, GUN_VOCAB | {"toy"}).on_topic


def test_long_off_topic_text_is_not_unsure():
    """Enough text that shares nothing with the owner's uploads stays off topic, not unsure."""
    h = R.check_hit("glock", "Glock trial day three: jury hears testimony from detective witness", None, "25",
                    "", "", GUN_CATS, GUN_VOCAB)
    assert not h.on_topic and not h.unsure
    # Gaming, Music and Comedy are never 'unsure', however short the title.
    assert not R.check_hit("glock", "Glock", None, "20", "", "", GUN_CATS, GUN_VOCAB).unsure


def test_unsure_channel_keeps_its_label_and_gets_none_added(session):
    """'Unsure' never changes a label: an existing system label stays, and none is added."""
    out = seed(session)
    lever = session.scalars(select(DiscoveryQuery).where(DiscoveryQuery.query_text == "lever action rifle")).one()
    for c in out["owned"].values():  # own uploads give each group categories and niche words
        for i, t in enumerate(("Pistol ammo test", "Handgun holster pistol", "Ammo storage prepper")):
            session.add(Video(youtube_video_id=f"uns{c.id}{i}", channel_id=c.id, title=t, category_id="26"))
    q = DiscoveryQuery(query_text="glock", group_id=lever.group_id, niche_id=lever.niche_id, max_results=25)
    session.add(q)
    session.flush()
    chans = []
    for n, labelled in ((1, True), (2, False)):
        ch = Channel(youtube_channel_id=f"UCshort{n:017d}", title=f"Short {n}", is_owned=False,
                     tracking_status="discovered", classification="unclassified")
        session.add(ch)
        session.flush()
        session.add(DiscoveryHit(query_id=q.id, youtube_video_id=f"short{n:06d}",
                                 youtube_channel_id=ch.youtube_channel_id, video_title="Glock Brasil vs USA."))
        session.add(Video(youtube_video_id=f"short{n:06d}", channel_id=ch.id, title="Glock Brasil vs USA.",
                          category_id="22"))
        if labelled:
            session.add(ChannelLabel(channel_id=ch.id, label=R.OFF_TOPIC_LABEL, set_by="system", reason="old"))
        chans.append(ch)
    session.commit()
    verdicts = sorted(R.assess_channels(session, [c.id for c in chans]), key=lambda v: v.channel.title)
    assert [v.unsure for v in verdicts] == [True, True], [h.reasons for v in verdicts for h in v.hits]
    assert not any(v.off_topic for v in verdicts)
    R.label_off_topic(session, verdicts)
    labs = {c.title: {l.label for l in session.scalars(select(ChannelLabel).where(ChannelLabel.channel_id == c.id))}
            for c in chans}
    assert labs == {"Short 1": {R.OFF_TOPIC_LABEL}, "Short 2": set()}
