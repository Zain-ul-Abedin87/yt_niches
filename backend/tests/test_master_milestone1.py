"""Master execution prompt, milestone 1 (16 Dec 2026): the 12-part opportunity with history and comparison,
per-title review of saved briefs, title detail fields, and saved keyword lists. MOCKED: fake YouTube client,
in-memory DB. These prove the rules (no figures, groups kept apart, owner-only title review, history kept,
competitor gaps never called proof), not research quality."""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from backend.app.models import OpportunityEvent, SavedTitleReview
from backend.app.services import intelligence as I
from backend.app.services import research_workflow as W
from backend.app.services.user_data import export_user_data, import_user_data
from backend.tests.test_groups_phase2 import GUN, SPZ
from backend.tests.test_research_workflow import _call, _fp, _payload, _setup, _titles, writes  # noqa: F401
from backend.tests.test_user_data_v2 import _fresh

FULL = dict(target_audience="New lever gun owners on a budget", search_intent="compare",
            competitor_coverage="One competitor covers mounting, not budget picks",
            owned_coverage="No upload of yours matches 'lever scope'",
            content_gap="Budget scope picks for lever guns look uncovered in your searches",
            content_angle="Three price tiers, tested on one rifle", market_relevance="US and CA buyers",
            evidence_limitations="One viewer question; no search demand data recorded",
            recommendation="Record keyword evidence, then draft the brief")


def _opp(session, t, **kw):
    args = dict(title="Budget lever scopes", group="firearms-survival", topic_id=t.id,
                evidence=[{"kind": "audience_question", "ref": "1"}], audience_problem="Which scope fits")
    args.update(kw)
    return I.create_opportunity(session, **args)


def test_twelve_part_opportunity_support_label_and_history(session, client, fake):
    w, t = _setup(session, client, fake)
    full = _opp(session, t, **FULL)
    d = I.opportunity_dict(full)
    assert d["support"]["label"] == "supported" and d["support"]["missing_fields"] == []
    for k in ("target_audience", "search_intent", "potential_gap", "content_angle", "market_relevance",
              "evidence_limitations"):
        assert d[k]
    # competitor coverage alone is never support
    thin = _opp(session, t, title="Copy what rivals skip", evidence=[{"kind": "competitor", "ref": GUN}],
                audience_problem=None)
    sup = I.opportunity_dict(thin)["support"]
    assert sup["label"] == "hypothesis" and "does not show that viewers want it" in sup["reason"]
    assert "target audience" in sup["missing_fields"]
    # history: created, status, edits, evidence
    I.set_opportunity_status(session, full.id, "approved", "go")
    I.update_opportunity(session, full.id, content_angle="Two price tiers", note="cheaper test")
    kw = I.record_keyword_evidence(session, "lever scope", source_type="google_trends_relative",
                                   observation="Peaks in November", value_text="100 (relative)",
                                   group="firearms-survival", source_url="https://trends.google.com/trends/explore")
    I.update_opportunity(session, full.id, evidence=[{"kind": "audience_question", "ref": "1"},
                                                     {"kind": "keyword_evidence", "ref": str(kw.id)}])
    I.set_opportunity_status(session, full.id, "used")
    fields = [h["field"] for h in I.opportunity_history(session, full.id)]
    assert fields == ["created", "status", "content_angle", "evidence", "status"]
    assert I.opportunity_history(session, full.id)[1]["note"] == "go"


