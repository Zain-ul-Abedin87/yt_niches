"""Milestone G: keep one niche's research up to date without Windows Task Scheduler.

Reuses what exists: a niche's saved searches (DiscoveryQuery rows found by niche_radar._queries_for), their
manual/daily/weekly schedule, the 20-hour repeat guard and DUE_AFTER windows in discovery.py, and the quota
buckets in collectors/quota.py. Nothing here calls YouTube. `refresh_plan` only reads the database and
estimates quota; `set_schedule` changes the schedule of the niche's saved searches (no quota); the run itself
goes through discovery.run_discovery with only the searches the plan lists, so a run is never wider than the
estimate shown to the owner.

The estimate is an upper bound worked out from the unit costs the app is configured with (YTI_SEARCH_UNIT_COST
and the per-endpoint costs in collectors/quota.py): one search.list call per saved search in the search bucket,
and at most ceil(results / 50) channels.list calls plus ceil(results / 50) videos.list calls in the default
bucket, where results is the sum of the searches' max_results. The real figure is usually lower because
channels and videos already stored or seen in the same run are not fetched twice.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..collectors.quota import BUCKET, UNIT_COST, quota_day
from ..config import Settings
from ..models import DiscoveryHit, DiscoveryQuery, QuotaUsage, ResearchJob
from .discovery import DUE_AFTER, SCHEDULES
from .niche_radar import Category, _queries_for

REPEAT_GUARD = DUE_AFTER["daily"]  # run_discovery skips a search that ran within this window unless forced
PAGE = 50  # channels.list and videos.list take up to 50 ids per call
HISTORY = 5

SCHEDULE_TEXT = {"manual": "Only when you press Run", "daily": "Every day", "weekly": "Every week"}
STATE_TEXT = {
    "never": "Never run",
    "ready": "Can run now",
    "due": "Due by its schedule",
    "recent": "Ran in the last 20 hours",
    "off": "Turned off",
}


def _aware(ts: datetime | None) -> datetime | None:
    if ts is None:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


@dataclass
class SearchState:
    query: DiscoveryQuery
    state: str
    last_run_at: datetime | None
    next_due_at: datetime | None   # only for daily/weekly searches
    last_results: int              # results the last run of this search recorded (0 when never run)

    @property
    def state_text(self) -> str:
        return STATE_TEXT[self.state]

    @property
    def runnable(self) -> bool:
        return self.state in ("never", "ready", "due")


@dataclass
class QuotaEstimate:
    search_calls: int
    search_units: int
    default_units_max: int
    search_left: int
    default_left: int
    search_budget: int
    default_budget: int

    @property
    def fits(self) -> bool:
        return self.search_units <= self.search_left and self.default_units_max <= self.default_left


@dataclass
class RunRecord:
    job_id: int
    started_at: datetime
    status: str
    searches: list[str]
    results: int                       # whole run, every search in it (from the job record)
    new_channels: int                  # whole run
    errors: str | None
    niche_results: int | None = None   # stored results of this niche's searches in that run
    niche_new_channels: int | None = None  # of the run's new channels, those this niche's searches found
    other_searches: int = 0            # searches in the run that are not this niche's


@dataclass
class RefreshPlan:
    category: Category
    searches: list[SearchState]
    estimate: QuotaEstimate
    last_researched: datetime | None
    unsaved_seeds: list[str]
    history: list[RunRecord] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def to_run(self) -> list[SearchState]:
        return [s for s in self.searches if s.runnable]

    def age_days(self, now: datetime) -> int | None:
        if self.last_researched is None:
            return None
        return max(0, (now - self.last_researched).days)


def _used_today(session: Session, bucket: str, now: datetime) -> int:
    endpoints = [e for e in UNIT_COST if BUCKET.get(e, "default") == bucket]
    total = session.scalar(select(func.coalesce(func.sum(QuotaUsage.units), 0)).where(
        QuotaUsage.quota_day == quota_day(now), QuotaUsage.endpoint.in_(endpoints)))
    return int(total or 0)


def estimate(session: Session, queries: list[DiscoveryQuery], settings: Settings,
             now: datetime | None = None) -> QuotaEstimate:
    """Worst-case quota for running these saved searches once, against what is left today (Pacific day)."""
    now = now or datetime.now(timezone.utc)
    results = sum(max(1, min(50, q.max_results or 25)) for q in queries)
    pages = math.ceil(results / PAGE) if results else 0
    default_max = pages * UNIT_COST["channels.list"] + pages * UNIT_COST["videos.list"]
    search_budget, default_budget = settings.search_daily_budget, settings.daily_quota_budget
    return QuotaEstimate(
        search_calls=len(queries), search_units=len(queries) * settings.search_unit_cost,
        default_units_max=default_max,
        search_left=max(0, search_budget - _used_today(session, "search", now)),
        default_left=max(0, default_budget - _used_today(session, "default", now)),
        search_budget=search_budget, default_budget=default_budget)


def _state(q: DiscoveryQuery, now: datetime) -> tuple[str, datetime | None]:
    last = _aware(q.last_run_at)
    nxt = last + DUE_AFTER[q.schedule] if last is not None and q.schedule in DUE_AFTER else None
    if not q.enabled or q.created_by != "user":
        return "off", nxt
    if last is None:
        return "never", nxt
    if now - last < REPEAT_GUARD:
        return "recent", nxt
    if nxt is not None and now >= nxt:
        return "due", nxt
    return "ready", nxt


def _last_results(session: Session, queries: list[DiscoveryQuery]) -> dict[int, int]:
    out: dict[int, int] = {}
    for q in queries:
        last = session.scalar(select(func.max(DiscoveryHit.observed_at)).where(DiscoveryHit.query_id == q.id))
        if last is None:
            continue
        out[q.id] = int(session.scalar(select(func.count(DiscoveryHit.id)).where(
            DiscoveryHit.query_id == q.id, DiscoveryHit.observed_at == last)) or 0)
    return out


def _history(session: Session, queries) -> list[RunRecord]:
    """Recent discovery runs that ran at least one of this niche's searches (read from the job record).
    A run can include other niches' searches too, so the run-wide totals stay labelled as such and the
    niche's own share is counted from the stored results (DiscoveryHit.job_id and query_id). Results older
    than the retention period are deleted, so the niche's share is shown as unknown when none remain."""
    texts = {q.query_text for q in queries}
    ids = [q.id for q in queries]
    out: list[RunRecord] = []
    jobs = session.scalars(select(ResearchJob).where(ResearchJob.job_type == "discovery")
                           .order_by(ResearchJob.started_at.desc()).limit(200))
    for job in jobs:
        try:
            detail = json.loads(job.detail_json or "{}")
        except ValueError:
            continue
        ran = list(detail.get("queries_run") or [])
        mine = [t for t in ran if t in texts]
        if not mine:
            continue
        new_ids = set(detail.get("new_channel_ids") or [])
        rec = RunRecord(job.id, _aware(job.started_at), job.status, mine,
                        int(detail.get("hits_recorded") or 0), len(new_ids), job.error_summary,
                        other_searches=len(ran) - len(mine))
        rows = session.execute(select(DiscoveryHit.youtube_channel_id).where(
            DiscoveryHit.job_id == job.id, DiscoveryHit.query_id.in_(ids))).all() if ids else []
        if rows:
            rec.niche_results = len(rows)
            rec.niche_new_channels = len({c for (c,) in rows} & new_ids)
        out.append(rec)
        if len(out) >= HISTORY:
            break
    return out


