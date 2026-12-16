"""Own-channel YouTube Analytics (PRIVATE). Off unless YTI_OWN_ANALYTICS_ENABLED=true.

- channels.py     which channels are yours (config/channel_profiles.json, classification "owned")
- token_store.py  OAuth tokens per channel in data/oauth/<channel_id>.json (DPAPI on Windows)
- oauth.py        installed-app loopback flow with PKCE, identity check, refresh, revoke (httpx)
- fetch.py        the Analytics API reports and their raw storage
- store.py        authorization records, the III.E.4.b 30-day re-verification rule, read-back

Nothing here writes to or reads from the public competitor tables.
"""

DISABLED_MESSAGE = (
    "Own-channel analytics is disabled. To enable it: follow docs/OWN_ANALYTICS_SETUP.md, then add "
    "YTI_OWN_ANALYTICS_ENABLED=true to your .env file and run "
    r"`.venv\Scripts\python -m backend.app.cli own-analytics status`."
)


class OwnAnalyticsError(RuntimeError):
    """A known, user-facing problem (disabled, not authorized, wrong channel, Google error)."""


class OwnAnalyticsDisabled(OwnAnalyticsError):
    def __init__(self, msg: str = DISABLED_MESSAGE):
        super().__init__(msg)


def require_enabled(settings) -> None:
    if not settings.own_analytics_enabled:
        raise OwnAnalyticsDisabled()
