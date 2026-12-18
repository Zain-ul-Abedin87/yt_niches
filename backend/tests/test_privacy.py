"""Privacy policy (Developer Policies III.A.2): linked everywhere, required before use."""
from fastapi.testclient import TestClient

from backend.app.config import get_settings
from backend.app.main import create_app


def _app(monkeypatch, required: bool):
    monkeypatch.setenv("YTI_REQUIRE_PRIVACY_ACCEPTANCE", "true" if required else "false")
    get_settings.cache_clear()
    return TestClient(create_app(run_migrations=False))


def test_dashboard_requires_acceptance_then_opens(monkeypatch):
    try:
        tc = _app(monkeypatch, True)
        r = tc.get("/emerging", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/privacy"
        page = tc.get("/privacy").text
        for required in ("uses YouTube API Services", "http://www.google.com/policies/privacy",
                         "https://www.youtube.com/t/terms", "only functional cookies", "Testers you invite", "Anthropic", "30 days",
                         "Deleting data", "I have read and agree"):
            assert required in page, required
        assert tc.get("/api/quota").status_code == 200  # JSON API is not gated
        tc.post("/ui/privacy/accept")
        assert tc.get("/emerging", follow_redirects=False).status_code == 200
        assert "Agreed on" in tc.get("/privacy").text
    finally:
        get_settings.cache_clear()


def test_privacy_link_in_footer(monkeypatch):
    try:
        tc = _app(monkeypatch, False)
        assert 'href="/privacy"' in tc.get("/").text
    finally:
        get_settings.cache_clear()
