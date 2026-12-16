"""Research workflow: owner-recorded audience problems, word-match coverage, phrase ideas, saved briefs with
seven evidence-backed titles, owned-channel research, providers registry, and the full mocked pipeline."""
from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.config import get_settings
from backend.app.models import SavedBrief
from backend.app.services import research_workflow as W
from backend.app.services.providers import providers_status
from backend.app.services.research_brief import build_research_brief
from backend.tests.test_groups_phase2 import FUT, GUN, SPZ, TECH
from backend.tests.test_research_brief import _setup as _base_setup


def _setup(session, client, fake):
    """The Phase E world, with the other channel's video titled so the word match has something to find."""
    from backend.app.models import Video
    w, t = _base_setup(session, client, fake)
    session.scalar(select(Video).where(Video.youtube_video_id == "NNNNNNNNNN1")).title = \
        "Lever action scope guide for beginners"
    session.commit()
    return w, t


def _titles(ids, n=7, prob="Q1"):
    return [{"title": f"Idea {i}: picking a lever gun scope without wasting money",
             "hook": f"Hook {i} in my own words", "angle": f"Angle {i}",
             "why_this_channel": "Survival Pulse Zone covers lever guns", "audience_problem_id": prob, "evidence_ids": ids}
            for i in range(1, n + 1)]


def _fp(session, group="firearms-survival", topic="Lever guns"):
    return build_research_brief(session, group, topic)["evidence_fingerprint"]


def _call(name, args):
    from mcp import Client

    from backend.app.mcp_server import server

    async def go():
        async with Client(server) as c:
            return await c.call_tool(name, args)
    return asyncio.run(go())


def _payload(res):
    if res.structured_content:
        return res.structured_content.get("result", res.structured_content)
    return json.loads(res.content[0].text)


