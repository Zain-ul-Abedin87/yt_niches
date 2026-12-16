"""Independent audit findings (16 Dec 2026): one regression test per finding.

Each test was written first and run against 6afbfe8 to reproduce the finding; the result is recorded in
docs/AUDIT_FINDINGS_2026-12-16.md. All data here is mocked (fake YouTube client, in-memory database).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from backend.app.models import DiscoveryQuery, OwnChannelAuthorization, SavedBrief, Video, VideoSnapshot
from backend.app.services import research_workflow as W
from backend.app.services.collection import enforce_retention
from backend.app.services.compare import CompareError, compare_channels
from backend.app.services.discovery import add_query, run_discovery
from backend.app.services.providers import providers_status
from backend.app.services.research_brief import build_research_brief
from backend.tests.test_groups_phase2 import FUT, SPZ, TSL, _iso
from backend.tests.test_research_workflow import _setup


def _titles(ids, n=7, prob="Q1"):
    return [{"title": f"Idea {i}: choosing a lever gun scope on a budget", "hook": f"Hook {i}, own words",
             "angle": f"Angle {i}: scope fit for lever guns", "audience_problem_id": prob, "evidence_ids": ids} for i in range(1, n + 1)]


# 1. Group isolation at the service layer --------------------------------------------------------------
def test_compare_channels_refuses_two_groups_in_the_service(session, client, fake):
    w, _ = _setup(session, client, fake)
    with pytest.raises(CompareError, match="different research groups"):
        compare_channels(session, [w["gun"].id, w["tech"].id])


def test_compare_queries_refuses_searches_of_two_groups(session, client, fake):
    from backend.app.services.markets import InvalidQuery, compare_queries
    _setup(session, client, fake)
    q1, _ = add_query(session, "lever action scope", group="firearms-survival")
    q2, _ = add_query(session, "budget drone review", group="technology")
    session.commit()
    with pytest.raises(InvalidQuery, match="different research groups"):
        compare_queries(session, [q1.id, q2.id])


def test_compare_same_group_still_works(session, client, fake):
    w, _ = _setup(session, client, fake)
    cols = compare_channels(session, [w["gun"].id, w["spz"].id])
    assert [c.channel.id for c in cols] == [w["gun"].id, w["spz"].id]


# 2. DPAPI failure must not fall back to plain text ------------------------------------------------------
def test_dpapi_failure_refuses_to_write_plaintext(tmp_path):
    from backend.app.services.own_analytics.token_store import TokenProtectionError, TokenStore

    def broken(_):
        raise OSError("DPAPI protect failed (error 5)")
    store = TokenStore(tmp_path, protect=broken, unprotect=lambda b: b)
    with pytest.raises(TokenProtectionError):
        store.save(SPZ, {"refresh_token": "secret-refresh", "token": "secret-access"})
    leftovers = list(tmp_path.iterdir())
    assert not leftovers or all("secret" not in p.read_text() for p in leftovers if p.is_file())
    assert not (tmp_path / f"{SPZ}.json").exists()


def test_windows_without_dpapi_refuses_plaintext(tmp_path, monkeypatch):
    from backend.app.services.own_analytics import token_store as T
    monkeypatch.setattr(T.sys, "platform", "win32")
    store = T.TokenStore(tmp_path, use_dpapi=False)
    with pytest.raises(T.TokenProtectionError):
        store.save(SPZ, {"refresh_token": "secret-refresh"})
    assert not (tmp_path / f"{SPZ}.json").exists()


# 3. Provider status: configured flag is not authorization ----------------------------------------------
def test_own_analytics_flag_on_without_authorization_is_not_connected(session):
    st = SimpleNamespace(own_analytics_enabled=True, youtube_api_key="k")
    own = {p["key"]: p for p in providers_status(st, session)["items"]}["youtube_analytics_own"]
    assert own["access"] != "connected"
    assert own["enabled"] is True and own["authorized_channels"] == 0


def test_own_analytics_authorized_counts_only_verified_channels(session):
    now = datetime.now(timezone.utc)
    session.add(OwnChannelAuthorization(youtube_channel_id=SPZ, status="authorized", last_verified_at=now))
    session.add(OwnChannelAuthorization(youtube_channel_id=TSL, status="revoked"))
    session.commit()
    st = SimpleNamespace(own_analytics_enabled=True, youtube_api_key="k")
    own = {p["key"]: p for p in providers_status(st, session)["items"]}["youtube_analytics_own"]
    assert own["authorized_channels"] == 1 and own["access"] == "authorized_partly"
    st_off = SimpleNamespace(own_analytics_enabled=False, youtube_api_key="k")
    own_off = {p["key"]: p for p in providers_status(st_off, session)["items"]}["youtube_analytics_own"]
    assert own_off["access"] == "off_by_flag" and own_off["enabled"] is False


def test_data_api_key_set_is_not_proof_of_connectivity(session):
    st = SimpleNamespace(own_analytics_enabled=False, youtube_api_key="k")
    yt = {p["key"]: p for p in providers_status(st, session)["items"]}["youtube_data_api"]
    assert yt["access"] == "configured_not_verified" and yt["last_successful_call"] is None


# 4. Evidence IDs must not silently move between reading and saving a brief -----------------------------
def _reorder_results(session, client, fake):
    fake.add_channel("UC" + "x" * 22, "newcomer")
    fake.add_video("UC" + "x" * 22, "XXXXXXXXXX1", 99, _iso(1))
    fake.search_results["lever action"] = ["XXXXXXXXXX1", "NNNNNNNNNN1"]
    qid = session.scalar(select(DiscoveryQuery.id).where(DiscoveryQuery.query_text == "lever action"))
    run_discovery(session, client, query_ids=[qid], force=True)
    session.commit()


def test_saving_with_an_old_fingerprint_is_refused(session, client, fake):
    _setup(session, client, fake)
    first = build_research_brief(session, "firearms-survival", "lever guns")
    assert first["videos"][0]["youtube_video_id"] == "NNNNNNNNNN1"
    _reorder_results(session, client, fake)
    now = build_research_brief(session, "firearms-survival", "lever guns")
    assert now["videos"][0]["youtube_video_id"] == "XXXXXXXXXX1"  # V1 now means another video
    assert now["evidence_fingerprint"] != first["evidence_fingerprint"]
    with pytest.raises(W.WorkflowError, match="changed since"):
        W.save_brief(session, "firearms-survival", "lever guns", report_markdown="Report citing V1.",
                     titles=_titles(["V1"]), evidence_fingerprint=first["evidence_fingerprint"])


def test_saving_needs_a_fingerprint(session, client, fake):
    _setup(session, client, fake)
    with pytest.raises(W.WorkflowError, match="fingerprint"):
        W.save_brief(session, "firearms-survival", "lever guns", report_markdown="r", titles=_titles(["V1"]))


def test_saved_evidence_keeps_the_video_it_meant(session, client, fake):
    _setup(session, client, fake)
    b = build_research_brief(session, "firearms-survival", "lever guns")
    sb = W.save_brief(session, "firearms-survival", "lever guns", report_markdown="See V1 and A-less notes.",
                      titles=_titles(["V1"]), evidence_fingerprint=b["evidence_fingerprint"])
    ev = json.loads(sb.evidence_json)
    assert ev["V1"]["source_url"].endswith("NNNNNNNNNN1") and ev["V1"]["key"]


# 5. Evidence validation: unsupported, stale, weak links, insufficient evidence -------------------------
def test_title_citing_only_a_search_definition_is_unsupported(session, client, fake):
    _setup(session, client, fake)
    b = build_research_brief(session, "firearms-survival", "lever guns")
    with pytest.raises(W.WorkflowError, match="supporting"):
        W.save_brief(session, "firearms-survival", "lever guns", report_markdown="r",
                     titles=_titles(["S1"]), evidence_fingerprint=b["evidence_fingerprint"])


def test_stale_evidence_is_refused(session, client, fake):
    _setup(session, client, fake)
    old = datetime.now(timezone.utc) - timedelta(days=31)
    for vs in session.scalars(select(VideoSnapshot)):
        vs.collected_at = old
    session.commit()
    b = build_research_brief(session, "firearms-survival", "lever guns")
    v1 = b["videos"][0]
    assert v1["collected_at"].startswith(old.strftime("%Y-%m-%d"))
    with pytest.raises(W.WorkflowError, match="older than"):
        W.save_brief(session, "firearms-survival", "lever guns", report_markdown="r",
                     titles=_titles(["V1"]), evidence_fingerprint=b["evidence_fingerprint"])


def test_weak_links_are_recorded_as_warnings(session, client, fake):
    _setup(session, client, fake)
    b = build_research_brief(session, "firearms-survival", "lever guns")
    t = _titles(["V1"])
    t[0] = {"title": "Why kayaks flip in cold water", "hook": "Cold water, fast", "angle": "Boating safety",
            "audience_problem_id": "Q1", "evidence_ids": ["V1"]}
    sb = W.save_brief(session, "firearms-survival", "lever guns", report_markdown="r", titles=t,
                      evidence_fingerprint=b["evidence_fingerprint"])
    warnings = W.brief_dict(sb)["evidence_check"]["warnings"]
    assert any("title 1" in w and "V1" in w for w in warnings)


def test_fewer_than_seven_titles_need_a_stated_reason(session, client, fake):
    _setup(session, client, fake)
    b = build_research_brief(session, "firearms-survival", "lever guns")
    with pytest.raises(W.WorkflowError, match="exactly 7|reason"):
        W.save_brief(session, "firearms-survival", "lever guns", report_markdown="r",
                     titles=_titles(["V1"], n=3), evidence_fingerprint=b["evidence_fingerprint"])
    sb = W.save_brief(session, "firearms-survival", "lever guns", report_markdown="r",
                      titles=_titles(["V1"], n=3), evidence_fingerprint=b["evidence_fingerprint"],
                      insufficient_evidence_reason="Only one stored video supports this topic so far.")
    d = W.brief_dict(sb)
    assert len(d["titles"]) == 3 and d["complete"] is False and "one stored video" in d["insufficient_evidence_reason"]


# 6. Retention of saved briefs and reports --------------------------------------------------------------
def test_report_quoting_raw_figures_is_refused(session, client, fake):
    _setup(session, client, fake)
    b = build_research_brief(session, "firearms-survival", "lever guns")
    with pytest.raises(W.WorkflowError, match="figure"):
        W.save_brief(session, "firearms-survival", "lever guns",
                     report_markdown="V1 got 40 views in two days and the channel has 1,230 subscribers.",
                     titles=_titles(["V1"]), evidence_fingerprint=b["evidence_fingerprint"])


def test_retention_marks_old_saved_brief_evidence_expired(session, client, fake):
    _setup(session, client, fake)
    b = build_research_brief(session, "firearms-survival", "lever guns")
    sb = W.save_brief(session, "firearms-survival", "lever guns", report_markdown="See V1.",
                      titles=_titles(["V1"]), evidence_fingerprint=b["evidence_fingerprint"])
    sb.created_at = datetime.now(timezone.utc) - timedelta(days=31)
    session.commit()
    out = enforce_retention(session, 30)
    assert out["saved_brief_evidence_expired"] == 1
    ev = json.loads(session.get(SavedBrief, sb.id).evidence_json)
    assert all(set(v) <= {"section", "source_url", "expired"} for v in ev.values())
    assert W.brief_dict(session.get(SavedBrief, sb.id))["evidence_check"]["expired"] is True


# 1c. Found during this audit: market comparison merged one search text across groups -------------------
def test_compare_markets_refuses_runs_from_two_groups(session, client, fake):
    from backend.app.services.discovery import InvalidQuery
    from backend.app.services.markets import compare_markets
    _setup(session, client, fake)
    add_query(session, "lever action", region_code="GB", group="technology")
    session.commit()
    with pytest.raises(InvalidQuery, match="different research groups"):
        compare_markets(session, "lever action", "en")
    cmp = compare_markets(session, "lever action", "en", group="firearms-survival")
    assert {r.market for r in cmp.markets} == {"US"}


# 2b. A grant that can't be stored safely is revoked, not left behind -------------------------------------
def test_authorize_revokes_when_the_token_cannot_be_protected(monkeypatch):
    from backend.app.services.own_analytics import service as OA
    from backend.app.services.own_analytics.token_store import TokenProtectionError
    revoked = []

    class Store:
        def save(self, *a):
            raise TokenProtectionError("Encrypting the token failed; nothing was written.")
    monkeypatch.setattr(OA.O, "revoke", lambda http, rt: revoked.append(rt))
    with pytest.raises(OA.OwnAnalyticsError, match="revoked"):
        try:
            OA.deps_store_save_or_revoke(SimpleNamespace(http=None, store=Store()), SPZ, {"refresh_token": "r"})
        except AttributeError:
            pytest.fail("helper missing")
    assert revoked == ["r"]
