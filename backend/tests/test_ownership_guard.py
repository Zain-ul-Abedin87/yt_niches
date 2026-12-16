"""Phase A ownership protection: only channels registered in config/channel_profiles.json (or already
owned) can be stored as owned, through every path: dashboard form, JSON API, CLI add-channel, the seed
and register-owned-channel. These tests run with the real guard (marker ownership_guard)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.api import routes
from backend.app.main import create_app
from backend.app.models import Channel
from backend.app.services.channels import OwnershipNotAuthorized, add_owned_channel
from backend.app.services.owned_registration import apply_registration, plan_registration, verify_registration

pytestmark = pytest.mark.ownership_guard

SPZ, TSL, FUT = "UC3mTsRpmU2NX3nlN2x1ojSA", "UCjEnj2fYaflPDtcA5ZY-Rew", "UCz_Myes574ihap2wmMDd45Q"
STRANGER = "UC" + "s" * 22
NEWO = "UC" + "w" * 22


def _ch(session, ycid):
    return session.scalar(select(Channel).where(Channel.youtube_channel_id == ycid))


def test_service_refuses_unregistered_channel_and_stores_nothing(session, client, fake):
    fake.add_channel(STRANGER, "stranger")
    with pytest.raises(OwnershipNotAuthorized):
        add_owned_channel(session, client, "@stranger")
    session.rollback()
    assert _ch(session, STRANGER) is None


def test_service_allows_the_three_registered_channels(session, client, fake):
    for cid, h in ((SPZ, "survivalpulsezone"), (TSL, "thesurvivallegacy"), (FUT, "futurestech")):
        fake.add_channel(cid, h)
        ch, _ = add_owned_channel(session, client, f"@{h}")
        assert ch.is_owned and ch.classification == "owned"
    session.commit()
    # FuturesTech stays owned and in technology, never a reference
    fut = _ch(session, FUT)
    assert fut.is_owned and fut.classification == "owned"


def test_existing_owned_channel_can_still_be_refreshed(session, client, fake):
    fake.add_channel(STRANGER, "stranger")
    session.add(Channel(youtube_channel_id=STRANGER, title="old", is_owned=True, classification="owned",
                        tracking_status="owned"))
    session.commit()
    ch, created = add_owned_channel(session, client, "@stranger")
    assert not created and ch.is_owned


def test_external_channel_is_not_promoted(session, client, fake):
    fake.add_channel(STRANGER, "stranger")
    session.add(Channel(youtube_channel_id=STRANGER, title="rival", is_owned=False,
                        classification="direct_competitor", tracking_status="tracked"))
    session.commit()
    with pytest.raises(OwnershipNotAuthorized):
        add_owned_channel(session, client, "@stranger")
    session.rollback()
    ch = _ch(session, STRANGER)
    assert not ch.is_owned and ch.classification == "direct_competitor"


def _app(client):
    app = create_app(run_migrations=False)
    app.dependency_overrides[routes.get_client] = lambda: client
    return TestClient(app)


def test_json_api_refuses_with_403(session, client, fake):
    fake.add_channel(STRANGER, "stranger")
    tc = _app(client)
    r = tc.post("/api/channels", json={"url": "@stranger"})
    assert r.status_code == 403 and "register-owned-channel" in r.json()["detail"]
    session.expire_all()
    assert _ch(session, STRANGER) is None


def test_dashboard_form_refuses_and_says_why(session, client, fake, monkeypatch):
    import backend.app.main as main
    fake.add_channel(STRANGER, "stranger")
    monkeypatch.setattr(main, "build_client", lambda *a, **k: client)
    tc = _app(client)
    r = tc.post("/ui/channels", data={"url": "@stranger"}, follow_redirects=False)
    assert r.status_code == 303 and "register-owned-channel" in r.headers["location"].replace("%20", " ").replace("%60", "`")
    session.expire_all()
    assert _ch(session, STRANGER) is None
    page = tc.get("/my-channels").text
    assert "register-owned-channel" in page


def test_cli_add_channel_refuses(session, client, fake, monkeypatch, capsys):
    import backend.app.cli as cli
    import backend.app.services.runtime as runtime
    fake.add_channel(STRANGER, "stranger")
    monkeypatch.setattr(runtime, "build_client", lambda *a, **k: client)
    assert cli.main(["add-channel", "@stranger"]) == 2
    assert "Refused" in capsys.readouterr().err
    session.expire_all()
    assert _ch(session, STRANGER) is None


def test_registration_workflow_still_works(session, client, fake, tmp_path: Path):
    prof = tmp_path / "profiles.json"
    prof.write_text(json.dumps({"channels": [{"key": "newchan", "url": "https://www.youtube.com/@newchan",
                                              "expected_channel_id": NEWO, "classification": "owned",
                                              "group": "technology"}]}), encoding="utf-8")
    fake.add_channel(NEWO, "newchan")
    plan = verify_registration(client, plan_registration(session, "newchan", prof))
    ch = apply_registration(session, client, plan)
    session.commit()
    assert ch.is_owned and ch.classification == "owned"
