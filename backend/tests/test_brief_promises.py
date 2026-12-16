"""Saved briefs may not promise views, virality, money or monetization (the original prompt: "Do not promise
virality"), and the saved brief records which of the ten report sections it leaves out. MOCKED: fake YouTube
client, test database. Each test failed before this change."""
from __future__ import annotations

import pytest

from backend.app.services import research_workflow as W
from backend.app.services.research_brief import REPORT_SECTIONS
from backend.tests.test_research_workflow import _fp, _setup, _titles


@pytest.mark.parametrize("text", [
    "This video will go viral.",
    "A guaranteed hit with lever gun owners.",
    "Guaranteed views from this angle.",
    "This will definitely get thousands of views.",
    "The channel will get monetized with this series.",
    "This will make money fast.",
    "A sure-fire viral idea.",
])
def test_promises_are_found(text):
    assert W.promises(text), text


@pytest.mark.parametrize("text", [
    "Nothing here is guaranteed to perform.",
    "There is no guarantee this will go viral.",
    "Views are not guaranteed.",
    "Compare how viewers react to the hook.",
    "The guide covers viral misinformation about scopes.",
    "We can't promise it will get views.",
])
def test_honest_caveats_are_not_promises(text):
    assert W.promises(text) == [], text


def test_save_brief_refuses_promises_in_report_and_titles(session, client, fake):
    _setup(session, client, fake)
    with pytest.raises(W.WorkflowError, match="promise"):
        W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                     report_markdown="This idea will go viral. See V1.", titles=_titles(["V1"]))
    t = _titles(["V1"])
    t[0]["hook"] = "Guaranteed views for anyone who tries this"
    with pytest.raises(W.WorkflowError, match="promise"):
        W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                     report_markdown="See V1.", titles=t)
    sb = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                      report_markdown="See V1. Results are not guaranteed.", titles=_titles(["V1"]))
    assert sb.id


def test_saved_brief_lists_missing_report_sections(session, client, fake):
    _setup(session, client, fake)
    sb = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                      report_markdown="## Research summary\nSee V1.", titles=_titles(["V1"]))
    d = W.brief_dict(sb)
    assert d["evidence_check"]["missing_report_sections"] == list(REPORT_SECTIONS[1:])
    assert d["sections_complete"] is False
    full = "\n".join(f"## {s}\nSee V1." for s in REPORT_SECTIONS)
    sb2 = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                       report_markdown=full, titles=_titles(["V1"]))
    d2 = W.brief_dict(sb2)
    assert d2["evidence_check"]["missing_report_sections"] == []
    assert d2["sections_complete"] is True


def test_brief_page_shows_missing_sections(session, client, fake, monkeypatch):
    from backend.tests.test_opportunity_evidence import _tc
    _setup(session, client, fake)
    sb = W.save_brief(session, "firearms-survival", "Lever guns", evidence_fingerprint=_fp(session),
                      report_markdown="See V1.", titles=_titles(["V1"]))
    session.commit()
    html = _tc(client, monkeypatch).get(f"/briefs/{sb.id}").text
    assert "Report sections missing" in html and "Market context" in html
