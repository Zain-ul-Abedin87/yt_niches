"""Profiles, classification, relationships, notes, reports, seeding and the daily run."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from backend.app.models import Channel, Report
from backend.app.services.channels import ChannelIdentityMismatch, add_external_channel, add_owned_channel
from backend.app.services.discovery import add_query, run_discovery
from backend.app.services.reports import build_report
from backend.app.services.research import (
    ResearchError, add_note, add_relationship, classify_channel, create_topic, review_channel, upsert_profile,
)

OWN = "UC" + "o" * 22
OTHER = "UC" + "x" * 22
FUT_ID = "UCz_Myes574ihap2wmMDd45Q"


def _iso(days_ago):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _owned_and_other(session, client, fake):
    fake.add_channel(OWN, "mine")
    fake.add_channel(OTHER, "rival")
    own, _ = add_owned_channel(session, client, "@mine")
    other, _ = add_external_channel(session, client, "@rival", track=False)
    session.commit()
    return own, other


def test_owned_channel_identity_is_verified(session, client, fake):
    fake.add_channel(OWN, "mine")
    with pytest.raises(ChannelIdentityMismatch):
        add_owned_channel(session, client, "@mine", expected_channel_id="UC" + "z" * 22)
    assert session.scalar(select(func.count()).select_from(Channel)) == 0  # nothing stored
    ch, _ = add_owned_channel(session, client, "@mine", expected_channel_id=OWN)
    assert ch.classification == "owned"


def test_classification_is_user_set_and_owned_is_protected(session, client, fake):
    own, other = _owned_and_other(session, client, fake)
    assert other.classification == "unclassified"
    with pytest.raises(ResearchError):
        classify_channel(session, other.id, "owned")
    with pytest.raises(ResearchError):
        classify_channel(session, own.id, "direct_competitor")
    with pytest.raises(ResearchError):
        classify_channel(session, other.id, "best_channel")
    classify_channel(session, other.id, "direct_competitor")
    assert other.classification == "direct_competitor"
    with pytest.raises(ValueError):  # an owned channel can't be re-added as a competitor
        add_external_channel(session, client, "@mine", classification="direct_competitor")


def test_review_actions(session, client, fake):
    own, other = _owned_and_other(session, client, fake)
    review_channel(session, other.id, "track")
    assert other.tracking_status == "tracked" and other.is_enabled
    review_channel(session, other.id, "ignore")
    assert other.tracking_status == "ignored" and not other.is_enabled
    with pytest.raises(ResearchError):
        review_channel(session, own.id, "ignore")


def test_profiles_relationships_and_notes(session, client, fake):
    own, other = _owned_and_other(session, client, fake)
    prof = upsert_profile(session, own.id, content_pillars="history, gear", title_guidelines="specific")
    assert prof.content_pillars == "history, gear"
    upsert_profile(session, own.id, title_guidelines="  ")  # blank clears
    assert prof.title_guidelines is None and prof.content_pillars == "history, gear"
    with pytest.raises(ResearchError):
        upsert_profile(session, own.id, subscriber_estimate="1M")
    rel = add_relationship(session, own.id, other.id, "niche_competitor", "same topics")
    assert add_relationship(session, own.id, other.id, "niche_competitor").id == rel.id  # no duplicate
    with pytest.raises(ResearchError):
        add_relationship(session, other.id, own.id, "niche_competitor")  # first must be owned
    with pytest.raises(ResearchError):
        add_note(session, "claim", kind="fact")  # facts need a source
    n = add_note(session, "ATF page says X", kind="fact", source_url="https://www.atf.gov/")
    assert n.kind == "fact" and n.created_by == "user"
    with pytest.raises(ResearchError):
        add_note(session, "x", subject_type="channel")  # needs subject_id


def test_topic_brief_keeps_sections_apart(session, client, fake):
    fake.add_channel(OTHER, "rival")
    fake.add_video(OTHER, "VVVVVVVVVV1", 900, _iso(4))
    fake.search_results["bug out bag list"] = ["VVVVVVVVVV1"]
    topic = create_topic(session, "Bug out bag", niche="survival", query_text="bug out bag list")
    session.commit()
    assert topic.query.query_text == "bug out bag list" and topic.query.created_by == "user"
    run_discovery(session, client, query_ids=[topic.query_id])
    add_note(session, "Ready.gov kit list", subject_type="topic", subject_id=topic.id, kind="fact",
             source_url="https://www.ready.gov/kit")
    add_note(session, "Most top results are list videos", subject_type="topic", subject_id=topic.id, kind="observation")
    add_note(session, "A budget angle may be underserved", subject_type="topic", subject_id=topic.id, kind="hypothesis")
    r = build_report(session, "topic", topic.id)
    body = r.body_markdown
    order = ["## Verified facts", "## Directly observed data", "## Research observations", "## Hypotheses",
             "## Recommendations", "## Open questions", "## Missing evidence"]
    assert all(h in body for h in order)
    assert [body.index(h) for h in order] == sorted(body.index(h) for h in order)
    facts = body[body.index("## Verified facts"):body.index("## Directly observed data")]
    hyp = body[body.index("## Hypotheses"):body.index("## Recommendations")]
    assert "Ready.gov kit list" in facts and "budget angle" in hyp and "budget angle" not in facts
    assert "views 900 (collected" in body and "Search volume" in body
    assert "VVVVVVVVVV1" in body
    # second brief marks nothing new and links to the previous one
    r2 = build_report(session, "topic", topic.id)
    assert f"previous report (#{r.id}" in r2.body_markdown


def test_emerging_report_and_changes_since_previous(session, client, fake):
    fake.add_channel(OTHER, "rival")
    fake.add_video(OTHER, "VVVVVVVVVV1", 900, _iso(4))
    fake.search_results["q1"] = ["VVVVVVVVVV1"]
    q, _ = add_query(session, "q1", niche="firearms")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    r1 = build_report(session, "emerging_discovery")
    assert "Channel rival" in r1.body_markdown and "First report" in r1.body_markdown
    assert "not yet sufficient to confirm growth" in r1.body_markdown
    r2 = build_report(session, "emerging_discovery")
    assert "Channel rival" not in r2.body_markdown.split("## Missing evidence")[0].split("## Newly discovered channels")[1]
    assert "- None." in r2.body_markdown


def test_reports_have_no_derived_numbers(session, client, fake):
    own, other = _owned_and_other(session, client, fake)
    classify_channel(session, other.id, "direct_competitor")
    for t in ("daily_research", "weekly_competitor", "quota"):
        body = build_report(session, t).body_markdown.split("## Missing evidence")[0].lower()
        for banned in ("average", "per day", "/day", "growth", "%", "score", "rank"):
            assert banned not in body, (t, banned)


def test_retention_purges_api_data_but_keeps_user_notes(session, client, fake):
    from backend.app.models import Alert, DiscoveryHit, ResearchNote
    from backend.app.services.collection import enforce_retention
    fake.add_channel(OTHER, "rival")
    fake.add_video(OTHER, "VVVVVVVVVV1", 900, _iso(4))
    fake.search_results["q1"] = ["VVVVVVVVVV1"]
    q, _ = add_query(session, "q1")
    session.commit()
    run_discovery(session, client, query_ids=[q.id])
    build_report(session, "emerging_discovery")
    add_note(session, "keep me")
    old = datetime.now(timezone.utc) - timedelta(days=31)
    for m, col in ((DiscoveryHit, "observed_at"), (Alert, "created_at"), (Report, "created_at"),
                   (ResearchNote, "created_at")):
        for row in session.scalars(select(m)):
            setattr(row, col, old)
    session.commit()
    out = enforce_retention(session, 30)
    assert out["discovery_hits_deleted"] == 1 and out["alerts_deleted"] == 1 and out["reports_deleted"] == 1
    assert session.scalar(select(func.count()).select_from(ResearchNote)) == 1


def test_seed_profiles_verifies_ids(session, client, fake, tmp_path):
    from backend.app.models import ChannelProfile
    from backend.app.services.profiles import load_profiles, seed_profiles
    real = load_profiles()
    assert [c["key"] for c in real["channels"]] == ["survivalpulsezone", "thesurvivallegacy", "futurestech"]
    assert all(c["classification"] == "owned" and c["expected_channel_id"] for c in real["channels"])
    assert {c["key"]: c["niche"] for c in real["channels"]} == {
        "survivalpulsezone": "firearms-survival", "thesurvivallegacy": "firearms-survival", "futurestech": "technology"}
    fake.add_channel("UC3mTsRpmU2NX3nlN2x1ojSA", "SurvivalPulseZone")
    fake.add_channel("UC" + "q" * 22, "TheSurvivalLegacy")  # wrong ID on purpose
    fake.add_channel(FUT_ID, "futurestech")
    r = seed_profiles(session, client)
    st = {o.key: o for o in r.outcomes}
    assert st["survivalpulsezone"].status == "added"
    assert st["thesurvivallegacy"].status == "mismatch" and not r.ok
    assert st["futurestech"].status == "added" and st["futurestech"].detail == ""
    fut = session.scalar(select(Channel).where(Channel.youtube_channel_id == FUT_ID))
    assert fut.is_owned and fut.classification == "owned" and fut.niche_label == "technology"
    spz = session.scalar(select(Channel).where(Channel.youtube_channel_id == "UC3mTsRpmU2NX3nlN2x1ojSA"))
    assert spz.is_owned and spz.niche_label == "firearms-survival" and spz.target_markets == "US"
    assert session.get(ChannelProfile, spz.id).content_pillars.startswith("DRAFT")
    assert session.scalar(select(Channel).where(Channel.youtube_channel_id == "UC" + "q" * 22)) is None
    from backend.app.models import DiscoveryQuery
    assert session.scalar(select(func.count()).select_from(DiscoveryQuery)) == 0  # no queries seeded


def test_seed_profiles_rerun_keeps_owner_edits(session, client, fake):
    from backend.app.models import ChannelProfile
    from backend.app.services.profiles import seed_profiles
    fake.add_channel("UC3mTsRpmU2NX3nlN2x1ojSA", "SurvivalPulseZone")
    fake.add_channel("UCjEnj2fYaflPDtcA5ZY-Rew", "TheSurvivalLegacy")
    fake.add_channel(FUT_ID, "futurestech")
    assert seed_profiles(session, client).ok
    spz = session.scalar(select(Channel).where(Channel.youtube_channel_id == "UC3mTsRpmU2NX3nlN2x1ojSA"))
    fut = session.scalar(select(Channel).where(Channel.youtube_channel_id == FUT_ID))
    prof = session.get(ChannelProfile, spz.id)
    prof.content_pillars = "My own pillars"
    prof.target_audience = None  # cleared by the owner: a re-run may fill it again
    spz.niche_label, spz.target_markets = "guns", "US,CA"
    fut.niche_label = "tech reviews"
    session.commit()
    assert seed_profiles(session, client).ok
    session.expire_all()
    prof = session.get(ChannelProfile, spz.id)
    assert prof.content_pillars == "My own pillars"
    assert prof.target_audience.startswith("DRAFT")
    spz = session.get(Channel, spz.id)
    assert (spz.niche_label, spz.target_markets) == ("guns", "US,CA")
    fut = session.get(Channel, fut.id)
    assert fut.is_owned and fut.niche_label == "tech reviews"  # owner's label kept


def test_daily_run_steps_and_reports(session, client, fake):
    from backend.app.config import get_settings
    from backend.app.services.automation import run_daily
    fake.add_channel(OTHER, "rival")
    fake.add_video(OTHER, "VVVVVVVVVV1", 900, _iso(4))
    fake.search_results["q1"] = ["VVVVVVVVVV1"]
    add_query(session, "q1", schedule="daily")
    session.commit()
    out = run_daily(session, client, get_settings(), weekly_report=True)
    assert out["status"] == "succeeded", json.dumps(out, default=str)
    types = {r["type"] for r in out["reports"]}
    assert types == {"daily_research", "emerging_discovery", "weekly_competitor", "quota"}
    assert "no e-mail or push" in out["notifications"]
    assert out["steps"]["compact"] == {"status": "succeeded"}
    out2 = run_daily(session, client, get_settings())
    assert out2["steps"]["discover"]["note"] == "no scheduled queries due"