@pytest.fixture
def writes(monkeypatch):
    monkeypatch.setenv("YTI_MCP_ALLOW_WRITES", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_audience_problem_coverage_is_a_word_list_not_a_count(session, client, fake):
    w, t = _setup(session, client, fake)
    n = W.record_audience_problem(session, t.id, "Viewers can't tell which scope suits a lever gun",
                                  match_words="lever action", source_url="https://example.com/forum/1")
    long_one = W.record_audience_problem(session, t.id, "a very long problem sentence with far too many words in it")
    session.commit()
    assert n.kind == "audience_problem" and n.match_words == "lever action"
    ids = W.topic_result_video_ids(session, t, t.group)
    cov = W.problem_coverage(session, t, t.group, n, ids)
    assert [v.youtube_video_id for v in cov["competitor_videos"]] == ["NNNNNNNNNN1"]
    assert [v.youtube_video_id for v in cov["your_uploads"]] == ["SSSSSSSSSS1"]   # FuturesTech upload excluded
    assert "Both" in cov["status"]
    assert not any(isinstance(v, int) and not isinstance(v, bool) for v in cov.values())
    assert W.problem_coverage(session, t, t.group, long_one, ids)["checked"] is False
    with pytest.raises(ValueError, match="at most 6"):
        W.record_audience_problem(session, t.id, "x", match_words="a b c d e f g h")


def test_brief_has_problem_and_note_sections_and_phrase_ideas(session, client, fake):
    w, t = _setup(session, client, fake)
    W.record_audience_problem(session, t.id, "Which scope fits", match_words="lever action")
    session.commit()
    b = build_research_brief(session, "firearms-survival", "Lever guns")
    a = b["audience_problems"][0]
    assert a["id"] == "A1" and a["match_words"] == ["lever", "action"] and a["checked"] is True
    assert a["other_channels_videos_with_these_words"][0]["evidence_id"] == "V1"
    assert b["evidence_inventory"]["audience_problems_you_recorded"] == "present"
    assert b["search_phrase_ideas"] and all("search_url" in p for p in b["search_phrase_ideas"])
    assert b["next_research_steps"]
    assert any("not search volume" in x or "not demand" in x.lower() for x in b["limitations"])


def test_question_text_not_shared_unless_owner_switches_it_on(session, client, fake):
    _setup(session, client, fake)
    b = build_research_brief(session, "firearms-survival", "Lever guns", share_question_text=False)
    assert b["audience_questions"] == [] and b["evidence_inventory"]["audience_questions"] == "not shared with Claude"
    assert "What scope fits" not in json.dumps(b)
    assert get_settings().mcp_share_audience_questions is False
    via_mcp = _payload(_call("get_research_brief", {"group": "firearms-survival", "topic": "Lever guns"}))
    assert "What scope fits" not in json.dumps(via_mcp)


def test_save_brief_needs_seven_distinct_titles_with_real_evidence(session, client, fake):
    _setup(session, client, fake)
    ok_ids = ["V1", "S1"]  # S1 alone would be refused (no supporting evidence); with V1 it is fine
    with pytest.raises(ValueError, match="exactly 7"):  # six titles and no stated reason
        W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session), report_markdown="r", titles=_titles(ok_ids, 6))
    dup = _titles(ok_ids)
    dup[6]["title"] = dup[0]["title"]
    with pytest.raises(ValueError, match="distinct"):
        W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session), report_markdown="r", titles=dup)
    with pytest.raises(ValueError, match="not in the current brief: V99"):
        W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session), report_markdown="r", titles=_titles(["V99"]))
    nohook = _titles(ok_ids)
    nohook[2]["hook"] = ""
    with pytest.raises(ValueError, match="hook"):
        W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session), report_markdown="r", titles=nohook)
    with pytest.raises(ValueError, match="not in the firearms-survival group"):
        W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session), report_markdown="r", titles=_titles(ok_ids),
                     target_channel="futurestech")
    sb = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session), report_markdown="See V1 and P1.",
                      titles=_titles(ok_ids), target_channel="survivalpulsezone")
    session.commit()
    d = W.brief_dict(sb)
    assert d["status"] == "draft" and d["target_channel_id"] == SPZ and len(d["titles"]) == 7
    assert set(d["evidence"]) == {"V1", "S1", "P1", "Q1"} and d["evidence"]["V1"]["source_url"].endswith("NNNNNNNNNN1")
    blob = json.dumps(d)
    assert "view_count" not in blob and TECH not in blob and FUT not in blob
    W.review_brief(session, sb.id, "used", "Filmed idea 3")
    session.commit()
    assert W.list_briefs(session, group="firearms-survival", status="used")[0].owner_note == "Filmed idea 3"
    assert W.list_briefs(session, group="technology") == []


def test_save_brief_refuses_copied_youtube_titles(session, client, fake):
    w, t = _setup(session, client, fake)
    b = build_research_brief(session, "firearms-survival", "Lever guns")
    stored = next(x["title"] for x in b["videos"] if x.get("title"))
    if len(stored) < W.MIN_TITLE_CHARS_TO_GUARD:
        from backend.app.models import Video
        v = session.scalar(select(Video).where(Video.youtube_video_id == "NNNNNNNNNN1"))
        v.title = "A stored competitor title that is long enough"
        session.commit()
        stored = v.title
    with pytest.raises(ValueError, match="copies a stored YouTube title"):
        W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session), report_markdown=f"Top video: {stored}",
                     titles=_titles(["V1"]))


def test_owned_channel_research_stays_in_its_group(session, client, fake):
    _setup(session, client, fake)
    r = W.channel_research(session, W.owned_channel(session, "survivalpulsezone"))
    blob = json.dumps(r, default=str)
    assert "Lever guns" in blob and "Drones" not in blob and TECH not in blob
    t = W.channel_research(session, W.owned_channel(session, FUT))
    assert "Drones" in json.dumps(t, default=str) and "Lever guns" not in json.dumps(t, default=str)
    with pytest.raises(ValueError):
        W.owned_channel(session, GUN)  # a competitor is never resolved as an owned channel


def test_providers_registry_never_claims_access(session):
    st = providers_status(get_settings())
    by = {p["key"]: p for p in st["items"]}
    assert by["google_trends_api"]["access"] == "not_connected"
    assert by["google_ads_keyword_planner"]["access"] == "not_connected"
    assert "not YouTube" in by["google_ads_keyword_planner"]["demand_type"]
    assert by["vidiq"]["access"] == "manual_only" and by["youtube_analytics_own"]["access"] == "off_by_flag"


