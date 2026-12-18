"""Faceless-first research mode and the interactive tester beta (milestone of 18 Dec 2026, after 06701ae).

FMT   a person's own format call per channel (faceless / on camera / mixed / unknown) with who, when and a note;
      never guessed; filters on Channel Discovery, Competitors, niche Channels, niche and one-input Video Lab;
      the creator's preference (faceless by default) orders lists and shapes ideas.
IDEA  Next-Level Ideas: facts apart from rule-written suggestions, faceless production, related keywords,
      overlap with uploads, reference videos, a save button; no volume, revenue or viral claims.
TEST  per-tester copies: only the shared groups, none of the owner's private data, the owner's file only read;
      testers save local research but never reach quota, AI or admin paths; copies refuse unsafe settings.
"""
from __future__ import annotations

import base64
import hashlib
import sqlite3

import pytest
from sqlalchemy import select

from backend.app.config import get_settings
from backend.app.models import Channel, ChannelFormat, ChannelReviewEvent
from backend.app.services import formats as F
from backend.tests.test_milestone_i_audit import live  # noqa: F401  (pytest fixture)
from backend.tests.test_research_context import tc, world  # noqa: F401  (pytest fixtures)


def _ch(session, handle):
    """The fixture's channels are titled "Channel <handle>" (conftest FakeYouTube)."""
    return session.scalar(select(Channel).where(Channel.title.in_((handle, f"Channel {handle}"))))


# ---- FMT: classification ---------------------------------------------------------------------------------

def test_format_is_set_by_a_person_with_provenance_and_history(session, live):
    ch = _ch(session, "wristtech")
    assert F.format_of(F.formats_of(session, [ch.id]).get(ch.id)) == "unknown"   # nothing guessed
    assert F.set_format(session, ch, "Faceless", note="voiceover + b-roll only") is True
    row = session.get(ChannelFormat, ch.id)
    assert (row.format, row.set_by, row.note) == ("faceless", "user", "voiceover + b-roll only") and row.set_at
    assert F.set_format(session, ch, "faceless") is False                        # same call, nothing changed
    F.set_format(session, ch, "on-camera", by="tester")
    assert session.get(ChannelFormat, ch.id).format == "on_camera"
    assert F.set_format(session, ch, "unknown") is True and session.get(ChannelFormat, ch.id) is None
    ev = session.scalars(select(ChannelReviewEvent).where(ChannelReviewEvent.channel_id == ch.id,
                                                          ChannelReviewEvent.field == "format")).all()
    assert [(e.old_value, e.new_value) for e in ev] == [("unknown", "faceless"), ("faceless", "on_camera"),
                                                        ("on_camera", "unknown")]
    with pytest.raises(F.FormatError):
        F.set_format(session, ch, "ai-generated")


def test_preference_defaults_to_faceless_and_rejects_other_values(session):
    assert F.preference(session) == "faceless" and F.default_filter(session) == "faceless_first"
    F.set_preference(session, "all")
    assert F.preference(session) == "all" and F.default_filter(session) == ""
    with pytest.raises(F.FormatError):
        F.set_preference(session, "vlog")


def test_apply_keeps_unknown_channels_and_never_treats_them_as_on_camera():
    class C:
        def __init__(self, i):
            self.id = i
    rows = [C(1), C(2), C(3)]
    fm = {2: ChannelFormat(channel_id=2, format="faceless"), 3: ChannelFormat(channel_id=3, format="on_camera")}
    assert [c.id for c in F.apply(rows, "faceless_first", fm)] == [2, 1, 3]
    assert [c.id for c in F.apply(rows, "faceless", fm)] == [2]
    assert [c.id for c in F.apply(rows, "unknown", fm)] == [1]
    assert [c.id for c in F.apply(rows, "on_camera", fm)] == [3]
    assert F.parse_filter("all") == "" and F.parse_filter("bogus") == ""


