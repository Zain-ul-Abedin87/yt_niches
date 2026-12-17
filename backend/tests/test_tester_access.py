"""External testers (for example through ngrok): password, look-only, no admin pages, no internal paths.

The owner on 127.0.0.1 is unchanged. These tests use the app's TestClient with the Host header an ngrok
tunnel would send; nothing here opens a tunnel.
"""
from __future__ import annotations

import base64

import pytest

from backend.app.config import get_settings

TUNNEL = "abc-123.ngrok-free.app"
PW = "correct horse battery"


def _auth(pw=PW):
    return {"Authorization": "Basic " + base64.b64encode(f"tester:{pw}".encode()).decode()}


@pytest.fixture
def tester_env(monkeypatch):
    monkeypatch.setenv("YTI_TESTER_PASSWORD", PW)
    monkeypatch.setenv("YTI_TESTER_HOSTS", TUNNEL)
    get_settings.cache_clear()
    from backend.app.services import tester_access
    tester_access.reset_failures()
    yield
    get_settings.cache_clear()


def _client(client, monkeypatch, host):
    from backend.tests.test_opportunity_evidence import _tc
    tc = _tc(client, monkeypatch)  # owner accepted the privacy policy on 127.0.0.1 ("testserver")
    tc.base_url = tc.base_url.copy_with(host=host)  # what the tunnel sends
    return tc


def test_tunnel_host_is_refused_while_tester_access_is_off(session, client, monkeypatch):
    monkeypatch.delenv("YTI_TESTER_PASSWORD", raising=False)
    monkeypatch.setenv("YTI_TESTER_HOSTS", TUNNEL)
    get_settings.cache_clear()
    try:
        tc = _client(client, monkeypatch, TUNNEL)
        r = tc.get("/", auth=None)
        assert r.status_code == 403 and "off" in r.text
    finally:
        get_settings.cache_clear()


def test_short_password_does_not_switch_tester_access_on(session, client, monkeypatch):
    monkeypatch.setenv("YTI_TESTER_PASSWORD", "short")
    monkeypatch.setenv("YTI_TESTER_HOSTS", TUNNEL)
    get_settings.cache_clear()
    try:
        r = _client(client, monkeypatch, TUNNEL).get("/", headers=_auth("short"))
        assert r.status_code == 403
    finally:
        get_settings.cache_clear()


def test_forwarded_request_to_localhost_is_not_treated_as_the_owner(session, client, monkeypatch):
    """ngrok with --host-header=rewrite sends Host: localhost; its X-Forwarded-For still gives it away."""
    monkeypatch.delenv("YTI_TESTER_PASSWORD", raising=False)
    get_settings.cache_clear()
    try:
        tc = _client(client, monkeypatch, "testserver")
        r = tc.get("/", headers={"X-Forwarded-For": "203.0.113.9"})
        assert r.status_code == 403
    finally:
        get_settings.cache_clear()


def test_tester_needs_the_password(session, client, monkeypatch, tester_env):
    tc = _client(client, monkeypatch, TUNNEL)
    r = tc.get("/")
    assert r.status_code == 401 and r.headers["www-authenticate"].startswith("Basic")
    assert tc.get("/", headers=_auth("wrong password!!")).status_code == 401


