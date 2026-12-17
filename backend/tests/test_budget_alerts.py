"""Audit finding F4: warnings when AI spend nears or reaches the daily or monthly limit."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from backend.app.config import Settings
from backend.app.services import ai_assistant as AI
from backend.app.services import ai_finops as F

NOW = datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)


def _s(tmp_path, **kw):
    return Settings(ai_state_dir=str(tmp_path / "ai"), _env_file=None, **kw)


def _spend(s, usd, at=NOW):
    F.record_usage(s, {"at": at.isoformat(), "provider": "anthropic", "model": "claude-sonnet-5-5",
                       "cost_usd": usd, "status": "ok"})


def test_no_alert_below_threshold(tmp_path):
    s = _s(tmp_path)
    _spend(s, 3.99)
    assert F.budget_alerts(s, NOW) == []


def test_day_warning_at_80_percent(tmp_path):
    s = _s(tmp_path)
    _spend(s, 4.0)
    (a,) = F.budget_alerts(s, NOW)
    assert (a.period, a.level) == ("day", "warn") and "$4.00 of today's $5.00" in a.text and "80%" in a.text


def test_day_stop_and_month_warn(tmp_path):
    s = _s(tmp_path)
    _spend(s, 11.0, datetime(2026, 12, 2, tzinfo=timezone.utc))
    _spend(s, 5.0)
    alerts = {(a.period, a.level) for a in F.budget_alerts(s, NOW)}
    assert alerts == {("day", "stop"), ("month", "warn")}


def test_month_stop_counts_only_this_month(tmp_path):
    s = _s(tmp_path)
    _spend(s, 50.0, datetime(2026, 11, 30, tzinfo=timezone.utc))   # last month
    assert F.budget_alerts(s, NOW) == []
    _spend(s, 20.0, datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert [(a.period, a.level) for a in F.budget_alerts(s, NOW)] == [("month", "stop")]


@pytest.mark.parametrize("pct,warn", [(50, True), (95, False)])
def test_threshold_is_configurable(tmp_path, pct, warn):
    s = _s(tmp_path, ai_budget_alert_percent=pct)
    _spend(s, 4.0)
    assert bool(F.budget_alerts(s, NOW)) is warn


def test_zero_limit_says_nothing_can_be_sent(tmp_path):
    s = _s(tmp_path, ai_daily_limit_usd=0)
    (a,) = F.budget_alerts(s, NOW)
    assert a.level == "stop" and "daily AI limit is $0" in a.text


def test_status_carries_alerts(tmp_path):
    s = _s(tmp_path)
    _spend(s, 4.5)
    assert [a.level for a in AI.status(s, NOW).budget_alerts] == ["warn"]


def test_pages_show_the_alert(session, client, monkeypatch, tmp_path):
    from backend.app.config import get_settings
    from backend.tests.test_opportunity_evidence import _tc
    monkeypatch.setenv("YTI_AI_STATE_DIR", str(tmp_path / "ai"))
    get_settings.cache_clear()
    try:
        _spend(get_settings(), 4.2, datetime.now(timezone.utc))
        tc = _tc(client, monkeypatch)
        for path in ("/assistant", "/ai-admin"):
            assert 'data-budget-alert="day-warn"' in tc.get(path).text
    finally:
        get_settings.cache_clear()


def test_research_pages_never_touch_ai(session, client, monkeypatch, tmp_path):
    """The one-input research pages use stored data only: no provider, no routing, no spend."""
    from backend.tests.test_opportunity_evidence import _tc
    calls = []
    monkeypatch.setattr(AI, "make_client", lambda *a, **k: calls.append("client"))
    monkeypatch.setattr(F, "route", lambda *a, **k: calls.append("route"))
    tc = _tc(client, monkeypatch)
    for path in ("/research", "/research/videos", "/research/ideas"):
        assert tc.get(path, params={"q": "lever action rifle"}).status_code == 200
    assert calls == []