def test_format_route_saves_note_and_channel_page_shows_who_and_when(tc, session, live):
    ch = _ch(session, "gadgetdesk")
    r = tc.post(f"/ui/channels/{ch.id}/format", data={"format": "faceless", "note": "hands only",
                                                     "back": "https://evil.example/"}, follow_redirects=False)
    assert r.status_code == 303 and "evil.example" not in r.headers["location"]
    page = tc.get(f"/channels/{ch.id}").text
    assert "Faceless" in page and "hands only" in page and "set by you" in page
    bad = tc.post(f"/ui/channels/{ch.id}/format", data={"format": "robot"}, follow_redirects=False)
    assert "Format%20not%20saved" in bad.headers["location"]


# ---- FMT: filters on the four list pages ----------------------------------------------------------------

def test_niche_channels_format_filter(tc, session, live):
    F.set_format(session, _ch(session, "gadgetdesk"), "faceless")
    session.commit()
    base = {"group": "technology"}
    only = tc.get("/niches/technology/channels", params=base | {"fmt": "faceless"}).text
    assert "gadgetdesk" in only and "wristtech" not in only
    unknown = tc.get("/niches/technology/channels", params=base | {"fmt": "unknown"}).text
    assert "gadgetdesk" not in unknown and "wristtech" in unknown
    first = tc.get("/niches/technology/channels", params=base).text            # default: faceless first
    assert "wristtech" in first and first.index("gadgetdesk") < first.index("wristtech")
    assert 'name="fmt"' in first and "Faceless first" in first


def test_niche_and_one_input_video_lab_format_filter(tc, session, live):
    F.set_format(session, _ch(session, "wristtech"), "on_camera")
    session.commit()
    v = tc.get("/niches/technology/videos", params={"window": "30d", "fmt": "on_camera", "group": "technology"}).text
    assert "wristtech" in v and "gadgetdesk" not in v
    r = tc.get("/research/videos", params={"q": "smartwatch", "window": "30d", "fmt": "faceless",
                                           "group": "technology"}).text
    assert "wristtech" not in r and 'name="fmt"' in r


def test_channel_discovery_and_competitors_format_filter(tc, session, live):
    from backend.app.services.discovery import list_emerging
    F.set_format(session, _ch(session, "uhrentest"), "mixed")
    session.commit()
    mixed = [v.channel.title for v in list_emerging(session, fmt="mixed")]
    assert mixed == ["Channel uhrentest"]
    assert "Channel uhrentest" not in [v.channel.title for v in list_emerging(session, fmt="unknown")]
    everyone = list_emerging(session)
    assert len(list_emerging(session, fmt="faceless_first")) == len(everyone)
    page = tc.get("/emerging", params={"fmt": "mixed"}).text
    assert "uhrentest" in page and 'name="fmt"' in page
    comp = tc.get("/competitors", params={"fmt": "faceless"})
    assert comp.status_code == 200 and 'id="competitor-format"' in comp.text


# ---- IDEA ------------------------------------------------------------------------------------------------

OWNED = "https://www.youtube.com/@survivalpulsezone"


def test_ideas_separate_facts_from_suggestions_and_shape_faceless_production(tc, session, world):
    F.set_format(session, _ch(session, "Lever Gun Life"), "faceless")
    session.commit()
    t = tc.get("/research/ideas", params={"q": OWNED}).text
    assert "From your stored research" in t and "Suggestions (rules, not data)" in t
    assert "Title starting points" in t and "Hook (first lines)" in t and "Thumbnail concept" in t
    assert "Faceless production" in t and "no presenter" in t.lower()
    assert "Related keywords" in t and "Overlap with your uploads" in t
    assert "Save as video idea" in t and 'name="evidence" value="video:' in t
    for claim in ("search volume:", "estimated revenue", "viral score", "outlier score:"):
        assert claim not in t.lower()


