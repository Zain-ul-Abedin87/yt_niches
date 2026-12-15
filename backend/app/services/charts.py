"""Geometry for the small raw-value line charts on channel pages.

Only plots values exactly as YouTube returned them on each collection day. Nothing here
computes growth, slopes, averages or any other derived figure: the only arithmetic is
placing each raw value on the drawing area (pixel positions), which the page then draws
as an inline SVG. The page shows the same numbers as text in its tables and tooltips.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

# Drawing area in SVG units; the SVG scales to its container width.
WIDTH, HEIGHT = 640, 200
PAD_L, PAD_R, PAD_T, PAD_B = 12, 12, 26, 40


@dataclass
class Point:
    day: date
    value: int
    x: float
    y: float


@dataclass
class LineChart:
    title: str
    points: list[Point] = field(default_factory=list)
    lo: int = 0
    hi: int = 0
    width: int = WIDTH
    height: int = HEIGHT
    baseline_y: float = HEIGHT - PAD_B
    top_y: float = PAD_T

    @property
    def path(self) -> str:
        return " ".join(f"{p.x:.1f},{p.y:.1f}" for p in self.points)

    @property
    def area(self) -> str:
        if not self.points:
            return ""
        first, last = self.points[0], self.points[-1]
        return (f"{first.x:.1f},{self.baseline_y:.1f} {self.path} "
                f"{last.x:.1f},{self.baseline_y:.1f}")

    @property
    def latest(self) -> Point | None:
        return self.points[-1] if self.points else None


def daily_series(snapshots, attr: str) -> list[tuple[date, int]]:
    """One raw value per collection day (the later record if collected twice that day)."""
    by_day: dict[date, tuple] = {}
    for s in snapshots:
        value = getattr(s, attr)
        if value is None or (attr == "subscriber_count" and s.subscriber_count_hidden):
            continue
        day = s.collected_at.date()
        if day not in by_day or s.collected_at >= by_day[day][0]:
            by_day[day] = (s.collected_at, value)
    return [(d, by_day[d][1]) for d in sorted(by_day)]


def line_chart(title: str, series: list[tuple[date, int]]) -> LineChart:
    chart = LineChart(title=title)
    if not series:
        return chart
    values = [v for _, v in series]
    lo, hi = min(values), max(values)
    chart.lo, chart.hi = lo, hi
    inner_w = WIDTH - PAD_L - PAD_R
    inner_h = HEIGHT - PAD_T - PAD_B
    n = len(series)
    for i, (day, value) in enumerate(series):
        x = PAD_L + (inner_w * i / (n - 1) if n > 1 else inner_w / 2)
        # Flat series (all values equal) sit in the middle instead of on the axis.
        y = PAD_T + (inner_h * (hi - value) / (hi - lo) if hi != lo else inner_h / 2)
        chart.points.append(Point(day=day, value=value, x=x, y=y))
    return chart


def channel_charts(snapshots) -> list[LineChart]:
    """Subscribers and total views, each on its own chart (never two scales on one axis)."""
    snaps = sorted(snapshots, key=lambda s: s.collected_at)
    return [
        line_chart("Subscribers (public, rounded by YouTube)", daily_series(snaps, "subscriber_count")),
        line_chart("Total channel views", daily_series(snaps, "view_count")),
    ]
