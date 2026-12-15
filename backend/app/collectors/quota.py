"""YouTube Data API quota accounting.

Unit costs per Google's "Quota Calculator"
(https://developers.google.com/youtube/v3/determine_quota_cost).
The quota day resets at midnight Pacific Time.

Verified 2026-12-14 against the Quota Calculator (page last updated
2026-12-03): "default quota allocation of 100 search.list calls, 100
videos.insert calls, and 10,000 units per day combined for all other
endpoints" and search.list's "quota cost is 1 per call" in its own bucket.
All requests, including invalid ones, cost at least one point.
"""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from ..db import session_scope
from ..models import QuotaUsage

PACIFIC = ZoneInfo("America/Los_Angeles")

UNIT_COST: dict[str, int] = {
    "channels.list": 1,
    "videos.list": 1,
    "playlistItems.list": 1,
    "commentThreads.list": 1,
    "channelSections.list": 1,
    "videoCategories.list": 1,
    "search.list": 1,  # own bucket, 100/day default; overridable in settings
}

# Endpoints charged to a bucket other than the default one.
BUCKET: dict[str, str] = {"search.list": "search"}


class QuotaBudgetExceeded(RuntimeError):
    """Our own self-imposed ceiling was hit (checked before calling Google)."""


class QuotaExhaustedByGoogle(RuntimeError):
    """Google returned quotaExceeded; nothing more can run until midnight PT."""


def quota_day(now: datetime | None = None) -> date:
    return (now or datetime.now(PACIFIC)).astimezone(PACIFIC).date()


class QuotaTracker:
    def __init__(self, daily_budget: int, search_daily_budget: int = 100, search_unit_cost: int = 1):
        self.budgets = {"default": daily_budget, "search": search_daily_budget}
        self.costs = dict(UNIT_COST, **{"search.list": search_unit_cost})

    @property
    def daily_budget(self) -> int:
        return self.budgets["default"]

    def _endpoints_in(self, bucket: str) -> list[str]:
        return [e for e in self.costs if BUCKET.get(e, "default") == bucket]

    def used_today(self, bucket: str = "default") -> int:
        with session_scope() as s:
            total = s.scalar(
                select(func.coalesce(func.sum(QuotaUsage.units), 0)).where(
                    QuotaUsage.quota_day == quota_day(),
                    QuotaUsage.endpoint.in_(self._endpoints_in(bucket)),
                )
            )
            return int(total or 0)

    def remaining_today(self, bucket: str = "default") -> int:
        return max(0, self.budgets[bucket] - self.used_today(bucket))

    def ensure_available(self, endpoint: str) -> None:
        bucket = BUCKET.get(endpoint, "default")
        cost = self.costs[endpoint]
        used = self.used_today(bucket)
        if used + cost > self.budgets[bucket]:
            raise QuotaBudgetExceeded(
                f"{endpoint} costs {cost} units; '{bucket}' budget {self.budgets[bucket]}, "
                f"already used {used} today (PT)."
            )

    def record(self, endpoint: str) -> int:
        cost = self.costs[endpoint]
        day = quota_day()
        with session_scope() as s:
            row = s.scalar(
                select(QuotaUsage).where(QuotaUsage.quota_day == day, QuotaUsage.endpoint == endpoint)
            )
            if row is None:
                row = QuotaUsage(quota_day=day, endpoint=endpoint, calls=0, units=0)
                s.add(row)
            row.calls += 1
            row.units += cost
        return cost
