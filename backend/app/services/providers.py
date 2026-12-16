"""Research providers: what each external source measures and whether the owner has access.

No connector is built here on purpose. Only the YouTube Data API (and, behind its own off-by-default flag,
the owner's own YouTube Analytics/Reporting data) is connected. Everything else stays "not connected" until
the owner has been granted access through the provider's official programme; only then is a connector
written against the documented interface. See docs/RESEARCH_PROVIDERS.md for the application steps.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

SEARCH = "Google Search demand (web searches, not YouTube)"
YOUTUBE = "YouTube search demand"
NONE = "none (not a demand source)"


@dataclass(frozen=True)
class ProviderInfo:
    key: str
    name: str
    measures: str
    demand_type: str
    official_docs: str
    access: str          # default before checking; see providers_status for the checked values
    how_to_get_access: str
    cost: str
    used_by_app: str


PROVIDERS: tuple[ProviderInfo, ...] = (
    ProviderInfo(
        key="youtube_data_api", name="YouTube Data API v3",
        measures="Public channel and video details, search results, comment threads (raw, as YouTube returns them).",
        demand_type=NONE, official_docs="https://developers.google.com/youtube/v3",
        access="configured_not_verified", how_to_get_access="Set YTI_YOUTUBE_API_KEY in .env (already done on your PC).",
        cost="Free, 10,000 quota units a day.",
        used_by_app="Yes. All stored public data comes from here."),
    ProviderInfo(
        key="youtube_analytics_own", name="YouTube Analytics and Reporting APIs (your own channels)",
        measures="Your own channels' views, watch time, traffic sources, impressions and click-through rate.",
        demand_type=NONE, official_docs="https://developers.google.com/youtube/analytics",
        access="off_by_flag",
        how_to_get_access="Set YTI_OWN_ANALYTICS_ENABLED=true and sign in once per channel (docs/OWN_ANALYTICS.md).",
        cost="Free.", used_by_app="Only after you turn it on and sign in."),
    ProviderInfo(
        key="google_trends_api", name="Google Trends API (alpha)",
        measures="Relative search interest over time (scaled values, not search counts).",
        demand_type=SEARCH + " (check after access whether a YouTube Search property is offered)",
        official_docs="https://developers.google.com/search/apis/trends",
        access="not_connected",
        how_to_get_access="Apply for the alpha on the official page. No connector is built until access is granted.",
        cost="No price published for the alpha.", used_by_app="No."),
    ProviderInfo(
        key="google_trends_website", name="Google Trends website (manual)",
        measures="Relative interest; has a 'YouTube Search' option in the property menu.",
        demand_type=YOUTUBE + " (relative, manual reading only)",
        official_docs="https://trends.google.com/",
        access="manual_only",
        how_to_get_access="Open trends.google.com yourself, choose 'YouTube Search', and save what you see as an "
                          "owner note with its link. The app never scrapes this site.",
        cost="Free.", used_by_app="Only as owner notes you type in."),
    ProviderInfo(
        key="google_ads_keyword_planner", name="Google Ads API, Keyword Planner",
        measures="Search volume ranges and forecasts for Google Search keywords.",
        demand_type=SEARCH + "; not YouTube search volume",
        official_docs="https://developers.google.com/google-ads/api/docs/keyword-planning/overview",
        access="not_connected",
        how_to_get_access="Sign up on the Google Ads API Overview page in Google Cloud (the old API Center "
                          "developer tokens were sunset on 9 Sep 2026), complete brand verification, then "
                          "apply for Basic access (Explorer access refuses keyword planning). Steps in "
                          "docs/RESEARCH_PROVIDERS.md.",
        cost="Google charges nothing for the API; a Google Ads account is needed.",
        used_by_app="No."),
    ProviderInfo(
        key="vidiq", name="vidIQ (Claude connector)",
        measures="vidIQ's own keyword scores and estimates (vidIQ's modelling, not YouTube or Google figures).",
        demand_type="vidIQ estimate", official_docs="https://vidiq.com/",
        access="manual_only",
        how_to_get_access="Used only through Claude's vidIQ connector, one request at a time, with your yes "
                          "for any credits. This app never calls vidIQ and never stores its figures.",
        cost="Paid credits.", used_by_app="No."),
)


# What kind of figure each source gives (master prompt P4): observed = the provider's own record of what
# happened; estimated = a model's guess; relative = scaled values, not counts; unavailable = nothing here.
DATA_KINDS = ("observed", "estimated", "relative", "unavailable")

DETAILS: dict[str, dict] = {
    "youtube_data_api": dict(
        data_kind="observed", data_source="YouTube Data API v3 responses, stored with the time they were fetched",
        markets="per saved search: YouTube's regionCode and relevanceLanguage (US, GB, CA, AU, NZ, IE, DE, AT, CH)",
        limitations=["Search results show what YouTube ranked, not how many people searched.",
                     "Raw figures are kept 30 days, then deleted (API policy).",
                     "Growth and difference figures are not produced without Google's approval."]),
    "youtube_analytics_own": dict(
        data_kind="observed", data_source="YouTube Analytics and Reporting APIs, your own channels only",
        markets="your own channels' viewers, by the countries YouTube reports",
        limitations=["Only your three channels; never other channels.",
                     "Reporting API data arrives about 48 hours after the job is created.",
                     "Off until you switch the flag on and sign in per channel."]),
    "google_trends_api": dict(
        data_kind="unavailable", data_source="none: no access and no connector",
        markets="—", limitations=["Even with access, values are relative (0-100), never search counts."]),
    "google_trends_website": dict(
        data_kind="relative", data_source="your own reading of trends.google.com, recorded as keyword evidence",
        markets="the country you chose on the site, saved with each reading",
        limitations=["Relative interest, not volume.", "Only what you recorded, with its date and link."]),
    "google_ads_keyword_planner": dict(
        data_kind="unavailable", data_source="none: no access and no connector (you may record what the screen showed)",
        markets="—", limitations=["Google web search volume ranges, never YouTube search volume."]),
    "vidiq": dict(
        data_kind="estimated", data_source="vidIQ's own models, seen in chat only, never stored by this app",
        markets="as vidIQ states", limitations=["Vendor estimates, not YouTube or Google figures.", "Paid credits."]),
}

# Which owner-recorded keyword evidence source type belongs to which provider (for "last recorded").
EVIDENCE_SOURCE_FOR = {
    "google_trends_website": "google_trends_relative",
    "google_ads_keyword_planner": "google_search_demand",
    "vidiq": "third_party_estimate",
}

VERIFY_WITHIN_DAYS = 30  # an own-channel authorization must have been re-verified this recently to count


def _data_api_last_success(session):
    """Finish time of the newest job that spent YouTube Data API quota and did not fail. None if never."""
    from sqlalchemy import select

    from ..models import ResearchJob
    return session.scalar(select(ResearchJob.finished_at).where(
        ResearchJob.status.in_(("succeeded", "partial")), ResearchJob.quota_units_used > 0,
        ResearchJob.finished_at.is_not(None)).order_by(ResearchJob.finished_at.desc()).limit(1))


def _own_last_success(session):
    from sqlalchemy import select

    from ..models import OwnAnalyticsRun
    return session.scalar(select(OwnAnalyticsRun.finished_at).where(
        OwnAnalyticsRun.status.in_(("succeeded", "partial")), OwnAnalyticsRun.finished_at.is_not(None))
        .order_by(OwnAnalyticsRun.finished_at.desc()).limit(1))


def _last_recorded(session, source_type):
    from sqlalchemy import func, select

    from ..models import KeywordEvidence
    return session.execute(select(func.max(KeywordEvidence.observed_on), func.count(KeywordEvidence.id))
                           .where(KeywordEvidence.source_type == source_type)).one()


def _iso(v):
    return v.isoformat() if v is not None else None


def _own_authorizations(session, now):
    from sqlalchemy import select

    from ..models import OwnChannelAuthorization
    rows = list(session.scalars(select(OwnChannelAuthorization)))
    cutoff = now - timedelta(days=VERIFY_WITHIN_DAYS)

    def verified(r):
        v = r.last_verified_at
        if v is not None and v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        return r.status == "authorized" and v is not None and v >= cutoff
    ok = [r for r in rows if verified(r)]
    last = max((r.last_verified_at for r in ok), default=None)
    return len(ok), len(rows), last


def providers_status(settings=None, session=None, now: datetime | None = None) -> dict:
    """Configuration, authorization and connectivity are reported separately (audit 16 Dec 2026, finding 3).
    A flag or a key in .env only says something is configured; it is never reported as connected.

    access values: not_configured, configured_not_verified (key set, no successful call on record),
    working (a call succeeded; see last_successful_call), off_by_flag, enabled_not_authorized,
    authorized_partly (some owned channels authorized and verified), authorized, not_connected, manual_only.
    """
    now = now or datetime.now(timezone.utc)
    owned_total = 3
    try:
        from .own_analytics.channels import owned_channels
        owned_total = len(owned_channels()) or owned_total
    except Exception:
        pass
    from .connectors import connector_status
    connectors = {c["key"]: c for c in connector_status()}
    items = []
    for p in PROVIDERS:
        d = asdict(p)
        if p.key == "youtube_data_api" and settings is not None:
            configured = bool(getattr(settings, "youtube_api_key", ""))
            last = _data_api_last_success(session) if (session is not None and configured) else None
            d.update(configured=configured, enabled=configured, last_successful_call=last.isoformat() if last else None,
                     access="not_configured" if not configured else ("working" if last else "configured_not_verified"))
        if p.key == "youtube_analytics_own" and settings is not None:
            enabled = bool(getattr(settings, "own_analytics_enabled", False))
            n_ok, n_rows, last = _own_authorizations(session, now) if session is not None else (0, 0, None)
            if not enabled:
                access = "off_by_flag"
            elif n_ok == 0:
                access = "enabled_not_authorized"
            elif n_ok < owned_total:
                access = "authorized_partly"
            else:
                access = "authorized"
            d.update(enabled=enabled, configured=enabled, authorized_channels=n_ok, authorization_records=n_rows,
                     owned_channels=owned_total, last_verified=last.isoformat() if last else None, access=access,
                     note=("Authorized means signed in and re-verified within "
                           f"{VERIFY_WITHIN_DAYS} days; it is not proof that today's API call will succeed."))
        d.update(DETAILS.get(p.key, {}))
        _add_status_columns(d, p, session)
        if p.key in connectors:  # the provider-independent boundary; disabled until access exists
            d["connector"] = connectors[p.key]
        items.append(d)
    return {
        "items": items,
        "rules": [
            "Google Search demand is not YouTube search demand; never present one as the other.",
            "No search volume, keyword difficulty, RPM or growth figure is produced by this app.",
            "A provider marked not_connected has no code that calls it.",
        ],
        "docs": "docs/RESEARCH_PROVIDERS.md",
    }


def _add_status_columns(d: dict, p: ProviderInfo, session) -> None:
    """Fill configuration, authorization and connection status and the last verified call as separate
    columns (P4). Connection is "verified" only when a call that succeeded is on record."""
    access = d["access"]
    last = None
    if p.key == "youtube_data_api":
        d["configuration_status"] = "configured" if d.get("configured") else (
            "not configured" if "configured" in d else "unknown")
        d["authorization_status"] = "not needed (API key)"
        last = d.get("last_successful_call")
    elif p.key == "youtube_analytics_own":
        d["configuration_status"] = "flag on" if d.get("enabled") else "flag off"
        d["authorization_status"] = {
            "off_by_flag": "not authorized", "enabled_not_authorized": "not authorized",
            "authorized_partly": f"{d.get('authorized_channels', 0)} of {d.get('owned_channels', 3)} channels",
            "authorized": "all owned channels"}.get(access, "unknown")
        if session is not None and d.get("enabled"):
            last = _iso(_own_last_success(session))
        d["last_successful_call"] = last
    elif access == "manual_only":
        d["configuration_status"] = "manual source"
        d["authorization_status"] = "not applicable"
    else:
        d["configuration_status"] = "not configured"
        d["authorization_status"] = "no access granted"
    if access == "manual_only":
        d["connection_status"] = "no connection (you read it yourself)"
    elif last:
        d["connection_status"] = "verified (a call succeeded)"
    elif access in ("not_connected",):
        d["connection_status"] = "not connected (no code calls it)"
    else:
        d["connection_status"] = "not verified (no successful call on record)"
    d["last_verified_successful_call"] = last
    src = EVIDENCE_SOURCE_FOR.get(p.key)
    if src and session is not None:
        when, n = _last_recorded(session, src)
        d["recorded_by_you"] = {"source_type": src, "rows": int(n or 0), "latest_reading": _iso(when)}
