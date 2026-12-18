"""Research intelligence (P2-P6 of the 16 Dec 2026 remediation). MOCKED: fake YouTube client, in-memory DB.
These prove the wiring and the rules (separation of facts and hypotheses, no fabricated figures, groups kept
apart, owned channels never competitors), not research quality."""
from __future__ import annotations

import json
from datetime import date

import pytest
from sqlalchemy import select

from backend.app.models import Channel, DiscoveryQuery
from backend.app.services import intelligence as I
from backend.app.services import research_workflow as W
from backend.app.services.discovery import add_query, run_discovery
from backend.tests.test_groups_phase2 import FUT, GUN, SPZ, TECH, _iso
from backend.tests.test_research_workflow import _call, _payload, _setup, writes  # noqa: F401


def _ch(session, ycid):
    return session.scalar(select(Channel).where(Channel.youtube_channel_id == ycid))


# P3 competitor intelligence ----------------------------------------------------------------------------------
def test_competitor_research_separates_facts_hypotheses_recommendations(session, client, fake):
    _setup(session, client, fake)
    gun = _ch(session, GUN)
    from backend.app.services.research import add_note
    add_note(session, "Posts a range day every Friday", subject_type="channel", subject_id=gun.id, kind="fact",
             source_url="https://www.youtube.com/channel/" + GUN)
    add_note(session, "Viewers may want cheaper optics", subject_type="channel", subject_id=gun.id,
             kind="hypothesis")
    add_note(session, "Try a budget scope comparison", subject_type="channel", subject_id=gun.id,
             kind="recommendation")
    session.commit()
    r = I.competitor_research(session, gun)
    assert [n["text"] for n in r["facts"]["your_notes"]] == ["Posts a range day every Friday"]
    assert [n["text"] for n in r["hypotheses"]] == ["Viewers may want cheaper optics"]
    assert [n["text"] for n in r["recommendations"]] == ["Try a budget scope comparison"]
    assert "firearms-survival" in r["channel"]["groups"]
    blob = json.dumps(r)
    assert "budget drone" not in blob  # the technology group's search never appears


def test_owned_channel_is_never_researched_as_competitor(session, client, fake):
    _setup(session, client, fake)
    with pytest.raises(I.IntelligenceError, match="never researched as competitors"):
        I.competitor_research(session, _ch(session, SPZ))


# P4 keyword and market evidence ------------------------------------------------------------------------------
def test_keyword_evidence_keeps_source_types_apart_and_needs_sources(session, client, fake):
    _setup(session, client, fake)
    with pytest.raises(I.IntelligenceError, match="source_url"):
        I.record_keyword_evidence(session, "lever action scope", source_type="google_trends_relative",
                                  observation="Interest peaks in November")
    with pytest.raises(I.IntelligenceError, match="no demand figure"):
        I.record_keyword_evidence(session, "lever action scope", source_type="youtube_search_results",
                                  observation="Mostly reviews", value_text="10K",
                                  source_url="https://www.youtube.com/results?search_query=lever+action+scope")
    I.record_keyword_evidence(session, "lever action scope", source_type="google_trends_relative",
                              observation="YouTube Search property, US, past 12 months: highest in November",
                              value_text="100 (relative)", group="firearms-survival", region_code="us",
                              search_intent="compare", source_url="https://trends.google.com/trends/explore",
                              observed_on=date(2026, 12, 16))
    I.record_keyword_evidence(session, "lever action scope", source_type="google_search_demand",
                              observation="Keyword Planner range", value_text="1K-10K",
                              group="firearms-survival", source_url="https://ads.google.com/")
    session.commit()
    ev = I.list_keyword_evidence(session, phrase="lever action scope")
    assert set(ev["by_source_type"]) == {"google_trends_relative", "google_search_demand"}
    t = ev["by_source_type"]["google_trends_relative"][0]
    assert t["market"] == "US" and t["search_intent_owner_label"] == "compare" and t["observed_on"] == "2026-12-16"
    assert "NOT YouTube" in ev["by_source_type"]["google_search_demand"][0]["source_type_means"]
    tech = I.list_keyword_evidence(session, group="technology")
    assert tech["by_source_type"] == {}


def test_keyword_research_shows_history_related_phrases_and_missing_sources(session, client, fake):
    _setup(session, client, fake)
    add_query(session, "lever action scope mounts", group="firearms-survival")
    session.commit()
    r = I.keyword_research(session, "lever action", group="firearms-survival")
    assert r["saved_youtube_searches"] and r["saved_youtube_searches"][0]["dated_runs_stored"]
    assert "lever action scope mounts" in r["longer_related_phrases_from_your_searches"]
    assert any("Google Search demand" in m for m in r["missing_evidence"])
    assert "alpha" in r["rising_topics"]
    from backend.tests.test_research_brief import _keys
    keys = {k.lower() for k in _keys(r)}
    for banned in ("search_volume", "volume", "difficulty", "rpm", "growth_rate", "demand_score"):
        assert banned not in keys


