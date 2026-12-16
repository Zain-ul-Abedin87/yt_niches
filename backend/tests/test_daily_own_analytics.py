"""Daily run: the private own-channel analytics step is skipped while the flag is off,
and one channel's failure never fails the run."""
from types import SimpleNamespace

from backend.app.config import get_settings
from backend.app.services import automation


def _run(session, settings):
    return automation.run_daily(session, None, settings)


def test_own_analytics_step_skipped_when_flag_off(session):
    settings = get_settings().model_copy(update={"own_analytics_enabled": False})
    out = _run(session, settings)
    assert out["steps"]["own_analytics"]["status"] == "skipped"


def test_own_analytics_step_isolates_channel_failure(session, monkeypatch):
    from backend.app.services.own_analytics import OwnAnalyticsError
    from backend.app.services.own_analytics import service as OS

    settings = get_settings().model_copy(update={"own_analytics_enabled": True})
    closed = []
    monkeypatch.setattr(OS, "default_deps", lambda st: SimpleNamespace(
        http=SimpleNamespace(close=lambda: closed.append(1)), store=None))
    monkeypatch.setattr(OS, "status", lambda s, st, store: [
        SimpleNamespace(channel_id="UCa", token_file=True), SimpleNamespace(channel_id="UCb", token_file=True)])

    def fake_fetch(s, st, ch, deps):
        if ch == "UCa":
            raise OwnAnalyticsError("authorization lost")
        return SimpleNamespace(status="ok")
    monkeypatch.setattr(OS, "fetch_channel", fake_fetch)
    r = _run(session, settings)["steps"]["own_analytics"]
    assert r["status"] == "succeeded"
    assert r["fetched"] == [{"channel_id": "UCb", "status": "ok"}]
    assert "UCa" in r["warning"]
    assert closed == [1]
