"""Text kept beyond 30 days may not quote YouTube figures: the gaps the 16 Dec gap audit found after the Bug C
fix. MOCKED: fake YouTube client, test database. Each test failed before this change."""
from __future__ import annotations

import pytest

from backend.app.services import intelligence as I
from backend.app.services import research_workflow as W
from backend.app.services.research import ResearchError, add_note
from backend.tests.test_research_workflow import _fp, _setup, _titles


def test_label_first_figures_are_caught():
    assert W.raw_figures("views: 12,000") and W.raw_figures("Subscriber count = 3.4K")
    assert W.raw_figures("12K views")
    assert W.raw_figures("Comments about scopes") == []


def _opp(session):
    return I.create_opportunity(session, title="Budget lever scopes", group="firearms-survival",
                                evidence=[{"kind": "audience_question", "ref": "1"}])


def test_opportunity_notes_and_evidence_dates_refuse_figures(session, client, fake):
    _setup(session, client, fake)
    o = _opp(session)
    with pytest.raises(I.IntelligenceError, match="figures"):
        I.set_opportunity_status(session, o.id, "approved", "their video hit 50K views")
    with pytest.raises(I.IntelligenceError, match="figures"):
        I.update_opportunity(session, o.id, content_angle="Two tiers", note="views: 9000")
    with pytest.raises(I.IntelligenceError, match="figures"):
        I.create_opportunity(session, title="x", group="firearms-survival",
                             evidence=[{"kind": "audience_question", "ref": "1", "date": "Dec 1, 300 likes"}])
    I.set_opportunity_status(session, o.id, "approved", "looks right")
    assert o.owner_note == "looks right"


def test_brief_why_this_channel_notes_and_feedback_refuse_figures(session, client, fake):
    _setup(session, client, fake)
    t = _titles(["V1"])
    t[0]["why_this_channel"] = "Our scope video got 20K views"
    with pytest.raises(W.WorkflowError, match="figure"):
        W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                     report_markdown="r", titles=t)
    sb = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                      report_markdown="r", titles=_titles(["V1"]))
    with pytest.raises(W.WorkflowError, match="figures"):
        W.review_brief(session, sb.id, "used", "idea 3 got 4,000 views")
    with pytest.raises(W.WorkflowError, match="figures"):
        W.review_title(session, sb.id, 1, status="used", feedback="likes: 300")


def test_claude_notes_and_audience_problems_refuse_figures(session, client, fake):
    w, t = _setup(session, client, fake)
    with pytest.raises(ResearchError, match="figures"):
        add_note(session, "This channel has 12K subscribers", created_by="mcp")
    with pytest.raises((ResearchError, W.WorkflowError), match="figures"):
        W.record_audience_problem(session, t.id, "Video with 40K views asks which scope fits")
    # the owner's own observation stays his to write
    add_note(session, "Saw 12K subscribers on their page today", created_by="user")


def test_import_skips_briefs_and_opportunities_with_figures_in_notes(session, client, fake):
    from sqlalchemy import select

    from backend.app.models import Opportunity, SavedBrief
    from backend.app.services.user_data import export_user_data, import_user_data
    _setup(session, client, fake)
    session.commit()
    d = export_user_data(session)
    d["data"]["saved_briefs"] = [{"topic_title": "Lever guns", "group": "firearms-survival", "status": "used",
                                  "report_markdown": "r", "titles": [], "evidence": {},
                                  "owner_note": "idea 2 got 9K views", "created_at": "2026-12-16T09:00:00Z"}]
    d["data"]["opportunities"] = [{"title": "Noted", "group": "firearms-survival", "status": "approved",
                                   "evidence": [{"kind": "video", "ref": "NNNNNNNNNN1"}],
                                   "history": [{"field": "status", "note": "views: 5000"}],
                                   "created_at": "2026-12-16T09:00:00Z"}]
    rep = import_user_data(session, d)
    assert session.scalars(select(SavedBrief)).all() == []
    assert session.scalars(select(Opportunity)).all() == []
    assert sum("figures" in w for w in rep.warnings) == 2