def refresh_plan(session: Session, cat: Category, group, settings: Settings,
                 now: datetime | None = None) -> RefreshPlan:
    now = now or datetime.now(timezone.utc)
    queries = sorted(_queries_for(session, cat, group), key=lambda q: (q.query_text.lower(), q.id))
    counts = _last_results(session, queries)
    states = []
    for q in queries:
        st, nxt = _state(q, now)
        states.append(SearchState(q, st, _aware(q.last_run_at), nxt, counts.get(q.id, 0)))
    runnable = [s.query for s in states if s.runnable]
    saved = {" ".join(q.query_text.lower().split()) for q in queries}
    unsaved = [s for s in cat.all_seeds() if " ".join(s.lower().split()) not in saved]
    last = max((s.last_run_at for s in states if s.last_run_at), default=None)
    plan = RefreshPlan(cat, states, estimate(session, runnable, settings, now), last, unsaved,
                       _history(session, queries))
    if not queries:
        plan.notes.append("This niche has no saved searches yet. Save a seed as a search on the niche page first; "
                          "saving runs nothing.")
    if any(s.query.schedule != "manual" for s in states):
        plan.notes.append("Daily and weekly searches run by themselves only when the daily research job runs "
                          "(the 'daily' command or a Windows scheduled task you set up). Nothing is scheduled "
                          "in Windows by this page.")
    plan.notes.append(f"Search results older than {settings.snapshot_retention_days} days are deleted by the "
                      "retention rule, so a niche that isn't run again slowly empties.")
    return plan


def set_schedule(session: Session, cat: Category, group, schedule: str) -> int:
    """Set manual/daily/weekly on every saved search of this niche (inside the chosen group). No quota."""
    if schedule not in SCHEDULES:
        raise ValueError(f"Schedule must be one of: {', '.join(SCHEDULES)}.")
    n = 0
    for q in _queries_for(session, cat, group):
        if q.schedule != schedule:
            q.schedule = schedule
            n += 1
    session.commit()
    return n


def runnable_ids(plan: RefreshPlan) -> list[int]:
    return [s.query.id for s in plan.to_run]