def test_saved_idea_keeps_its_reference_videos_as_evidence(tc, session, world):
    import re
    t = tc.get("/research/ideas", params={"q": OWNED}).text
    form = t[t.index('action="/ui/opportunities"'):]
    form = form[:form.index("</form>")]
    data = dict(re.findall(r'name="([a-z_]+)" value="([^"]*)"', form))
    import html as H
    data = {k: H.unescape(v) for k, v in data.items()}
    r = tc.post("/ui/opportunities", data=data, follow_redirects=False)
    assert r.status_code == 303 and "Not%20saved" not in r.headers["location"], r.headers["location"]
    from backend.app.models import Opportunity
    o = session.scalars(select(Opportunity)).all()[-1]
    assert o.title == data["title"] and "video" in (o.evidence_json or "")


def test_build_ideas_puts_your_faceless_channels_first(session, world):
    from backend.app.services.idea_blueprint import build_ideas
    from backend.app.services.research_context import build_context
    ctx = build_context(session, OWNED)
    ideas = build_ideas(session, ctx)
    assert ideas, "fixture should give at least one idea"
    i = next(x for x in ideas if len({r.channel for r in x.references}) >= 2)
    target = i.references[-1].channel
    F.set_format(session, _ch(session, target), "faceless")
    again = next(x for x in build_ideas(session, ctx) if x.topic == i.topic)
    assert again.references[0].channel == target and again.references[0].fmt == "faceless"
    assert again.faceless_refs >= 1 and any("marked faceless" in e for e in again.evidence)
    assert len(again.title_ideas) == 3 and again.hook and again.thumbnail.startswith("No face")
    assert not any(r.title.lower() in " ".join(again.title_ideas).lower() for r in again.references)
    onc = next(x for x in build_ideas(session, ctx, pref="on_camera") if x.topic == i.topic)
    assert "camera" in onc.production[0].lower() and not onc.thumbnail.startswith("No face")


# ---- TEST: tester access rules ---------------------------------------------------------------------------

TUNNEL = "sara.test-copy.example"
PW = "correct horse battery"


def _auth():
    return {"Authorization": "Basic " + base64.b64encode(f"t:{PW}".encode()).decode()}


@pytest.fixture
def saver(monkeypatch):
    for k, v in {"YTI_TESTER_PASSWORD": PW, "YTI_TESTER_HOSTS": TUNNEL, "YTI_TESTER_CAN_SAVE": "true",
                 "YTI_AUTOMATION_DISCOVERY_ENABLED": "false", "YTI_YOUTUBE_API_KEY": "",
                 "YTI_ANTHROPIC_API_KEY": "", "YTI_AI_ASSISTANT_ENABLED": "false", "YTI_AI_PROVIDER": "rules"}.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    from backend.app.services import tester_access
    tester_access.reset_failures()
    yield
    get_settings.cache_clear()


def _tester(tc):
    tc.base_url = tc.base_url.copy_with(host=TUNNEL)
    tc.post("/ui/privacy/accept", headers=_auth())
    return tc


def test_allowlist_only_local_saves():
    from backend.app.services import tester_access as T

    class S:
        tester_can_save = True
    ok = ["/ui/opportunities", "/ui/opportunities/3/edit", "/ui/notes", "/ui/keyword-lists", "/ui/keyword-lists/2/add",
          "/ui/keyword-evidence", "/ui/channels/9/format", "/ui/channels/9/tags", "/ui/format-preference",
          "/ui/topics", "/ui/topics/4/brief", "/ui/group",
          # 19 Dec 2026: local-only workspace actions (rules-only brief: AI can't be on in a saving copy)
          "/ui/channels/9/classify", "/ui/channels/9/review", "/ui/niches/save", "/ui/niches/my-niche/toggle",
          "/ui/niches/my-niche/move", "/ui/niches/restore", "/ui/suggestions/hide", "/ui/assistant/brief"]
    closed = ["/ui/collect", "/ui/queries/1/run", "/ui/queries", "/ui/topics/4/run", "/ui/topics/4/questions",
              "/ui/ai-admin", "/ui/groups", "/ui/niches/x/run", "/ui/niches/x/research", "/ui/niches/x/delete",
              "/ui/channels/9/collect", "/ui/channels/9/featured", "/ui/research/lookup", "/ui/daily",
              "/ui/competitors", "/ui/channels", "/ui/suggestions/add", "/ui/videos/search",
              "/ui/channels/9/toggle", "/ui/opportunities/3/edit/../../../groups"]
    assert all(T.save_allowed(p, S) for p in ok)
    assert not any(T.save_allowed(p, S) for p in closed)
    S.tester_can_save = False
    assert not T.save_allowed("/ui/notes", S) and T.save_allowed("/ui/group", S)


