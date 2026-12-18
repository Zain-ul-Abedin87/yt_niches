"""AI provider errors and network failures (audit 9.16 gap): every failure falls back to the rules brief,
says why in plain words, never shows the key, releases its budget hold, and is charged conservatively when
the request may have run.

All calls go to a FAKE client that raises the Anthropic SDK's own exception classes. Nothing here contacts
Anthropic or spends money.
"""
from __future__ import annotations

import anthropic
import httpx
import pytest

from backend.app.services import ai_assistant as AI
from backend.app.services import ai_finops as F
from backend.tests.test_ai_assistant import KEY, NOW, FakeClient, _on, _settings  # noqa: F401
from backend.tests.test_research_brief import _setup

REQ = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def _status(cls, code):
    return cls(f"HTTP {code}", response=httpx.Response(code, request=REQ), body=None)


@pytest.fixture
def sdk(monkeypatch):
    monkeypatch.setattr(AI, "sdk_installed", lambda: True)
    monkeypatch.setattr(AI, "sleep", lambda s: None)  # no real waiting between retries


CASES = [
    # (name, exception, expected words in the note, charged worst case?)
    ("network down", anthropic.APIConnectionError(request=REQ), "Couldn't reach the Anthropic API", True),
    ("timeout", anthropic.APITimeoutError(request=REQ), "took too long", True),
    ("server error 500", _status(anthropic.InternalServerError, 500), "HTTP 500", True),
    ("bad key 401", _status(anthropic.AuthenticationError, 401), "API key was refused", False),
    ("no access 403", _status(anthropic.PermissionDeniedError, 403), "isn't allowed", False),
    ("plain OSError", OSError("connection reset"), "Unexpected error", True),
]


@pytest.mark.parametrize("name,exc,words,worst", CASES, ids=[c[0] for c in CASES])
def test_provider_failure_falls_back_to_rules(session, client, fake, tmp_path, sdk, name, exc, words, worst):
    _setup(session, client, fake)
    s = _on(tmp_path)
    fc = FakeClient(exc=exc)
    r = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    # the creator still gets a complete brief, made by the rules, and is told why in plain words
    assert r.provider == "rules"
    assert words in r.note, r.note
    assert len(r.brief["titles"]) == 7 and r.brief.get("evidence")
    assert KEY not in r.note and KEY not in str(r.brief)
    # one ledger row, with an error status; the hold is let go
    rows = AI.usage_rows(s)
    assert len(rows) == 1 and rows[0]["status"].startswith("error"), rows
    assert F._load_reservations(s, NOW) == {} or not any(F._load_reservations(s, NOW).values())
    if worst:
        # it may have run: the most it could have cost is counted, so the daily and monthly caps stay safe
        assert rows[0]["cost_usd"] > 0 and "worst case" in rows[0]["cost_basis"]
    else:
        assert rows[0]["cost_usd"] == 0 and "not billed" in rows[0]["cost_basis"]
    # a refused or failed answer is never stored as a reusable brief
    assert AI.find_cached(s, AI.build_context(session, s, "firearms-survival", "Lever guns")[0], NOW) is None


def test_rate_limit_is_retried_then_falls_back(session, client, fake, tmp_path, sdk):
    _setup(session, client, fake)
    s = _on(tmp_path)
    fc = FakeClient(exc=_status(anthropic.RateLimitError, 429))
    r = AI.generate_brief(session, s, "firearms-survival", "Lever guns", client=fc, now=NOW)
    assert len(fc.calls) == s.ai_max_retries + 1          # retried, then gave up
    assert r.provider == "rules" and "Too many requests" in r.note
    row = AI.usage_rows(s)[0]
    assert row["attempts"] == s.ai_max_retries + 1 and row["cost_usd"] == 0


def test_client_that_cannot_start_sends_nothing(session, client, fake, tmp_path, sdk, monkeypatch):
    _setup(session, client, fake)
    s = _on(tmp_path)

    def boom(_settings):
        raise RuntimeError("proxy misconfigured")
    monkeypatch.setattr(AI, "make_client", boom)
    r = AI.generate_brief(session, s, "firearms-survival", "Lever guns", now=NOW)
    assert r.provider == "rules" and "couldn't start" in r.note and "Nothing was sent" in r.note
    assert AI.usage_rows(s) == []                          # nothing reserved, nothing charged


def test_failure_on_the_assistant_page_shows_rules_brief(session, client, fake, tmp_path, sdk, monkeypatch):
    """The page itself: a network failure gives a 200 with the rules brief and the reason, never a 500."""
    from backend.tests.test_opportunity_evidence import _tc
    _setup(session, client, fake)
    session.commit()
    s = _on(tmp_path)
    monkeypatch.setattr(AI, "make_client", lambda _s: FakeClient(exc=anthropic.APIConnectionError(request=REQ)))
    monkeypatch.setattr("backend.app.ui.get_settings", lambda: s, raising=False)
    tc = _tc(client, monkeypatch)
    r = tc.post("/ui/assistant/brief", data={"group": "firearms-survival", "topic": "Lever guns", "use_ai": "yes"},
                follow_redirects=True)
    assert r.status_code == 200, r.status_code
    assert "Internal Server Error" not in r.text and KEY not in r.text
    assert "reach the Anthropic API" in r.text     # the reason is on the page
    assert len(AI.usage_rows(s)) == 1             # the provider really was called (and failed)
