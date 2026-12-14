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