def test_mcp_cannot_record_keyword_evidence():
    from backend.app.mcp_server import TOOL_NAMES
    assert not any("record_keyword" in n or "add_keyword" in n for n in TOOL_NAMES)


# P5 opportunities --------------------------------------------------------------------------------------------
def test_opportunity_needs_real_evidence_and_keeps_facts_apart(session, client, fake):
    w, t = _setup(session, client, fake)
    note = W.record_audience_problem(session, t.id, "Which scope fits a lever gun", match_words="lever scope")
    session.commit()
    with pytest.raises(I.IntelligenceError, match="at least one evidence"):
        I.create_opportunity(session, title="Budget lever scopes", group="firearms-survival")
    with pytest.raises(I.IntelligenceError, match="don't show demand"):
        I.create_opportunity(session, title="Budget lever scopes", group="firearms-survival",
                             evidence=[{"kind": "gap", "ref": "G1"}])
    with pytest.raises(I.IntelligenceError, match="not in the firearms-survival group"):
        I.create_opportunity(session, title="Budget lever scopes", group="firearms-survival",
                             evidence=[{"kind": "audience_question", "ref": "1"}], target_channel="futurestech")
    with pytest.raises(I.IntelligenceError, match="figures"):
        I.create_opportunity(session, title="Budget lever scopes", group="firearms-survival",
                             evidence=[{"kind": "audience_question", "ref": "1"}],
                             competitor_coverage="Their scope video got 40 views")
    o = I.create_opportunity(session, title="Budget lever scopes", group="firearms-survival", topic_id=t.id,
                             problem_note_id=note.id,
                             evidence=[{"kind": "audience_question", "ref": "1",
                                        "source_url": "https://www.youtube.com/watch?v=NNNNNNNNNN1&lc=cq1"}],
                             competitor_coverage="One competitor covers scope mounting, not budget picks",
                             owned_coverage="No upload of yours matches 'lever scope'",
                             hypothesis="Budget buyers are underserved", recommendation="A budget scope guide",
                             target_channel="survivalpulsezone", created_by="mcp")
    session.commit()
    d = I.opportunity_dict(o)
    assert d["status"] == "proposed" and d["audience_problem"] == "Which scope fits a lever gun"
    assert d["facts"]["evidence"][0]["ref"] == "1" and d["hypothesis"] and d["recommendation"]
    assert d["target_channel_id"] == SPZ
    I.set_opportunity_status(session, o.id, "approved", "go")
    assert [x.id for x in I.list_opportunities(session, group="firearms-survival", status="approved")] == [o.id]
    assert I.list_opportunities(session, group="technology") == []


def test_mcp_propose_opportunity_needs_write_flag_and_stays_proposed(session, client, fake, writes):
    w, t = _setup(session, client, fake)
    res = _payload(_call("propose_opportunity", {"title": "Budget lever scopes", "group": "firearms-survival",
                                                  "evidence": [{"kind": "audience_question", "ref": "1"}],
                                                  "hypothesis": "Budget buyers are underserved"}))
    assert res["status"] == "proposed" and res["created_by"] == "mcp"
    lst = _payload(_call("list_opportunities", {"group": "firearms-survival"}))
    assert lst["items"][0]["title"] == "Budget lever scopes"


def test_mcp_propose_opportunity_refused_without_writes(session, client, fake):
    _setup(session, client, fake)
    res = _call("propose_opportunity", {"title": "x", "evidence": [{"kind": "video", "ref": "V1"}]})
    assert res.is_error and "YTI_MCP_ALLOW_WRITES" in str(res.content)


# P2 independent niche research -------------------------------------------------------------------------------
def test_global_niche_research_needs_no_owned_channel_or_group(session, client, fake):
    """An empty database: no owned channels, competitors or groups. One global search finds new channels."""
    fake.add_channel("UC" + "q" * 22, "freshbushcraft", subs="850")
    fake.add_video("UC" + "q" * 22, "QQQQQQQQQQ1", 12, _iso(2))
    fake.search_results["bushcraft shelter"] = ["QQQQQQQQQQ1"]
    q, _ = add_query(session, "bushcraft shelter", group=None, region_code="US")
    session.commit()
    run_discovery(session, client, query_ids=[q.id], force=True)
    session.commit()
    assert session.scalar(select(Channel).where(Channel.is_owned.is_(True))) is None
    r = I.niche_research(session, "bushcraft shelter", region_code="US", subscribers_max=1000)
    assert [c["youtube_channel_id"] for c in r["newly_discovered_channels"]] == ["UC" + "q" * 22]
    c = r["newly_discovered_channels"][0]
    assert c["status"] == "newly discovered" and c["growth_status"].startswith("not assessed")
    assert c["subscriber_count"] == 850 and c["values_collected_at"]
    assert r["verified_fast_growing_channels"] == [] and "derived metrics" in r["why_no_fast_growing_list"]
    assert I.niche_research(session, "bushcraft shelter", subscribers_min=5000)["newly_discovered_channels"] == []