def test_a_copy_with_a_key_or_automation_refuses_saving_testers(client, monkeypatch, saver):
    from backend.tests.test_opportunity_evidence import _tc
    monkeypatch.setenv("YTI_YOUTUBE_API_KEY", "AIza-not-real")
    get_settings.cache_clear()
    t = _tester(_tc(client, monkeypatch))
    r = t.get("/", headers=_auth())
    assert r.status_code == 403 and "YouTube API key is set" in r.text and "AIza" not in r.text


def test_saving_tester_can_save_local_research_but_not_spend_quota_or_admin(client, monkeypatch, saver, session,
                                                                              live):
    from backend.tests.test_opportunity_evidence import _tc
    t = _tester(_tc(client, monkeypatch))
    ch = _ch(session, "wristtech")
    r = t.post(f"/ui/channels/{ch.id}/format", data={"format": "faceless", "note": "tester call"},
               headers=_auth(), follow_redirects=False)
    assert r.status_code == 303
    session.expire_all()
    row = session.get(ChannelFormat, ch.id)
    assert row.format == "faceless" and row.set_by == "tester"
    assert t.post("/ui/notes", data={"body": "my own note", "back": "/saved"}, headers=_auth(),
                  follow_redirects=False).status_code == 303
    assert t.post("/ui/format-preference", data={"preference": "mixed"}, headers=_auth(),
                  follow_redirects=False).status_code == 303
    for path in ("/ui/collect", "/ui/queries/1/run", "/ui/groups", "/ui/niches/x/run",
                 "/ui/channels/1/collect", "/ui/research/lookup"):
        rr = t.post(path, data={"q": "x", "name": "x"}, headers=_auth())
        assert rr.status_code == 403 and "quota" in rr.text, path
    for path in ("/settings", "/ai-admin", "/automation", "/api/channels", "/quota", "/groups"):
        assert t.get(path, headers=_auth()).status_code == 403, path
    assert "Test copy" in t.get("/research", headers=_auth()).text


# ---- TEST: per-tester copies -----------------------------------------------------------------------------

def _source_db(path):
    """A small owner database: two groups, an owned channel, a channel per group, the owner's notes/settings."""
    from backend.app.migrate import upgrade_to_head
    upgrade_to_head(f"sqlite:///{path.as_posix()}")
    con = sqlite3.connect(path)
    groups = dict(con.execute("select slug, id from research_groups").fetchall())
    now = "2026-12-18 10:00:00"
    rows = [("UCOWNED", "My channel", 1, None), ("UCTECH1", "Tech one", 0, "technology"),
            ("UCTECH2", "Tech two", 0, "technology"), ("UCGUN1", "Gun one", 0, "firearms-survival")]
    for yid, title, owned, grp in rows:
        cur = con.execute("insert into channels (youtube_channel_id, title, is_owned, is_enabled, classification, "
                          "tracking_status, added_at, discovered_at) values (?,?,?,?,?,?,?,?)",
                          (yid, title, owned, 1, "owned" if owned else "unclassified", "tracked", now, now))
        if grp:
            con.execute("insert into channel_group_links (channel_id, group_id, role, approved_by, created_at) "
                        "values (?,?,?,'user',?)",
                        (cur.lastrowid, groups[grp], "competitor", now))
    con.execute("insert into research_notes (subject_type, kind, body, created_by, created_at) "
                "values ('general','note','OWNER SECRET PLAN','user',?)", (now,))
    con.execute("insert into app_settings (key, value, updated_at) values ('privacy_policy_accepted','v1',?)", (now,))
    con.commit()
    con.close()


