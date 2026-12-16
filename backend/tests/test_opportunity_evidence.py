"""Opportunity evidence must resolve to stored records, stay inside its research group and carry no raw YouTube
figures (Bugs A, B and C of the 16 Dec 2026 audit of 61b654f). MOCKED: fake YouTube client, in-memory DB.

Each test here was written first and failed on 61b654f:
- Bug A: an invented reference such as Q999999 was accepted and, with every field filled, labelled "supported".
- Bug B: a technology opportunity could link a firearms topic, problem note or keyword evidence.
- Bug C: audience_problem was the one text field the figure check skipped on create and import."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from backend.app.models import Opportunity, ResearchTopic
from backend.app.services import intelligence as I
from backend.app.services import research_workflow as W
from backend.tests.test_research_workflow import _call, _fp, _payload, _setup, _titles, writes  # noqa: F401

FULL = dict(target_audience="Lever gun owners on a budget", search_intent="compare",
            competitor_coverage="One competitor covers mounting, not budget picks",
            owned_coverage="No upload of yours matches 'lever scope'", content_gap="Budget picks (potential gap)",
            content_angle="Three scopes under one budget", market_relevance="US buyers",
            evidence_limitations="One question; no demand figure", recommendation="Film a budget scope guide")


def _tech_topic(session):
    return session.scalar(select(ResearchTopic).where(ResearchTopic.title == "Drones"))


def _q(ref):
    return [{"kind": "audience_question", "ref": ref}]


# ---- Bug A: evidence has to resolve -------------------------------------------------------------------------
@pytest.mark.parametrize("ref", ["Q999999", "999999", "Q1"])
def test_create_refuses_evidence_that_resolves_to_nothing(session, client, fake, ref):
    """Q999999 and question 999999 don't exist; Q1 is a brief-local ID, so without a saved brief it names
    nothing. Before the fix all three were accepted and the first was labelled 'supported'."""
    _setup(session, client, fake)
    with pytest.raises(I.IntelligenceError, match=ref):
        I.create_opportunity(session, title="Budget lever scopes", group="firearms-survival", evidence=_q(ref),
                             audience_problem="Which scope fits a lever gun", **FULL)
    assert session.scalars(select(Opportunity)).all() == []


def test_update_refuses_evidence_that_resolves_to_nothing(session, client, fake):
    _setup(session, client, fake)
    o = I.create_opportunity(session, title="Budget lever scopes", group="firearms-survival", evidence=_q("1"),
                             audience_problem="Which scope fits a lever gun", **FULL)
    with pytest.raises(I.IntelligenceError, match="Q999999"):
        I.update_opportunity(session, o.id, evidence=_q("Q999999"))
    assert json.loads(o.evidence_json)[0]["ref"] == "1"


def test_real_question_supports_and_brief_ids_resolve_through_the_saved_brief(session, client, fake):
    _setup(session, client, fake)
    o = I.create_opportunity(session, title="Budget lever scopes", group="firearms-survival", evidence=_q("1"),
                             audience_problem="Which scope fits a lever gun", **FULL)
    s = I.opportunity_support(o)
    assert s["label"] == "supported" and s["independent_evidence"] == 1 and s["unresolved_evidence"] == []
    sb = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                      report_markdown="r", titles=_titles(["V1"]))
    o2 = I.create_opportunity(session, title="Budget lever scopes 2", group="firearms-survival", evidence=_q("Q1"),
                              saved_brief_id=sb.id, audience_problem="Which scope fits a lever gun", **FULL)
    assert I.opportunity_support(o2)["label"] == "supported"
    with pytest.raises(I.IntelligenceError, match="Q2"):
        I.create_opportunity(session, title="x", group="firearms-survival", evidence=_q("Q2"), saved_brief_id=sb.id)
    with pytest.raises(I.IntelligenceError, match="V1.*not .*audience_question"):
        I.create_opportunity(session, title="x", group="firearms-survival", evidence=_q("V1"), saved_brief_id=sb.id)


def test_stored_fabricated_evidence_reads_as_hypothesis(session, client, fake):
    """Rows written before the fix (or by hand) are judged on read: nothing resolves, so it is a hypothesis."""
    _setup(session, client, fake)
    g = I._group(session, "firearms-survival")
    o = Opportunity(group_id=g.id, title="Old row", audience_problem="Which scope fits a lever gun",
                    evidence_json=json.dumps(_q("Q999999")), status="proposed", created_by="mcp", **FULL)
    session.add(o)
    session.flush()
    s = I.opportunity_support(o)
    assert s["label"] == "hypothesis" and s["independent_evidence"] == 0
    assert s["unresolved_evidence"][0]["ref"] == "Q999999"
    assert I.opportunity_dict(o)["support"]["label"] == "hypothesis"


def test_hypothesis_without_audience_evidence_is_still_saveable(session, client, fake):
    _setup(session, client, fake)
    o = I.create_opportunity(session, title="Lever gun cleaning", group="firearms-survival",
                             evidence=[{"kind": "video", "ref": "NNNNNNNNNN1"}], hypothesis="Maybe wanted")
    assert I.opportunity_support(o)["label"] == "hypothesis"
    with pytest.raises(I.IntelligenceError, match="ZZZZZZZZZZ9"):
        I.create_opportunity(session, title="x", group="firearms-survival",
                             evidence=[{"kind": "video", "ref": "ZZZZZZZZZZ9"}])


def test_owned_channel_cannot_be_cited_as_competitor(session, client, fake):
    from backend.tests.test_groups_phase2 import SPZ
    _setup(session, client, fake)
    with pytest.raises(I.IntelligenceError, match="never competitors"):
        I.create_opportunity(session, title="x", group="firearms-survival",
                             evidence=[{"kind": "competitor", "ref": SPZ}, *_q("1")])


def test_expired_brief_evidence_no_longer_supports(session, client, fake):
    from datetime import datetime, timedelta, timezone
    _setup(session, client, fake)
    sb = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                      report_markdown="r", titles=_titles(["V1"]))
    o = I.create_opportunity(session, title="Budget lever scopes", group="firearms-survival", evidence=_q("Q1"),
                             saved_brief_id=sb.id, audience_problem="Which scope fits a lever gun", **FULL)
    W.expire_saved_brief_evidence(session, now=datetime.now(timezone.utc) + timedelta(days=31))
    s = I.opportunity_support(o)
    assert s["label"] == "hypothesis" and "30 days" in s["unresolved_evidence"][0]["reason"]


# ---- Bug B: no evidence, topic or note from another group --------------------------------------------------
def test_technology_opportunity_cannot_link_firearms_records(session, client, fake):
    w, t = _setup(session, client, fake)
    note = W.record_audience_problem(session, t.id, "Which scope fits a lever gun", match_words="lever scope")
    kw = I.record_keyword_evidence(session, "lever action scope", source_type="google_trends_relative",
                                   observation="Peaks in November", value_text="100 (relative)",
                                   group="firearms-survival", source_url="https://trends.google.com/trends/explore")
    session.flush()
    tech_ok = dict(title="Drone buying", group="technology",
                   evidence=[{"kind": "video", "ref": "FFFFFFFFFF1"}])
    with pytest.raises(I.IntelligenceError, match="topic .*firearms-survival"):
        I.create_opportunity(session, topic_id=t.id, **tech_ok)
    with pytest.raises(I.IntelligenceError, match="topic 99999"):
        I.create_opportunity(session, topic_id=99999, **tech_ok)
    with pytest.raises(I.IntelligenceError, match="note .*firearms-survival"):
        I.create_opportunity(session, problem_note_id=note.id, **tech_ok)
    with pytest.raises(I.IntelligenceError, match="firearms-survival"):
        I.create_opportunity(session, title="Drone buying", group="technology",
                             evidence=[{"kind": "keyword_evidence", "ref": str(kw.id)}])
    with pytest.raises(I.IntelligenceError, match="firearms-survival"):  # the question's video came from a
        I.create_opportunity(session, title="Drone buying", group="technology", evidence=_q("1"))  # firearms search
    with pytest.raises(I.IntelligenceError, match="firearms-survival"):  # a firearms channel's upload
        I.create_opportunity(session, title="Drone buying", group="technology",
                             evidence=[{"kind": "video", "ref": "SSSSSSSSSS1"}])
    o = I.create_opportunity(session, topic_id=_tech_topic(session).id, **tech_ok)
    assert o.topic_id == _tech_topic(session).id
    with pytest.raises(I.IntelligenceError, match="firearms-survival"):
        I.update_opportunity(session, o.id, evidence=[{"kind": "keyword_evidence", "ref": str(kw.id)}])


def test_mcp_refuses_cross_group_links(session, client, fake, writes):
    w, t = _setup(session, client, fake)
    session.commit()
    res = _call("propose_opportunity", {"title": "Drone buying", "group": "technology", "topic_id": t.id,
                                        "evidence": [{"kind": "video", "ref": "FFFFFFFFFF1"}]})
    assert res.is_error and "firearms-survival" in str(res.content)
    res = _call("propose_opportunity", {"title": "Budget scopes", "group": "firearms-survival",
                                        "evidence": [{"kind": "audience_question", "ref": "Q999999"}]})
    assert res.is_error and "Q999999" in str(res.content)


def test_cli_refuses_cross_group_and_fabricated_links(session, client, fake, capsys):
    from backend.app import cli
    w, t = _setup(session, client, fake)
    session.commit()
    assert cli.main(["research", "opportunity-add", "--title", "Drone buying", "--group", "technology",
                     "--topic", str(t.id), "--evidence", "video:FFFFFFFFFF1"]) != 0
    assert cli.main(["research", "opportunity-add", "--title", "Budget scopes", "--group", "firearms-survival",
                     "--evidence", "audience_question:Q999999"]) != 0
    assert session.scalars(select(Opportunity)).all() == []


# ---- Bug C: raw figures in audience_problem ---------------------------------------------------------------
def test_audience_problem_cannot_quote_youtube_figures(session, client, fake):
    _setup(session, client, fake)
    with pytest.raises(I.IntelligenceError, match="figures"):
        I.create_opportunity(session, title="Budget lever scopes", group="firearms-survival", evidence=_q("1"),
                             audience_problem="Their scope video got 40,000 views")
    o = I.create_opportunity(session, title="Budget lever scopes", group="firearms-survival", evidence=_q("1"),
                             audience_problem="Which scope fits a lever gun")
    with pytest.raises(I.IntelligenceError, match="figures"):
        I.update_opportunity(session, o.id, audience_problem="That video has 12K likes")


# ---- import and the dashboard ------------------------------------------------------------------------------
def _export_with(session, mutate):
    from backend.app.services.user_data import export_user_data
    data = export_user_data(session)
    mutate(data)
    return data


def test_import_downgrades_untrusted_refs_and_refuses_figures_and_cross_group_notes(session, client, fake):
    from backend.app.services.user_data import import_user_data
    w, t = _setup(session, client, fake)
    note = W.record_audience_problem(session, t.id, "Which scope fits a lever gun", match_words="lever scope")
    session.commit()
    from backend.app.services.user_data import _note_key
    nkey = _note_key(note)
    base = {"group": "technology", "status": "proposed", "created_by": "mcp", "history": [], **FULL}

    def mutate(d):
        d["data"]["opportunities"] = [
            {**base, "title": "Fabricated", "created_at": "2026-12-16T10:00:00Z",
             "audience_problem": "Which drone to buy", "evidence": _q("Q999999") + _q("7")},
            {**base, "title": "Figures", "created_at": "2026-12-16T10:01:00Z",
             "audience_problem": "That drone video got 90,000 views", "evidence": _q("1")},
            {**base, "title": "Wrong group note", "created_at": "2026-12-16T10:02:00Z",
             "audience_problem": "Which drone to buy", "problem_note": nkey,
             "evidence": [{"kind": "video", "ref": "FFFFFFFFFF1"}]},
        ]
    data = _export_with(session, mutate)
    rep = import_user_data(session, data)
    session.commit()
    titles = {o.title: o for o in session.scalars(select(Opportunity))}
    assert "Figures" not in titles and any("Figures" in w and "figures" in w for w in rep.warnings)
    fab = titles["Fabricated"]
    s = I.opportunity_support(fab)
    assert s["label"] == "hypothesis" and {u["ref"] for u in s["unresolved_evidence"]} == {"Q999999", "7"}
    assert titles["Wrong group note"].problem_note_id is None
    assert any("Wrong group note" in w and "another group" in w for w in rep.warnings)


def test_dashboard_shows_unresolved_evidence_as_hypothesis(session, client, fake, monkeypatch):
    from fastapi.testclient import TestClient

    import backend.app.main as main
    import backend.app.ui as ui
    from backend.app.main import create_app
    _setup(session, client, fake)
    g = I._group(session, "firearms-survival")
    session.add(Opportunity(group_id=g.id, title="Old fabricated row", audience_problem="Which scope",
                            evidence_json=json.dumps(_q("Q999999")), status="proposed", created_by="mcp", **FULL))
    session.commit()
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    tc = TestClient(create_app(run_migrations=False))
    tc.post("/ui/privacy/accept")
    page = tc.get("/opportunities").text
    assert "Old fabricated row" in page and "Q999999" in page and "does not resolve" in page
    assert ">supported<" not in page


def _tc(client, monkeypatch):
    from fastapi.testclient import TestClient

    import backend.app.main as main
    import backend.app.ui as ui
    from backend.app.main import create_app
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    tc = TestClient(create_app(run_migrations=False))
    tc.post("/ui/privacy/accept")
    return tc


def test_dashboard_creates_edits_and_compares_opportunities_with_the_same_checks(session, client, fake,
                                                                                   monkeypatch):
    """MOCKED DATA, in-process HTTP: the Opportunities page can now create and edit, and refuses what the CLI
    and MCP refuse (invented refs, other-group topics, figures)."""
    from urllib.parse import unquote
    w, t = _setup(session, client, fake)
    session.commit()
    tc = _tc(client, monkeypatch)
    assert "New opportunity" in tc.get("/opportunities").text
    base = {"title": "Budget lever scopes", "group": "firearms-survival", "audience_problem": "Which scope fits",
            **FULL}
    r = tc.post("/ui/opportunities", data={**base, "evidence": "audience_question:Q999999"}, follow_redirects=False)
    assert "Q999999" in unquote(r.headers["location"]) and r.headers["location"].startswith("/opportunities?")
    r = tc.post("/ui/opportunities", data={**base, "group": "technology", "topic_id": str(t.id),
                                           "evidence": "video:FFFFFFFFFF1"}, follow_redirects=False)
    assert "firearms-survival" in unquote(r.headers["location"])
    r = tc.post("/ui/opportunities", data={**base, "content_angle": "views: 9000", "evidence": "audience_question:1"},
                follow_redirects=False)
    assert "figures" in unquote(r.headers["location"])
    assert session.scalars(select(Opportunity)).all() == []
    r = tc.post("/ui/opportunities", data={**base, "evidence": "audience_question:1\nvideo:NNNNNNNNNN1"},
                follow_redirects=False)
    assert r.headers["location"].startswith("/opportunities/1?") and "supported" in unquote(r.headers["location"])
    page = tc.get("/opportunities/1").text
    assert "Save changes" in page and "Budget lever scopes" in page
    r = tc.post("/ui/opportunities/1/edit", data={"title": "Budget lever scopes", "content_angle": "Two tiers",
                                                  "note": "narrowed", "evidence": "audience_question:Q999999"},
                follow_redirects=False)
    assert "Q999999" in unquote(r.headers["location"])
    tc.post("/ui/opportunities/1/edit", data={"title": "Budget lever scopes", "content_angle": "Two tiers",
                                              "note": "narrowed"})
    session.expire_all()
    assert session.get(Opportunity, 1).content_angle == "Two tiers"
    assert "narrowed" in tc.get("/opportunities/1").text
    tc.post("/ui/opportunities", data={"title": "Drone picks", "group": "technology", "evidence": "video:FFFFFFFFFF1"})
    tc.post("/ui/opportunities", data={**base, "title": "Second idea", "evidence": "audience_question:1"})
    assert "different research groups" in tc.get("/opportunities/compare?ids=1,2").text
    cmp = tc.get("/opportunities/compare?ids=1,3").text
    assert "Budget lever scopes" in cmp and "Second idea" in cmp
