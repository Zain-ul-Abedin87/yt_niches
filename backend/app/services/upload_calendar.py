"""Upload calendar: a channel's stored upload dates placed on month grids.

This is a different layout of raw publishedAt values, nothing more. It does not
count uploads, work out a cadence, an average gap or a "best day", and it marks
no day as better than another. Any of those would be a derived metric, which
stays off until Google approves it (docs/POLICY_COMPLIANCE.md).
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Video, utcnow

MONTH_CHOICES = (3, 6, 12)


@dataclass
class Upload:
    video: Video
    local_time: datetime


@dataclass
class CalendarDay:
    day: date
    in_month: bool
    uploads: list[Upload] = field(default_factory=list)


@dataclass
class CalendarMonth:
    year: int
    month: int
    weeks: list[list[CalendarDay]]

    @property
    def label(self) -> str:
        return f"{calendar.month_name[self.month]} {self.year}"


def _month_back(year: int, month: int, n: int) -> tuple[int, int]:
    i = year * 12 + (month - 1) - n
    return i // 12, i % 12 + 1


def upload_calendar(session: Session, channel_id: int, months: int = 6, offset_hours: float = 0,
                    now: datetime | None = None) -> list[CalendarMonth]:
    """The last `months` calendar months up to this month (newest first), local time = UTC + offset."""
    if months not in MONTH_CHOICES:
        months = 6
    shift = timedelta(hours=offset_hours)
    today = ((now or utcnow()) + shift).date()
    first_y, first_m = _month_back(today.year, today.month, months - 1)
    first_day = date(first_y, first_m, 1)
    by_day: dict[date, list[Upload]] = {}
    for v in session.scalars(select(Video).where(Video.channel_id == channel_id, Video.published_at.is_not(None))
                             .order_by(Video.published_at)):
        published = v.published_at if v.published_at.tzinfo else v.published_at.replace(tzinfo=timezone.utc)
        local = published + shift
        if first_day <= local.date() <= today:
            by_day.setdefault(local.date(), []).append(Upload(video=v, local_time=local))
    cal = calendar.Calendar(firstweekday=0)  # Monday first
    out: list[CalendarMonth] = []
    for k in range(months):
        y, m = _month_back(today.year, today.month, k)
        weeks = [[CalendarDay(day=d, in_month=d.month == m, uploads=by_day.get(d, []) if d.month == m else [])
                  for d in week] for week in cal.monthdatescalendar(y, m)]
        out.append(CalendarMonth(year=y, month=m, weeks=weeks))
    return out


def offset_label(offset_hours: float) -> str:
    if not offset_hours:
        return "UTC"
    sign = "+" if offset_hours > 0 else "-"
    h = abs(offset_hours)
    return f"UTC{sign}{int(h)}" + (f":{int(round((h % 1) * 60)):02d}" if h % 1 else "")