def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_tester_copy_has_only_shared_groups_and_no_owner_data(tmp_path, monkeypatch):
    from backend.app.services import tester_copies as TC
    monkeypatch.setattr("backend.app.services.groups.configured_owned_ids", lambda *a: {})
    src = tmp_path / "owner.db"
    _source_db(src)
    before = _sha(src)
    base = tmp_path / "testers"
    r = TC.create_copy("sara", ["technology"], source_url=f"sqlite:///{src.as_posix()}", base=base)
    assert _sha(src) == before                                            # the owner's file was only read
    con = sqlite3.connect(r.db)
    assert [x[0] for x in con.execute("select slug from research_groups")] == ["technology"]
    titles = {x[0] for x in con.execute("select title from channels")}
    assert titles == {"Tech one", "Tech two"}                             # no owned channel, no other group
    assert con.execute("select count(*) from research_notes").fetchone()[0] == 0
    assert con.execute("select count(*) from app_settings").fetchone()[0] == 0
    raw = r.db.read_bytes()
    assert b"OWNER SECRET PLAN" not in raw and b"Gun one" not in raw and b"My channel" not in raw   # vacuumed
    assert len(r.password) >= 12 and r.port == TC.FIRST_PORT
    # a second tester: their own file, port and password; listing never shows passwords
    r2 = TC.create_copy("omar", ["technology", "firearms-survival"], source_url=f"sqlite:///{src.as_posix()}",
                        base=base)
    assert r2.db != r.db and r2.port != r.port and r2.password != r.password
    assert all("password" not in t for t in TC.list_testers(base))
    with pytest.raises(TC.TesterCopyError):
        TC.create_copy("sara", ["technology"], source_url=f"sqlite:///{src.as_posix()}", base=base)
    with pytest.raises(TC.TesterCopyError):
        TC.create_copy("Bad Name!", ["technology"], source_url=f"sqlite:///{src.as_posix()}", base=base)
    with pytest.raises(TC.TesterCopyError):
        TC.create_copy("lina", ["nope"], source_url=f"sqlite:///{src.as_posix()}", base=base)
    assert not (base / "lina.db").exists()
    assert TC.remove_copy("omar", base) and not r2.db.exists()
    assert _sha(src) == before


def test_tester_copy_limit_and_safe_serve_settings(tmp_path, monkeypatch):
    from backend.app.config import Settings
    from backend.app.services import tester_access as T
    from backend.app.services import tester_copies as TC
    monkeypatch.setattr("backend.app.services.groups.configured_owned_ids", lambda *a: {})
    src = tmp_path / "owner.db"
    _source_db(src)
    base = tmp_path / "testers"
    for n in ("a1", "a2", "a3", "a4", "a5"):
        TC.create_copy(n, ["technology"], source_url=f"sqlite:///{src.as_posix()}", base=base)
    with pytest.raises(TC.TesterCopyError):
        TC.create_copy("a6", ["technology"], source_url=f"sqlite:///{src.as_posix()}", base=base)
    env = TC.serve_env(TC.load_config("a1", base), base)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    s = Settings()
    assert T.interactive_problems(s) == [] and s.tester_can_save and not s.youtube_api_key
    assert "a1.db" in s.database_url and "a2" not in s.database_url


# ---- W-06: a cut-down copy of a longer phrase with the same evidence is dropped ---------------------------

def test_subsumed_phrase_fragments_are_dropped_but_broader_keywords_stay():
    from backend.app.services.research_context import PhraseRow, drop_subsumed
    rows = [PhraseRow("pcp air rifle", 3, 2, []), PhraseRow("pcp air", 3, 2, []),
            PhraseRow("air rifle", 5, 3, []), PhraseRow("rifle", 3, 2, [])]
    kept = [r.phrase for r in drop_subsumed(rows)]
    assert kept == ["pcp air rifle", "air rifle"]      # "air rifle" has more evidence, so it is a real keyword
    # a longer phrase that only adds the typed word keeps the shorter keyword
    rows = [PhraseRow("smartwatch batteri test", 2, 2, 0), PhraseRow("batteri test", 2, 2, 0)]
    assert [r.phrase for r in drop_subsumed(rows, {"smartwatch"})] == ["smartwatch batteri test", "batteri test"]


