import logging

from backend.app.logging_setup import configure_logging


def test_httpx_request_urls_never_logged_at_info():
    """httpx logs request URLs (which carry ?key=API_KEY) at INFO."""
    configure_logging("DEBUG")
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
