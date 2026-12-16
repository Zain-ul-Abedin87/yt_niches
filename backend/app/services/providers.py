"""Research providers: what each external source measures and whether the owner has access.

No connector is built here on purpose. Only the YouTube Data API (and, behind its own off-by-default flag,
the owner's own YouTube Analytics/Reporting data) is connected. Everything else stays "not connected" until
the owner has been granted access through the provider's official programme; only then is a connector
written against the documented interface. See docs/RESEARCH_PROVIDERS.md for the application steps.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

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
    access: str          # connected | off_by_flag | not_connected | manual_only
    how_to_get_access: str
    cost: str
    used_by_app: str


PROVIDERS: tuple[ProviderInfo, ...] = (
    ProviderInfo(
        key="youtube_data_api", name="YouTube Data API v3",
        measures="Public channel and video details, search results, comment threads (raw, as YouTube returns them).",
        demand_type=NONE, official_docs="https://developers.google.com/youtube/v3",
        access="connected", how_to_get_access="Already set up with your API key.",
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


def providers_status(settings=None) -> dict:
    items = []
    for p in PROVIDERS:
        d = asdict(p)
        if p.key == "youtube_analytics_own" and settings is not None:
            d["access"] = "connected" if getattr(settings, "own_analytics_enabled", False) else "off_by_flag"
        if p.key == "youtube_data_api" and settings is not None and not getattr(settings, "youtube_api_key", ""):
            d["access"] = "not_configured"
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