# ---- Phase 1 (19 Dec 2026): what a non-technical tester sees -----------------------------------------------

def test_tester_reads_a_tester_privacy_policy_without_host_details(client, monkeypatch, saver):
    from backend.tests.test_opportunity_evidence import _tc
    t = _tc(client, monkeypatch)
    t.base_url = t.base_url.copy_with(host=TUNNEL)
    r = t.get("/privacy", headers=_auth())
    assert r.status_code == 200 and 'id="tester-privacy"' in r.text
    for bad in ("yti.db", ".env", "YTI_", "python -m", "sets no cookies"):
        assert bad not in r.text, bad
    assert "cookies" in r.text and "30 days" in r.text and "youtube.com/t/terms" in r.text


def test_tester_start_page_is_onboarding_and_sidebar_hides_owner_admin(client, monkeypatch, saver):
    from backend.tests.test_opportunity_evidence import _tc
    t = _tester(_tc(client, monkeypatch))
    r = t.get("/start", headers=_auth())
    assert r.status_code == 200 and 'id="tester-welcome"' in r.text and "Sending feedback" in r.text
    assert "YTI_YOUTUBE_API_KEY" not in r.text and "python -m" not in r.text
    nav = t.get("/research", headers=_auth()).text
    for href in ("/settings", "/automation", "/quota", "/groups", "/ai-admin"):
        assert f'href="{href}"' not in nav, href
    assert "what you save stays in your own copy" in nav
    for page, bad in (("/", "seed-profiles"), ("/my-channels", "register-owned-channel"), ("/assistant", ".env"),
                      ("/keywords", "YTI_")):
        assert bad not in t.get(page, headers=_auth()).text, page


def test_owner_still_sees_setup_text_and_admin_links(client, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    t = _tc(client, monkeypatch)
    nav = t.get("/research").text
    assert 'href="/settings"' in nav and 'href="/quota"' in nav
    assert 'id="tester-welcome"' not in t.get("/start").text
    assert 'id="tester-privacy"' not in t.get("/privacy").text


def test_tester_page_script_patterns_match_the_server_allowlist():
    import re
    from backend.app.services import tester_access as T

    class S:
        tester_can_save = True
    pats = [re.compile(p) for p in T.client_patterns(S)]
    for path in ("/ui/notes", "/ui/channels/3/format", "/ui/niches/save", "/ui/group", "/ui/privacy/accept"):
        assert any(p.fullmatch(path) for p in pats), path
    for path in ("/ui/collect", "/ui/queries/1/run", "/ui/videos/search", "/ui/competitors"):
        assert not any(p.fullmatch(path) for p in pats), path
    S.tester_can_save = False
    assert len(T.client_patterns(S)) == len(T.OPEN_POSTS)


def test_tester_copy_retention_deletes_old_youtube_data(session, monkeypatch):
    """tester-serve runs the 30-day retention on the copy at start and every 12 hours (the copy has no key)."""
    import contextlib
    from datetime import timedelta
    from backend.app import db as DB
    from backend.app.models import Video, utcnow
    from backend.app.services import tester_copies as TC

    @contextlib.contextmanager
    def scope():
        yield session
        session.commit()
    monkeypatch.setattr(DB, "session_scope", scope)
    ch = Channel(youtube_channel_id="UCretentiontest", title="Old", is_owned=False)
    session.add(ch)
    session.flush()
    session.add_all([Video(youtube_video_id="OLDVID00001", channel_id=ch.id, title="old",
                           last_updated_at=utcnow() - timedelta(days=40)),
                     Video(youtube_video_id="NEWVID00001", channel_id=ch.id, title="new", last_updated_at=utcnow())])
    session.commit()
    r = TC.apply_retention(30)
    assert r["stale_videos_deleted"] == 1
    ids = {v.youtube_video_id for v in session.scalars(select(Video).where(Video.channel_id == ch.id))}
    assert ids == {"NEWVID00001"}
