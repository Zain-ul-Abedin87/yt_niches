"""P3: the research-to-recommendation path, end to end, on MOCKED YouTube data.

research workflow -> research brief -> saved titles that each answer a named audience problem and cite other
support -> checks that never call an ID match or a shared word "verified" -> an incomplete report when the
evidence is thin. No live API, no browser."""
from __future__ import annotations

import pytest

from backend.app.services import intelligence as I
from backend.app.services import research_workflow as W
from backend.app.services.research_brief import build_research_brief
from backend.tests.test_research_workflow import _setup, tc  # noqa: F401  (tc is the page-test fixture)

G, TOPIC = "firearms-survival", "Lever guns"


def _t(i, prob, ids, title=None):
    return {"title": title or f"Idea {i}: which scope suits a lever action rifle",
            "hook": f"Hook {i}: a lever gun scope that fits", "angle": f"Angle {i}: scope fit for lever action",
            "why_this_channel": "Survival Pulse Zone covers lever guns", "audience_problem_id": prob,
            "evidence_ids": ids}


def _fp(session):
    return build_research_brief(session, G, TOPIC)["evidence_fingerprint"]


def test_research_to_recommendation_end_to_end(session, client, fake):
    w, t = _setup(session, client, fake)

    # 1. The workflow, scoped to one group, says what is missing before a brief is worth writing.
    r = I.research_workflow(session, "lever action", group=G)
    assert r["scope"] == G and r["needs_owned_channel"] is False
    assert any("audience problem" in m for m in r["missing_evidence"])
    assert all(c["youtube_channel_id"] != w["fut"].youtube_channel_id for c in r["competitors"])

    # 2. The owner records a problem; the workflow now treats it as manual research.
    W.record_audience_problem(session, t.id, "Viewers can't tell which scope suits a lever gun",
                              match_words="lever action")
    session.commit()
    r = I.research_workflow(session, "lever action", group=G)
    assert r["audience_problems"] and r["audience_problems"][0]["provenance"].startswith("manual")

    # 3. The brief carries the problem (A1) and a viewer question (Q1) as answerable items.
    b = build_research_brief(session, G, TOPIC)
    assert b["audience_problems"] and b["audience_questions"]

    # 4. Seven titles, each tied to a problem and to other support, save as a complete draft.
    titles = [_t(i, "A1" if i % 2 else "Q1", ["V1", "P1"]) for i in range(1, 8)]
    sb = W.save_brief(session, G, TOPIC, report_markdown="Report citing V1, P1, A1 and Q1.", titles=titles,
                      evidence_fingerprint=b["evidence_fingerprint"], target_channel="survivalpulsezone")
    d = W.brief_dict(sb)
    assert d["complete"] is True and len(d["titles"]) == 7
    for x in d["titles"]:
        assert x["audience_problem_id"] in {"A1", "Q1"} and x["audience_problem_id"] in x["evidence_ids"]
        sc = x["support_check"]
        assert sc["factually_verified"] is False and "not fact-checked" in sc["note"]
        assert sc["ids_sharing_words"]  # words overlap here, and it is still not called verified
    assert d["evidence_check"]["factually_verified"] is False


def test_each_title_must_answer_a_problem_and_carry_other_support(session, client, fake):
    _, t = _setup(session, client, fake)
    W.record_audience_problem(session, t.id, "Viewers can't tell which scope suits a lever gun",
                              match_words="lever action")
    session.commit()
    ok = [_t(i, "A1", ["V1"]) for i in range(1, 8)]

    no_problem = [dict(x) for x in ok]
    no_problem[2].pop("audience_problem_id")
    with pytest.raises(W.WorkflowError, match="title 3 names no audience problem"):
        W.save_brief(session, G, TOPIC, report_markdown="r", titles=no_problem, evidence_fingerprint=_fp(session))

    # A valid evidence ID that isn't a problem or question can't stand in for one.
    wrong_kind = [dict(x) for x in ok]
    wrong_kind[0]["audience_problem_id"] = "V1"
    with pytest.raises(W.WorkflowError, match="not an audience problem"):
        W.save_brief(session, G, TOPIC, report_markdown="r", titles=wrong_kind, evidence_fingerprint=_fp(session))

    missing = [dict(x) for x in ok]
    missing[0]["audience_problem_id"] = "A9"
    with pytest.raises(W.WorkflowError, match="not an audience problem"):
        W.save_brief(session, G, TOPIC, report_markdown="r", titles=missing, evidence_fingerprint=_fp(session))

    only_problem = [dict(x) for x in ok]
    only_problem[0]["evidence_ids"] = ["A1"]
    with pytest.raises(W.WorkflowError, match="cites only its audience problem A1"):
        W.save_brief(session, G, TOPIC, report_markdown="r", titles=only_problem, evidence_fingerprint=_fp(session))


def test_valid_ids_with_no_shared_words_are_saved_with_a_warning_never_as_verified(session, client, fake):
    _, t = _setup(session, client, fake)
    W.record_audience_problem(session, t.id, "Viewers can't tell which scope suits a lever gun",
                              match_words="lever action")
    session.commit()
    titles = [_t(i, "A1", ["V1"]) for i in range(1, 8)]
    titles[0] = {"title": "Why kayaks flip in cold water", "hook": "Cold water, fast", "angle": "Boating safety",
                 "audience_problem_id": "A1", "evidence_ids": ["V1"]}
    sb = W.save_brief(session, G, TOPIC, report_markdown="r", titles=titles, evidence_fingerprint=_fp(session))
    d = W.brief_dict(sb)
    first = d["titles"][0]
    assert first["support_check"]["ids_exist_in_brief"] is True
    assert first["support_check"]["ids_sharing_words"] == [] and first["support_check"]["factually_verified"] is False
    warns = d["evidence_check"]["warnings"]
    assert any("title 1" in w and "A1" in w for w in warns)


def test_incomplete_report_when_evidence_is_insufficient(session, client, fake):
    _setup(session, client, fake)
    # No problem recorded and questions off: the brief has nothing a title could answer.
    b = build_research_brief(session, G, TOPIC, questions_enabled=False)
    assert not any(k.startswith(("A", "Q")) for k in W._evidence_index(b))
    with pytest.raises(W.WorkflowError, match="exactly 7"):
        W.save_brief(session, G, TOPIC, report_markdown="r", titles=[], questions_enabled=False,
                     evidence_fingerprint=b["evidence_fingerprint"])
    sb = W.save_brief(session, G, TOPIC, report_markdown="Not enough evidence yet: record audience problems first.",
                      titles=[], questions_enabled=False, evidence_fingerprint=b["evidence_fingerprint"],
                      insufficient_evidence_reason="No audience problem or viewer question is recorded yet.")
    d = W.brief_dict(sb)
    assert d["complete"] is False and d["titles"] == []
    assert "No audience problem" in d["insufficient_evidence_reason"]


def test_saved_brief_page_says_ids_are_not_fact_checks(session, client, fake, tc):
    _, t = _setup(session, client, fake)
    W.record_audience_problem(session, t.id, "Viewers can't tell which scope suits a lever gun",
                              match_words="lever action")
    session.commit()
    sb = W.save_brief(session, G, TOPIC, report_markdown="r", titles=[_t(i, "A1", ["V1"]) for i in range(1, 8)],
                      evidence_fingerprint=_fp(session))
    session.commit()
    page = tc.get(f"/briefs/{sb.id}").text
    assert "not fact-checking" in page and "Answers: A1" in page