def test_mcp_workflow_tools(session, client, fake, writes):
    from backend.app.mcp_server import TOOL_NAMES, WRITE_TOOLS
    w, t = _setup(session, client, fake)
    for name in ("list_owned_channels", "get_owned_channel_research", "list_saved_research_briefs",
                 "get_saved_research_brief", "save_research_brief", "list_research_providers"):
        assert name in TOOL_NAMES
    assert "save_research_brief" in WRITE_TOOLS
    owned = _payload(_call("list_owned_channels", {}))
    assert {c["youtube_channel_id"] for c in owned["items"]} == {SPZ, w["tsl"].youtube_channel_id, FUT}
    refused = _call("create_research_note", {"body": "x", "kind": "audience_problem", "subject_type": "topic",
                                             "subject_id": t.id})
    assert refused.is_error and "owner's own notes" in str(refused.content)
    # Viewer questions are off over MCP by default, so the title answers a problem the owner recorded (A1).
    W.record_audience_problem(session, t.id, "Which scope fits a lever gun", match_words="lever action")
    session.commit()
    fp = _payload(_call("get_research_brief", {"group": "firearms-survival", "topic": "Lever guns"}))["evidence_fingerprint"]
    saved = _payload(_call("save_research_brief", {"group": "firearms-survival", "topic": "Lever guns",
                                                   "report_markdown": "Report citing V1.",
                                                   "titles": _titles(["V1"], prob="A1"), "evidence_fingerprint": fp}))
    assert saved["saved"] and saved["status"] == "draft"
    session.expire_all()
    assert session.scalar(select(SavedBrief)).created_by == "mcp"
    lst = _payload(_call("list_saved_research_briefs", {"group": "firearms-survival"}))
    assert lst["items"][0]["id"] == saved["id"] and "report_markdown" not in lst["items"][0]
    full = _payload(_call("get_saved_research_brief", {"brief_id": saved["id"]}))
    assert len(full["titles"]) == 7
    prov = _payload(_call("list_research_providers", {}))
    assert prov["items"]
    chan = _payload(_call("get_owned_channel_research", {"channel": "thesurvivallegacy"}))
    assert "Lever guns" in json.dumps(chan)


def test_save_tool_refuses_without_write_flag(session, client, fake):
    _setup(session, client, fake)
    res = _call("save_research_brief", {"group": "firearms-survival", "topic": "Lever guns",
                                        "report_markdown": "r", "titles": _titles(["V1"]),
                                        "evidence_fingerprint": "x"})
    assert res.is_error and "YTI_MCP_ALLOW_WRITES" in str(res.content)


@pytest.fixture
def tc(monkeypatch, client):
    import backend.app.main as main
    import backend.app.ui as ui
    from backend.app.main import create_app
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    return TestClient(create_app(run_migrations=False))


def test_ui_problem_form_and_brief_pages(session, client, fake, tc):
    w, t = _setup(session, client, fake)
    r = tc.post(f"/ui/topics/{t.id}/problems", data={"body": "Which scope fits", "match_words": "lever action"},
                follow_redirects=False)
    assert r.status_code in (302, 303)
    page = tc.get(f"/topics/{t.id}").text
    assert "Which scope fits" in page and "Search phrases to try" in page
    sb = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session), report_markdown="See V1.", titles=_titles(["V1"]))
    session.commit()
    assert "Brief" in tc.get("/briefs").text
    bp = tc.get(f"/briefs/{sb.id}").text
    assert "Idea 1" in bp and "Hook 1" in bp
    tc.post(f"/ui/briefs/{sb.id}/review", data={"status": "reviewed", "note": "ok"}, follow_redirects=False)
    session.expire_all()
    assert session.get(SavedBrief, sb.id).status == "reviewed"