def test_opportunity_rules_figures_intent_brief_group_and_mcp_edit_limits(session, client, fake):
    w, t = _setup(session, client, fake)
    with pytest.raises(I.IntelligenceError, match="figures"):
        _opp(session, t, content_angle="Their video got 4,000 views")
    with pytest.raises(I.IntelligenceError, match="search_intent"):
        _opp(session, t, search_intent="viral")
    o = _opp(session, t)
    with pytest.raises(I.IntelligenceError, match="figures"):
        I.update_opportunity(session, o.id, content_gap="only 12 views")
    with pytest.raises(I.IntelligenceError, match="don't show demand"):
        I.update_opportunity(session, o.id, evidence=[{"kind": "gap", "ref": "G1"}])
    with pytest.raises(I.IntelligenceError, match="unknown fields"):
        I.update_opportunity(session, o.id, revenue="lots")
    I.set_opportunity_status(session, o.id, "approved")
    with pytest.raises(I.IntelligenceError, match="still proposed"):
        I.update_opportunity(session, o.id, changed_by="mcp", hypothesis="x")
    # a brief of another group can't be linked
    sb = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                      report_markdown="See V1.", titles=_titles(["V1"]))
    tech = I.create_opportunity(session, title="Drone picks", group="technology",
                                evidence=[{"kind": "video", "ref": "FFFFFFFFFF1"}])
    with pytest.raises(I.IntelligenceError, match="another research group"):
        I.update_opportunity(session, tech.id, saved_brief_id=sb.id)
    I.update_opportunity(session, o.id, saved_brief_id=sb.id)
    assert I.opportunity_dict(o)["saved_brief_id"] == sb.id
    with pytest.raises(I.IntelligenceError, match="different research groups"):
        I.compare_opportunities(session, [o.id, tech.id])
    o2 = _opp(session, t, title="Second idea")
    cmp = I.compare_opportunities(session, [o.id, o2.id])
    assert cmp["group"] == "firearms-survival" and len(cmp["opportunities"]) == 2


def test_mcp_update_and_get_opportunity(session, client, fake, writes):
    _setup(session, client, fake)
    res = _payload(_call("propose_opportunity", {"title": "Budget lever scopes", "group": "firearms-survival",
                                                  "evidence": [{"kind": "audience_question", "ref": "1"}],
                                                  **FULL, "audience_problem": "Which scope fits"}))
    assert res["support"]["label"] == "supported"
    upd = _payload(_call("update_proposed_opportunity", {"opportunity_id": res["id"], "note": "narrowed",
                                                          "fields": {"content_angle": "Two tiers"}}))
    assert upd["content_angle"] == "Two tiers"
    got = _payload(_call("get_opportunity", {"opportunity_id": res["id"]}))
    assert [h["field"] for h in got["history"]] == ["created", "content_angle"]
    assert got["history"][1]["changed_by"] == "mcp"


def test_title_details_and_owner_only_title_review(session, client, fake):
    _setup(session, client, fake)
    titles = _titles(["V1"])
    for t in titles[:6]:
        t.update(target_audience="New owners", reason="Asked in Q1", differentiation="Tested on one rifle",
                 structure="Problem, three picks, verdict", limitations="One question only")
    sb = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                      report_markdown="See V1.", titles=titles)
    d = W.brief_dict(sb)
    assert d["complete"] is True and d["details_complete"] is False
    assert d["evidence_check"]["missing_title_details"] == ["title 7: target_audience, reason, differentiation, "
                                                            "structure"]
    assert d["titles"][0]["structure"] == "Problem, three picks, verdict"
    assert [r["status"] for r in d["title_reviews"]] == ["unreviewed"] * 7
    # figures are refused in the new fields too
    bad = _titles(["V1"])
    bad[0]["reason"] = "the top video has 40 views"
    with pytest.raises(W.WorkflowError, match="figure"):
        W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                     report_markdown="See V1.", titles=bad)
    W.review_title(session, sb.id, 2, status="approved", feedback="strong hook")
    r = W.review_title(session, sb.id, 3, published_video_id="ABCDEFGHIJK")
    assert r.status == "used"
    with pytest.raises(W.WorkflowError, match="11-character"):
        W.review_title(session, sb.id, 3, published_video_id="not-an-id")
    with pytest.raises(W.WorkflowError, match="1 to 7"):
        W.review_title(session, sb.id, 8, status="approved")
    reviews = W.brief_dict(sb)["title_reviews"]
    assert reviews[1]["status"] == "approved" and reviews[1]["feedback"] == "strong hook"
    assert reviews[2]["published_video_id"] == "ABCDEFGHIJK"
    from backend.app.mcp_server import TOOL_NAMES
    assert not any("review_title" in n or "title_review" in n for n in TOOL_NAMES)  # owner-only


