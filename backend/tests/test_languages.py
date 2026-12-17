"""Channel language filters (Stage 2 spec §7, Milestone D). Synthetic data only (FakeYouTube).

The language is YouTube's own channel defaultLanguage, or "unknown"; nothing is guessed from titles.
English, Spanish, German and Arabic (right to left) channels; Unicode titles; include/exclude; bad input.
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from backend.app.models import Channel
from backend.app.services import languages as L
from backend.app.services import saved_filters as SF
from backend.tests.test_ui import tc  # noqa: F401  (fixture)

EN, ES, DE, AR, NONE = ("UC" + c * 22 for c in "bcdef")


def _iso(days_ago):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_parse_and_match_rules():
    assert L.parse_list(" es, DE  ar unknown,es ", "x") == ["es", "de", "ar", "unknown"]
    assert L.parse_list("", "x") == [] and L.parse_list(None, "x") == []
    assert L.parse_list("es_MX", "x") == ["es-mx"]
    with pytest.raises(ValueError, match="'spanish!' is not a language code"):
        L.parse_list("es, spanish!", "Channel language")
    assert L.channel_language(None) == "unknown" and L.channel_language("  ") == "unknown"
    assert L.matches("es-419", "es") and L.matches("es", "es") and not L.matches("es", "es-mx")
    assert L.matches("es-MX", "es-mx") and not L.matches("en", "es")
    assert L.matches("unknown", "unknown") and not L.matches("unknown", "en") and not L.matches("en", "unknown")
    assert L.keep("de", ["de", "ar"], None) and not L.keep("en", ["de"], None)
    assert L.keep(None, ["unknown"], None) and not L.keep(None, None, ["unknown"])
    assert not L.keep("es-419", None, ["es"]) and L.keep("en", None, ["es"])
    assert L.is_rtl("ar") and L.is_rtl("he-IL") and L.is_rtl("ur") and not L.is_rtl("de") and not L.is_rtl(None)


def _seed(tc, fake, session):
    """Four discovered channels from one search: en, es-419, de, ar, and one YouTube gives no language for."""
    fake.add_channel("UC" + "o" * 22, "mine")
    assert tc.post("/ui/channels", data={"url": "@mine", "niche_label": "firearms"}).status_code in (200, 303)
    titles = {EN: "Prepper Basics", ES: "Supervivencia Total", DE: "Überleben im Wald", AR: "البقاء في البرية",
              NONE: "Bushcraft Notes"}
    langs = {EN: "en", ES: "es-419", DE: "de", AR: "ar", NONE: None}
    vids = []
    for i, cid in enumerate((EN, ES, DE, AR, NONE)):
        fake.add_channel(cid, f"ch{i}")
        fake.channels[cid]["snippet"]["title"] = titles[cid]
        if langs[cid]:
            fake.channels[cid]["snippet"]["defaultLanguage"] = langs[cid]
        vid = f"VID{i:08d}"
        fake.add_video(cid, vid, 100 + i, _iso(2))
        vids.append(vid)
    fake.search_results["survival kit"] = vids
    r = tc.post("/ui/queries", data={"query_text": "survival kit", "niche": "firearms", "schedule": "daily",
                                     "run_now": "1"}, follow_redirects=False)
    assert r.status_code == 303
    session.expire_all()
    stored = {c.youtube_channel_id: c for c in session.scalars(select(Channel))}
    # the real collection path stored YouTube's own field, or nothing
    assert stored[ES].default_language == "es-419" and stored[NONE].default_language is None
    return titles


def _shown(page, titles):
    return {cid for cid, t in titles.items() if t in page}


def test_include_exclude_unknown_on_the_page(tc, fake, session):
    titles = _seed(tc, fake, session)
    assert _shown(tc.get("/emerging").text, titles) == set(titles)
    assert _shown(tc.get("/emerging?channel_language=es").text, titles) == {ES}
    assert _shown(tc.get("/emerging?channel_language=de,+ar").text, titles) == {DE, AR}
    assert _shown(tc.get("/emerging?channel_language=unknown").text, titles) == {NONE}
    assert _shown(tc.get("/emerging?exclude_language=unknown").text, titles) == {EN, ES, DE, AR}
    assert _shown(tc.get("/emerging?exclude_language=en+es").text, titles) == {DE, AR, NONE}
    assert _shown(tc.get("/emerging?channel_language=es&exclude_language=es-419").text, titles) == set()


def test_language_badge_unicode_and_rtl(tc, fake, session):
    titles = _seed(tc, fake, session)
    page = tc.get("/emerging").text
    assert "language: es-419" in page and "language: de" in page and "language: en" in page
    assert "language: ar (right to left)" in page
    # a channel YouTube gives no language for reads unknown; nothing is guessed from its title
    assert page.count("language: unknown") == 1
    for t in titles.values():
        assert t in page  # Unicode titles stored and shown as YouTube returned them
    assert f'dir="auto" href="/channels/' in page


def test_bad_language_is_explained_not_applied(tc, fake, session):
    titles = _seed(tc, fake, session)
    r = tc.get("/emerging?channel_language=spanish!")
    assert r.status_code == 200
    assert "Channel language: &#39;spanish!&#39; is not a language code" in r.text or \
        "Channel language: 'spanish!' is not a language code" in r.text
    assert _shown(r.text, titles) == set(titles)  # the bad filter is not applied


def test_language_filters_kept_in_saved_filters():
    q = SF.clean_query("channel_language=es%2C+ar&exclude_language=unknown&page=2")
    assert q == "channel_language=es%2C+ar&exclude_language=unknown"


def test_language_is_separate_from_country(tc, fake, session):
    titles = _seed(tc, fake, session)
    # every seeded channel reports country US; the language filter still splits them by language
    assert _shown(tc.get("/emerging?channel_language=ar").text, titles) == {AR}
    ar = session.scalar(select(Channel).where(Channel.youtube_channel_id == AR))
    assert ar.country == "US" and ar.default_language == "ar"
