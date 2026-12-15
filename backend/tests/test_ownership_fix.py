"""Phase 1 (2026-12-15): FuturesTech is owned (technology), both survival channels share the
firearms-survival niche, and an owned channel can never be the other side of a relationship."""
import pytest
from sqlalchemy import func, select

from backend.app.models import Channel, ChannelProfile, ChannelRelationship, Niche
from backend.app.services.channels import add_external_channel, add_owned_channel
from backend.app.services.ownership_fix import apply_ownership_fix, format_plan, plan_ownership_fix
from backend.app.services.research import ResearchError, add_relationship, upsert_profile
from backend.app.services.user_data import export_user_data, import_user_data

SPZ, TSL, FUT = "UC3mTsRpmU2NX3nlN2x1ojSA", "UCjEnj2fYaflPDtcA5ZY-Rew", "UCz_Myes574ihap2wmMDd45Q"
RIVAL = "UC" + "r" * 22


def _old_seed(session, client, fake):
    """The database as the pre-2026-12-15 seed left it."""
    fake.add_channel(SPZ, "survivalpulsezone")
    fake.add_channel(TSL, "thesurvivallegacy")
    fake.add_channel(FUT, "futurestech")
    spz, _ = add_owned_channel(session, client, "@survivalpulsezone", niche_label="firearms")
    tsl, _ = add_owned_channel(session, client, "@thesurvivallegacy", niche_label="survival")
    fut, _ = add_external_channel(session, client, "@futurestech", classification="creative_reference", track=True)
    upsert_profile(session, fut.id, purpose="Creative reference, not a competitor (owner's brief).")
    session.commit()
    return spz, tsl, fut


def test_relationship_with_owned_other_is_refused(session, client, fake):
    spz, tsl, fut = _old_seed(session, client, fake)
    with pytest.raises(ResearchError):
        add_relationship(session, spz.id, tsl.id, "niche_competitor")
    fake.add_channel(RIVAL, "rival")
    rival, _ = add_external_channel(session, client, "@rival", track=False)
    assert add_relationship(session, spz.id, rival.id, "niche_competitor").other_channel_id == rival.id


def test_seed_rerun_promotes_old_reference_row(session, client, fake):
    from backend.app.services.profiles import seed_profiles
    _old_seed(session, client, fake)
    assert seed_profiles(session, client).ok
    fut = session.scalar(select(Channel).where(Channel.youtube_channel_id == FUT))
    assert fut.is_owned and fut.classification == "owned" and fut.tracking_status == "owned"
    assert fut.niche_label == "technology"  # was empty, so the seed fills it
    # the seed only fills empty fields, so the old labels and text stay until fix-ownership
    assert session.get(ChannelProfile, fut.id).purpose.startswith("Creative reference")
    spz = session.scalar(select(Channel).where(Channel.youtube_channel_id == SPZ))
    assert spz.niche_label == "firearms"


def test_fix_ownership_preview_then_apply(session, client, fake):
    spz, tsl, fut = _old_seed(session, client, fake)
    # a relationship stored before the block existed: one owned channel marked as another's competitor
    session.add(ChannelRelationship(owned_channel_id=spz.id, other_channel_id=tsl.id,
                                    relationship_type="niche_competitor"))
    session.commit()

    plan = plan_ownership_fix(session)
    text = "\n".join(format_plan(plan, applied=False))
    assert plan.has_work and "Preview only" in text
    assert "'creative_reference' -> 'owned'" in text and "'survival' -> 'firearms-survival'" in text
    assert "Would create niche: technology" in text and "Would remove link" in text
    # the preview wrote nothing
    session.expire_all()
    assert not session.get(Channel, fut.id).is_owned
    assert session.scalar(select(func.count()).select_from(Niche)) == 0
    assert session.scalar(select(func.count()).select_from(ChannelRelationship)) == 1

    apply_ownership_fix(session, plan)
    session.commit()
    session.expire_all()
    rows = {c.youtube_channel_id: c for c in session.scalars(select(Channel))}
    for yt, niche in ((SPZ, "firearms-survival"), (TSL, "firearms-survival"), (FUT, "technology")):
        c = rows[yt]
        assert (c.is_owned, c.classification, c.tracking_status, c.niche_label) == (True, "owned", "owned", niche)
    assert session.get(ChannelProfile, fut.id).purpose.startswith("Owned channel. Niche: technology")
    assert session.scalar(select(func.count()).select_from(ChannelRelationship)) == 0
    assert {n.name for n in session.scalars(select(Niche))} == {"firearms-survival", "technology"}
    # a second run finds nothing to do
    assert "Nothing to fix." in format_plan(plan_ownership_fix(session), applied=False)


def test_fix_ownership_keeps_owner_written_purpose_and_reports_lookalike(session, client, fake):
    spz, tsl, fut = _old_seed(session, client, fake)
    upsert_profile(session, fut.id, purpose="My own words about this channel")
    fake.add_channel("UC" + "l" * 22, "lookalike")
    look, _ = add_external_channel(session, client, "@lookalike", classification="direct_competitor", track=False)
    look.handle = "@futurestech"  # same handle as his channel, different ID
    session.commit()
    plan = plan_ownership_fix(session)
    text = "\n".join(format_plan(plan, applied=False))
    assert "check it yourself" in text and "UC" + "l" * 22 in text
    apply_ownership_fix(session, plan)
    session.commit()
    assert session.get(ChannelProfile, fut.id).purpose == "My own words about this channel"
    look = session.get(Channel, look.id)
    assert not look.is_owned and look.classification == "direct_competitor"  # reported, never changed


def test_fix_ownership_reports_missing_channels(session):
    plan = plan_ownership_fix(session)
    text = "\n".join(format_plan(plan, applied=False))
    for key in ("survivalpulsezone", "thesurvivallegacy", "futurestech"):
        assert f"{key}: not in this database yet" in text


def test_import_skips_relationship_to_owned_channel(session, client, fake):
    spz, tsl, fut = _old_seed(session, client, fake)
    session.add(ChannelRelationship(owned_channel_id=spz.id, other_channel_id=tsl.id,
                                    relationship_type="niche_competitor"))
    session.commit()
    doc = export_user_data(session)
    session.query(ChannelRelationship).delete()
    session.commit()
    r = import_user_data(session, doc)
    session.commit()
    assert any("one of your own channels" in w for w in r.warnings)
    assert session.scalar(select(func.count()).select_from(ChannelRelationship)) == 0