# P6 profile questions ----------------------------------------------------------------------------------------
def test_profile_questions_list_unreviewed_drafts_without_changing_the_file(tmp_path):
    p = tmp_path / "p.json"
    p.write_text(json.dumps({"channels": [{"key": "spz", "profile": {
        "purpose": "Owned channel", "content_pillars": "DRAFT, edit: x", "target_audience": ""}}]}))
    before = p.read_text()
    qs = I.profile_questions("spz", p)
    assert any(q.startswith("content pillars: still a DRAFT") for q in qs)
    assert any(q.startswith("target audience: not set") for q in qs)
    assert not any(q.startswith("purpose") for q in qs)
    assert p.read_text() == before


def test_migration_head_matches_models(tmp_path):
    """The new tables and columns exist after a real Alembic upgrade on a file database."""
    from sqlalchemy import create_engine, inspect

    from backend.app.migrate import upgrade_to_head
    db = tmp_path / "m.db"
    upgrade_to_head(f"sqlite:///{db}")
    insp = inspect(create_engine(f"sqlite:///{db}"))
    assert {"keyword_evidence", "opportunities"} <= set(insp.get_table_names())
    cols = {c["name"] for c in insp.get_columns("saved_briefs")}
    assert {"evidence_fingerprint", "evidence_check_json", "insufficient_evidence_reason", "complete"} <= cols


def test_cli_research_intel_commands(session, client, fake, capsys):
    """MOCKED DATA: the CLI records keyword evidence and opportunities, refuses a YouTube-search figure and an
    opportunity backed only by a search definition, and refuses owned channels as competitors."""
    from backend.app import cli
    _setup(session, client, fake)
    assert cli.main(["research", "keyword-add", "--phrase", "solar generator", "--source-type",
                     "google_trends_relative", "--observation", "MOCK", "--source-url",
                     "https://trends.google.com/trends/explore", "--value", "62 (relative)"]) == 0
    assert cli.main(["research", "keyword-add", "--phrase", "solar generator", "--source-type",
                     "youtube_search_results", "--observation", "MOCK", "--source-url",
                     "https://www.youtube.com/results", "--value", "100"]) != 0
    capsys.readouterr()
    assert cli.main(["research", "keyword", "solar generator"]) == 0
    assert "google_trends_relative" in capsys.readouterr().out
    assert cli.main(["research", "opportunity-add", "--title", "MOCK", "--evidence", "search:1"]) != 0
    assert cli.main(["research", "opportunity-add", "--title", "MOCK opp", "--evidence", "keyword_evidence:1"]) == 0
    assert cli.main(["research", "opportunity-status", "1", "--status", "rejected"]) == 0
    assert cli.main(["research", "niche", "solar generator"]) == 0
    assert cli.main(["research", "competitor", SPZ]) != 0


def test_ui_keyword_evidence_and_opportunities_pages(session, client, monkeypatch):
    """MOCKED DATA, in-process HTTP: the pages show recorded rows by content (not just status 200), refuse a
    YouTube-search figure, and change an opportunity's status."""
    from fastapi.testclient import TestClient

    import backend.app.main as main
    import backend.app.ui as ui
    from backend.app.main import create_app
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    t = TestClient(create_app(run_migrations=False))
    t.post("/ui/privacy/accept")
    r = t.post("/ui/keyword-evidence", data={"phrase": "solar generator", "source_type": "google_trends_relative",
                                             "observation": "MOCK ROW", "value_text": "62 (relative)",
                                             "source_url": "https://trends.google.com/trends/explore"},
               follow_redirects=False)
    assert r.status_code == 303 and "Saved" in r.headers["location"]
    r = t.post("/ui/keyword-evidence", data={"phrase": "x", "source_type": "youtube_search_results",
                                             "observation": "y", "value_text": "100",
                                             "source_url": "https://www.youtube.com/results"},
               follow_redirects=False)
    # Plain wording for creators, and what they typed comes back so nothing has to be retyped.
    assert "gives%20no%20figure" in r.headers["location"] and "f_observation=y" in r.headers["location"]
    page = t.get("/keyword-evidence").text
    assert "MOCK ROW" in page and "62 (relative)" in page and "not counts" in page
    assert ">100<" not in page
    ev = I.list_keyword_evidence(session)["by_source_type"]["google_trends_relative"][0]["id"]
    I.create_opportunity(session, title="MOCK opportunity", evidence=[{"kind": "keyword_evidence", "ref": str(ev)}],
                         hypothesis="MOCK idea")
    session.commit()
    page = t.get("/opportunities").text
    assert "MOCK opportunity" in page and "Hypothesis (unchecked)" in page
    t.post("/ui/opportunities/1/status", data={"status": "approved", "note": ""})
    assert "approved, proposed by user" in t.get("/opportunities").text