def test_keyword_lists_clusters_evidence_counts_and_group_isolation(session, client, fake):
    _setup(session, client, fake)
    kl = I.create_keyword_list(session, "Lever scopes", group="firearms-survival", region_code="us")
    with pytest.raises(I.IntelligenceError, match="already exists"):
        I.create_keyword_list(session, "Lever scopes")
    r = I.add_keywords(session, kl.id, ["lever action scope", "Lever Action Scope", "best scope 30-30"],
                       kind="seed", cluster="scopes", search_intent="compare", source="my own idea")
    assert r == {"added": ["lever action scope", "best scope 30-30"], "already_in_list": ["Lever Action Scope"]}
    I.add_keywords(session, kl.id, ["how to zero a lever gun"], kind="question", cluster="setup")
    I.label_keyword(session, kl.name, "best scope 30-30", kind="long_tail")
    I.record_keyword_evidence(session, "lever action scope", source_type="google_trends_relative",
                              observation="Rises in November", group="firearms-survival",
                              source_url="https://trends.google.com/")
    I.record_keyword_evidence(session, "lever action scope", source_type="google_trends_relative",
                              observation="tech group row, must not count", group="technology",
                              source_url="https://trends.google.com/")
    d = I.keyword_list_dict(session, kl)
    assert d["region_code"] == "US" and set(d["clusters"]) == {"scopes", "setup"}
    scope = next(i for i in d["clusters"]["scopes"] if i["phrase"] == "lever action scope")
    assert scope["evidence_by_source"] == {"google_trends_relative": 1}
    assert next(i for i in d["clusters"]["scopes"] if i["phrase"] == "best scope 30-30")["kind"] == "long_tail"
    assert "not search volume" in d["note_on_evidence"]
    tech = I.create_keyword_list(session, "Drones", group="technology")
    with pytest.raises(I.IntelligenceError, match="different research groups"):
        I.compare_keyword_lists(session, kl.id, tech.id)
    other = I.create_keyword_list(session, "Lever 2", group="firearms-survival")
    I.add_keywords(session, other.id, ["lever action scope", "lever sling"])
    c = I.compare_keyword_lists(session, kl.id, other.id)
    assert c["both"] == ["lever action scope"] and c["only_b"] == ["lever sling"]
    assert [k.name for k in I.list_keyword_lists(session, group="technology")] == ["Drones"]
    assert I.remove_keyword(session, kl.id, "how to zero a lever gun") is True


def test_export_v3_round_trip_keeps_history_reviews_lists(session, client, fake):
    w, t = _setup(session, client, fake)
    sb = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                      report_markdown="See V1.", titles=_titles(["V1"]), target_channel=SPZ)
    W.review_title(session, sb.id, 1, status="used", published_video_id="ABCDEFGHIJK", feedback="did well")
    o = _opp(session, t, saved_brief_id=sb.id, **FULL)
    I.set_opportunity_status(session, o.id, "approved")
    kl = I.create_keyword_list(session, "Lever scopes", group="firearms-survival")
    I.add_keywords(session, kl.id, ["lever action scope"], cluster="scopes")
    session.commit()
    doc = export_user_data(session)
    assert doc["version"] == 3 and doc["counts"]["keyword_lists"] == 1
    exp = doc["data"]["opportunities"][0]
    assert exp["content_angle"] == FULL["content_angle"] and exp["saved_brief"]["topic_title"] == "Lever guns"
    assert [h["field"] for h in exp["history"]] == ["created", "status"]
    assert doc["data"]["saved_briefs"][0]["title_reviews"][0]["published_video_id"] == "ABCDEFGHIJK"

    eng, s2 = _fresh()
    from backend.app.services import groups as G
    G.ensure_default_groups(s2)
    s2.commit()
    res = import_user_data(s2, json.loads(json.dumps(doc)), dry_run=False)
    s2.commit()
    from backend.app.models import KeywordList, Opportunity, SavedBrief
    o2 = s2.scalar(select(Opportunity))
    assert o2.content_angle == FULL["content_angle"] and o2.search_intent == "compare"
    assert o2.saved_brief_id == s2.scalar(select(SavedBrief)).id
    assert [e.field for e in s2.scalars(select(OpportunityEvent).order_by(OpportunityEvent.id))] == \
        ["created", "status"]
    tr = s2.scalar(select(SavedTitleReview))
    assert tr.status == "used" and tr.published_video_id == "ABCDEFGHIJK" and tr.feedback == "did well"
    assert [i.phrase for i in s2.scalar(select(KeywordList)).items] == ["lever action scope"]
    # importing the same file again changes nothing
    res2 = import_user_data(s2, json.loads(json.dumps(doc)), dry_run=False)
    s2.commit()
    assert s2.scalar(select(KeywordList)).items.__len__() == 1
    assert len(list(s2.scalars(select(Opportunity)))) == 1
    assert res and res2