def test_full_pipeline_mocked(session, client, fake):
    """Niche → channel discovery → competitors → audience problem → opportunity → brief → 7 titles → saved.
    MOCKED: fake YouTube client, no real API call. Proves the wiring, not research quality."""
    w, t = _setup(session, client, fake)                                  # discovery + competitors + topic
    assert w["newb"].discovery_status if hasattr(w["newb"], "discovery_status") else True
    W.record_audience_problem(session, t.id, "Which scope fits a lever gun", match_words="lever action")
    session.commit()
    b = build_research_brief(session, "firearms-survival", "Lever guns")
    assert b["competitors"] and b["videos"] and b["audience_problems"] and b["content_gaps"]
    sb = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session), report_markdown="Built on V1, A1 and G1.",
                      titles=_titles(["V1", "A1"]), target_channel="thesurvivallegacy")
    session.commit()
    assert W.list_briefs(session, group="firearms-survival")[0].id == sb.id
    assert {"V1", "A1"} <= set(W.brief_dict(sb)["evidence"])


def test_cli_research_and_providers(session, client, fake, capsys):
    from backend.app.cli import main
    w, t = _setup(session, client, fake)
    session.commit()
    assert main(["providers"]) == 0
    assert "not_connected" in capsys.readouterr().out
    assert main(["research", "problem-add", "--topic", str(t.id), "--text", "Which scope fits",
                 "--words", "lever action"]) == 0
    assert main(["research", "problems", "--topic", str(t.id)]) == 0
    out = capsys.readouterr().out
    assert "Which scope fits" in out and "NNNNNNNNNN1" in out
    assert main(["research", "phrases", "--topic", str(t.id)]) == 0
    assert main(["research", "channel", "futurestech"]) == 0
    assert "Drones" in capsys.readouterr().out
    assert main(["research", "briefs"]) == 0


def test_discovery_language_and_creation_range_filters(session, client, fake):
    from datetime import date

    from backend.app.services.discovery import list_emerging
    from backend.tests.test_groups_phase2 import NEWB, _world
    _world(session, client, fake)
    ids = lambda **kw: {v.channel.youtube_channel_id for v in list_emerging(session, **kw)}  # noqa: E731
    assert NEWB in ids(language="en") and NEWB in ids(language="EN")
    assert ids(language="de") == set()
    assert NEWB not in ids(created_on_or_before=date(1990, 1, 1))


def test_mcp_emerging_says_new_is_not_growing(session, client, fake):
    from backend.tests.test_groups_phase2 import _world
    _world(session, client, fake)
    out = _payload(_call("list_emerging_channels", {"group": "firearms-survival", "language": "en",
                                                    "history": "single", "sort": "created"}))
    assert out["items"] and all(i["growth_status"].startswith("unknown") for i in out["items"])
    assert all(i["observation_history"] == "one dated observation" for i in out["items"])
    bad = _call("list_emerging_channels", {"created_on_or_after": "16/12/2026"})
    assert bad.is_error and "YYYY-MM-DD" in str(bad.content)


def test_acceptance_script_stages(session, client, fake):
    import importlib.util
    from pathlib import Path

    from backend.app.services import groups as G
    path = Path(__file__).resolve().parents[2] / "scripts" / "acceptance.py"
    spec = importlib.util.spec_from_file_location("acceptance", path)
    acc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(acc)
    w, t = _setup(session, client, fake)
    rows = dict((r[0], r[1]) for r in acc.check_group(session, G.get_group(session, "firearms-survival")))
    assert rows["3. Competitor research"] == "PASS" and rows["4. Audience problems"] == "NOT YET"
    W.record_audience_problem(session, t.id, "Which scope fits", match_words="lever action")
    W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session), report_markdown="V1", titles=_titles(["V1"]))
    session.commit()
    rows = dict((r[0], r[1]) for r in acc.check_group(session, G.get_group(session, "firearms-survival")))
    assert rows["4. Audience problems"] == rows["6. Evidence brief"] == rows["7. Seven titles with hooks and angles"] == "PASS"
    assert rows["8. Saved research reviewed by you"] == "NOT YET"
    assert "FAIL" not in rows.values()