def test_repeated_wrong_passwords_are_slowed_down(session, client, monkeypatch, tester_env):
    tc = _client(client, monkeypatch, TUNNEL)
    codes = [tc.get("/", headers={**_auth("wrong password!!"), "X-Forwarded-For": "198.51.100.7"}).status_code
             for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[-1] == 429
    # the right password from that address also waits until the lockout ends
    assert tc.get("/", headers={**_auth(), "X-Forwarded-For": "198.51.100.7"}).status_code == 429


def test_tester_accepts_privacy_policy_for_themselves_not_for_the_owner(session, client, monkeypatch, tester_env):
    from backend.app.ui import privacy_accepted
    monkeypatch.setenv("YTI_REQUIRE_PRIVACY_ACCEPTANCE", "true")
    get_settings.cache_clear()
    tc = _client(client, monkeypatch, TUNNEL)  # the owner accepts here, on 127.0.0.1
    session.expire_all()
    before = privacy_accepted(session)
    assert before is not None
    tc.cookies.clear()
    r = tc.get("/start", headers=_auth(), follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/privacy"
    r = tc.post("/ui/privacy/accept", headers=_auth(), follow_redirects=False)
    assert r.status_code == 303
    page = tc.get("/start", headers=_auth())
    assert page.status_code == 200
    session.expire_all()
    assert privacy_accepted(session) == before  # the owner's record is untouched


def _accepted(tc):
    tc.post("/ui/privacy/accept", headers=_auth())
    return tc


def test_tester_can_look_at_research_pages(session, client, monkeypatch, tester_env):
    tc = _accepted(_client(client, monkeypatch, TUNNEL))
    for path in ("/", "/start", "/competitors", "/emerging", "/topics", "/keywords", "/opportunities",
                 "/reports", "/briefs", "/search?q=lever", "/topics/compare", "/audience"):
        r = tc.get(path, headers=_auth())
        assert r.status_code == 200, path
        assert "Test copy" in r.text, path
        assert "Database file" not in r.text and ".db" not in r.text.split("<footer", 1)[-1], path


def test_tester_can_switch_research_group(session, client, monkeypatch, tester_env):
    tc = _accepted(_client(client, monkeypatch, TUNNEL))
    r = tc.post("/ui/group", data={"group": "technology", "back": "/competitors"}, headers=_auth(),
                follow_redirects=False)
    assert r.status_code == 303 and "yti_group" in r.headers.get("set-cookie", "")


@pytest.mark.parametrize("path", ["/settings", "/automation", "/my-channels/private", "/api/channels",
                                  "/api/quota", "/docs", "/openapi.json", "/redoc"])
def test_admin_pages_and_raw_api_are_closed_to_testers(session, client, monkeypatch, tester_env, path):
    tc = _accepted(_client(client, monkeypatch, TUNNEL))
    r = tc.get(path, headers=_auth())
    assert r.status_code == 403, path
    assert "not available" in r.text.lower()


@pytest.mark.parametrize("path", ["/ui/collect", "/ui/competitors", "/ui/videos/search", "/ui/suggestions/add",
                                  "/ui/channels"])
def test_testers_cannot_change_data_or_spend_quota(session, client, monkeypatch, tester_env, path):
    from sqlalchemy import func, select

    from backend.app.models import Channel
    n = session.scalar(select(func.count(Channel.id)))
    tc = _accepted(_client(client, monkeypatch, TUNNEL))
    r = tc.post(path, data={"url": "https://www.youtube.com/@x", "query_text": "x", "ids": ["UC" + "x" * 22]},
                headers=_auth())
    assert r.status_code == 403 and "look around" in r.text
    session.expire_all()
    assert session.scalar(select(func.count(Channel.id))) == n


def test_owner_on_localhost_is_unchanged(session, client, monkeypatch, tester_env):
    tc = _client(client, monkeypatch, "testserver")
    r = tc.get("/settings")
    assert r.status_code == 200 and "Test copy" not in r.text
    assert "Database file" in tc.get("/").text


def test_tester_password_is_never_in_pages_or_settings_repr(session, client, monkeypatch, tester_env):
    assert PW not in repr(get_settings())
    tc = _client(client, monkeypatch, "testserver")
    assert PW not in tc.get("/settings").text


def test_tester_access_stays_off_on_the_owners_own_database(session, client, monkeypatch, tester_env):
    """17 Dec review, section 2: the owner's personal database is never shown to outside testers."""
    from backend.app.services import tester_access as T
    monkeypatch.setenv("YTI_DATABASE_URL", "sqlite:///data/yti.db")
    get_settings.cache_clear()
    s = get_settings()
    assert T.personal_database(s) and not T.enabled(s)
    assert T.classify(TUNNEL, {}, s, {"127.0.0.1"}) == "off"
    monkeypatch.setenv("YTI_DATABASE_URL", "sqlite:///data/tester.db")
    get_settings.cache_clear()
    s2 = get_settings()
    assert not T.personal_database(s2) and T.enabled(s2)
    get_settings.cache_clear()
