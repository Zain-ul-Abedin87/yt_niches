"""Wire settings into a ready-to-use client."""
from __future__ import annotations

from ..collectors.quota import QuotaTracker
from ..collectors.youtube_client import YouTubeClient
from ..config import Settings, get_settings


def build_quota(settings: Settings | None = None) -> QuotaTracker:
    s = settings or get_settings()
    return QuotaTracker(s.daily_quota_budget, s.search_daily_budget, s.search_unit_cost)


def build_client(settings: Settings | None = None) -> YouTubeClient:
    s = settings or get_settings()
    return YouTubeClient(s.youtube_api_key, build_quota(s))
