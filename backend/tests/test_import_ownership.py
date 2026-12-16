"""Phase A, A3: an import file can't make a channel owned (or demote one), and a new channel of the
owner's is registered only through `register-owned-channel` (config entry + API ID check + backup).
Mocked YouTube API, in-memory database."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import select

from backend.app.models import Channel, ChannelGroupLink
from backend.app.services import groups as G
from backend.app.services.owned_registration import (
    RegistrationError, apply_registration, plan_registration, verify_registration,
)
from backend.app.services.channels import ChannelIdentityMismatch, add_external_channel
from backend.app.services.user_data import FORMAT, export_user_data, import_user_data

from .test_groups_phase2 import FUT, SPZ, _ch, _owned

EVIL = "UC" + "e" * 22
NEWO = "UC" + "w" * 22


def _doc(channels):
    return {"format": FORMAT, "version": 1, "contains_youtube_api_data": False, "data": {"channels": channels}}


def test_import_cannot_promote_unlisted_channel(session):
    r = import_user_data(session, _doc([{"youtube_channel_id": EVIL, "is_owned": True, "classification": "owned",
                                         "tracking_status": "owned"}]))
    ch = _ch(session, EVIL)
    assert ch is not None and not ch.is_owned
    assert ch.classification == "unclassified" and ch.tracking_status == "reviewed"
    assert any(EVIL in s for s in r.skipped) and any(s.startswith("skipped:") for s in r.warnings)


def test_import_cannot_promote_existing_external_channel(session, client, fake):
    fake.add_channel(EVIL, "evil")
    add_external_channel(session, client, "@evil", classification="direct_competitor")
    session.commit()
    r = import_user_data(session, _doc([{"youtube_channel_id": EVIL, "is_owned": True}]))
    ch = _ch(session, EVIL)
    assert not ch.is_owned and ch.classification == "direct_competitor"
    assert r.skipped


def test_import_never_demotes_owned_channels(session, client, fake):
    _owned(session, client, fake)
    r = import_user_data(session, _doc([
        {"youtube_channel_id": FUT, "is_owned": False, "classification": "direct_competitor",
         "tracking_status": "tracked"},
        {"youtube_channel_id": SPZ, "is_owned": False, "classification": "creative_reference"}]))
    for yt in (FUT, SPZ):
        ch = _ch(session, yt)
        assert ch.is_owned and ch.classification == "owned" and ch.tracking_status == "owned"
    assert len(r.skipped) == 2


def test_import_creates_configured_owned_channel_as_owned_only(session):
    # FuturesTech is listed as owned in config/channel_profiles.json: even a file calling it a
    # competitor restores it as owned, never as a competitor.
    import_user_data(session, _doc([{"youtube_channel_id": FUT, "is_owned": False,
                                     "classification": "niche_competitor"}]))
    ch = _ch(session, FUT)
    assert ch.is_owned and ch.classification == "owned"


def test_roundtrip_export_import_keeps_owned(session, client, fake):
    _owned(session, client, fake)
    doc = export_user_data(session)
    r = import_user_data(session, doc, dry_run=True)
    assert r.skipped == []


def test_import_relationship_to_owned_config_channel_refused(session, client, fake):
    _owned(session, client, fake)
    r = import_user_data(session, {**_doc([]), "data": {"channel_relationships": [
        {"owned_youtube_channel_id": SPZ, "other_youtube_channel_id": FUT, "relationship_type": "niche_competitor"}]}})
    assert any("one of your own channels" in w for w in r.warnings)


# ---- register-owned-channel ------------------------------------------------------------------
def _profiles(tmp_path: Path, **entry) -> Path:
    e = {"key": "newchan", "url": "https://www.youtube.com/@newchan", "expected_channel_id": NEWO,
         "classification": "owned", "group": "technology", **entry}
    p = tmp_path / "profiles.json"
    p.write_text(json.dumps({"channels": [e]}), encoding="utf-8")
    return p


def test_registration_requires_owned_entry_with_id_and_group(session, tmp_path):
    with pytest.raises(RegistrationError, match="No profile"):
        plan_registration(session, "missing", _profiles(tmp_path))
    with pytest.raises(RegistrationError, match="owned"):
        plan_registration(session, "newchan", _profiles(tmp_path, classification="direct_competitor"))
    with pytest.raises(RegistrationError, match="expected_channel_id"):
        plan_registration(session, "newchan", _profiles(tmp_path, expected_channel_id=None))
    with pytest.raises(RegistrationError, match="research group"):
        plan_registration(session, "newchan", _profiles(tmp_path, group=None, niche="cooking"))


def test_registration_checks_api_id(session, client, fake, tmp_path):
    fake.add_channel("UC" + "x" * 22, "newchan")  # the handle answers with a different channel
    plan = plan_registration(session, "newchan", _profiles(tmp_path))
    with pytest.raises(ChannelIdentityMismatch):
        verify_registration(client, plan)
    assert _ch(session, NEWO) is None and _ch(session, "UC" + "x" * 22) is None


def test_registration_apply_links_owned_in_group(session, client, fake, tmp_path):
    fake.add_channel(NEWO, "newchan")
    fake.add_channel("UC" + "g" * 22, "gunrival")
    # it was tracked as a firearms competitor before the owner registered it as theirs
    add_external_channel(session, client, "@newchan", classification="direct_competitor")
    G.link_channel(session, _ch(session, NEWO), "firearms-survival", "competitor")
    session.commit()
    plan = verify_registration(client, plan_registration(session, "newchan", _profiles(tmp_path)))
    assert plan.verified and plan.exists_as_external
    assert "Preview only" in "\n".join(plan.lines())
    ch = apply_registration(session, client, plan)
    session.commit()
    assert ch.is_owned and ch.classification == "owned"
    links = session.scalars(select(ChannelGroupLink).where(ChannelGroupLink.channel_id == ch.id)).all()
    assert [(l.group.slug, l.role) for l in links] == [("technology", "owned")]


def test_cli_register_preview_writes_nothing_and_apply_backs_up(session, client, fake, tmp_path, monkeypatch, capsys):
    import backend.app.cli as cli
    import backend.app.services.runtime as runtime
    monkeypatch.setattr(runtime, "build_client", lambda *a, **k: client)
    fake.add_channel(NEWO, "newchan")
    prof = _profiles(tmp_path)
    assert cli.main(["register-owned-channel", "--profile", "newchan", "--file", str(prof)]) == 0
    assert "Preview only" in capsys.readouterr().out
    session.expire_all()
    assert _ch(session, NEWO) is None
    made = []
    monkeypatch.setattr(cli, "_snapshot_or_stop", lambda s, d: made.append(d) or Path("yti-test.db"))
    assert cli.main(["register-owned-channel", "--profile", "newchan", "--file", str(prof), "--apply"]) == 0
    out = capsys.readouterr().out
    assert made and "backup: yti-test.db" in out and "Done" in out
    session.expire_all()
    assert _ch(session, NEWO).is_owned
    # a backup that can't be made means nothing is written
    monkeypatch.setattr(cli, "_snapshot_or_stop", lambda s, d: None)
    assert cli.main(["register-owned-channel", "--profile", "newchan", "--file", str(prof), "--apply"]) == 2