def test_migration_e7a9_upgrade_and_downgrade(tmp_path):
    from alembic import command
    from sqlalchemy import create_engine, inspect

    from backend.app.migrate import _config, upgrade_to_head
    db = tmp_path / "m.db"
    url = f"sqlite:///{db}"
    upgrade_to_head(url)
    insp = inspect(create_engine(url))
    assert {"opportunity_events", "saved_title_reviews", "keyword_lists", "keyword_list_items"} <= \
        set(insp.get_table_names())
    assert {"target_audience", "content_gap", "saved_brief_id"} <= {c["name"] for c in insp.get_columns(
        "opportunities")}
    cfg = _config(url)
    command.downgrade(cfg, "d4f6a8c0e2b3")
    insp = inspect(create_engine(url))
    assert "keyword_lists" not in insp.get_table_names()
    assert "content_gap" not in {c["name"] for c in insp.get_columns("opportunities")}
    command.upgrade(cfg, "head")


def test_cli_and_pages_for_milestone1(session, client, fake, capsys, monkeypatch):
    from fastapi.testclient import TestClient

    import backend.app.main as main
    import backend.app.ui as ui
    from backend.app import cli
    from backend.app.main import create_app
    w, t = _setup(session, client, fake)
    session.commit()
    assert cli.main(["research", "opportunity-add", "--title", "MOCK opp", "--group", "firearms-survival",
                     "--evidence", "audience_question:1", "--audience", "new owners", "--intent", "compare",
                     "--gap", "MOCK gap", "--angle", "MOCK angle"]) == 0
    assert "partly supported" in capsys.readouterr().out
    assert cli.main(["research", "opportunity-update", "1", "--angle", "MOCK angle 2", "--note", "why"]) == 0
    assert cli.main(["research", "opportunity-history", "1"]) == 0
    assert "content_angle" in capsys.readouterr().out
    assert cli.main(["research", "kwlist-new", "MOCK list", "--group", "firearms-survival"]) == 0
    assert cli.main(["research", "kwlist-add", "MOCK list", "lever scope", "lever sling", "--cluster", "c1"]) == 0
    capsys.readouterr()
    assert cli.main(["research", "kwlist", "MOCK list"]) == 0
    assert "lever sling" in capsys.readouterr().out
    monkeypatch.setattr(ui, "build_client", lambda *a, **k: client)
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    tc = TestClient(create_app(run_migrations=False))
    tc.post("/ui/privacy/accept")
    assert "MOCK angle 2" in tc.get("/opportunities").text
    hist = tc.get("/opportunities/1").text
    assert "content_angle" in hist and "MOCK angle" in hist
    page = tc.get("/keyword-lists?list=1").text
    assert "lever sling" in page and "not proven demand" in page
    r = tc.post("/ui/keyword-lists/1/add", data={"phrases": "lever rail\nlever rail", "cluster": "c2"},
                follow_redirects=False)
    assert r.status_code == 303 and "Added%201" in r.headers["location"]
