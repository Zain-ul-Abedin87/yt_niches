import logging

from backend.app.logging_setup import configure_logging


def test_httpx_request_urls_never_logged_at_info():
    """httpx logs request URLs (which carry ?key=API_KEY) at INFO."""
    configure_logging("DEBUG")
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


def test_api_key_sent_in_header_not_url(client, fake):
    fake.add_channel("UC" + "e" * 22, "hdr")
    seen = []
    orig = fake.handler

    def spy(request):
        seen.append(request)
        return orig(request)

    import httpx
    client._http = httpx.Client(transport=httpx.MockTransport(spy))
    client.channel_by_handle("@hdr")
    assert "key=" not in str(seen[0].url)
    assert seen[0].headers["X-goog-api-key"] == "test-key"


def test_migrations_do_not_replace_app_logging(tmp_path, monkeypatch):
    """Alembic's fileConfig used to wipe our JSON handlers on startup."""
    import backend.app.config as cfg
    from backend.app.logging_setup import JsonFormatter
    from backend.app.migrate import upgrade_to_head
    monkeypatch.setenv("YTI_DATABASE_URL", f"sqlite:///{(tmp_path / 'm.db').as_posix()}")
    cfg.get_settings.cache_clear()
    configure_logging("INFO")
    upgrade_to_head()
    cfg.get_settings.cache_clear()
    root = logging.getLogger()
    assert any(isinstance(h.formatter, JsonFormatter) for h in root.handlers)
    assert not logging.getLogger("backend.app.services.channels").disabled


def test_old_log_files_are_purged(tmp_path):
    from backend.app.logging_setup import purge_old_logs
    (tmp_path / "yti-2020-01-01.log").write_text("old")
    (tmp_path / "yti-2999-01-01.log").write_text("future")
    (tmp_path / "notes.log").write_text("keep")
    assert purge_old_logs(tmp_path, 30) == 1
    assert sorted(p.name for p in tmp_path.iterdir()) == ["notes.log", "yti-2999-01-01.log"]
