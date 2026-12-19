"""Running watch items (Phase 4): the only place a watchlist touches the YouTube API.

Rules this module keeps, each tested with fake clients and throwaway databases:
- Opt-in. A scheduled run does nothing unless the owner switched scheduled watching on AND set a daily
  quota allowance above 0 (Automation settings, stored in app_settings). It is off by default. A manual run needs
  an allowance typed for that press.
- Quota first. Before each item, the most it can use is compared with what is left of the run's allowance and of
  today's YouTube budgets (the same buckets niche_refresh uses). Items that do not fit are skipped, not started.
- No AI. Nothing here calls Claude or any model; daily ideas made from the results are rules-based.
- No duplicates. A run is a "watch" research job; a second run while one is running is refused (JobAlreadyRunning),
  and a run left "running" for 6 hours (PC slept, process killed) is marked failed on the next start
  (collection._start_job), so a restart recovers on its own.
- Retries are limited. A scheduled run tries an item once per due window; after MAX_FAILURES failures in a row the
  item is paused and an alert says why. A manual press is never retried automatically.
- Safe cancellation. Stop (request_cancel) is checked between items, so the item in progress finishes cleanly.
- No Windows task is registered here. `cli watch-run` exists for a Task Scheduler entry the owner may add later.
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..collectors.quota import BUCKET, UNIT_COST, quota_day
from ..config import Settings
from ..models import AppSetting, QuotaUsage, ResearchGroup, ResearchJob, WatchItem, utcnow
from . import watchlist as W
from .collection import JobAlreadyRunning, _start_job, collect_tracked_channels
from .discovery import run_discovery

log = logging.getLogger(__name__)

JOB_TYPE = "watch"
SETTINGS_KEY = "watch:automation"
CANCEL_KEY = "watch:cancel"


# ----------------------------------------------------------------------------- opt-in settings
@dataclass
class AutomationSettings:
    enabled: bool = False
    daily_units: int = 0          # most quota units scheduled watching may use in one Pacific day
    changed_at: str = ""


def load_settings(session: Session) -> AutomationSettings:
    row = session.get(AppSetting, SETTINGS_KEY)
    if row is None or not row.value:
        return AutomationSettings()
    try:
        d = json.loads(row.value)
        return AutomationSettings(enabled=bool(d.get("enabled")), daily_units=max(0, int(d.get("daily_units") or 0)),
                                  changed_at=str(d.get("changed_at") or ""))
    except (ValueError, TypeError):
        return AutomationSettings()


def save_settings(session: Session, *, enabled: bool, daily_units: int, settings: Settings) -> AutomationSettings:
    daily_units = max(0, int(daily_units))
    if daily_units > settings.daily_quota_budget:
        raise W.WatchError(f"The allowance can't be more than your daily YouTube budget "
                           f"({settings.daily_quota_budget} units).")
    if enabled and daily_units == 0:
        raise W.WatchError("Set a daily quota allowance above 0 before switching scheduled watching on.")
    a = AutomationSettings(enabled=enabled, daily_units=daily_units, changed_at=utcnow().isoformat(timespec="seconds"))
    row = session.get(AppSetting, SETTINGS_KEY) or AppSetting(key=SETTINGS_KEY)
    row.value = json.dumps(asdict(a))
    session.merge(row)
    return a


def request_cancel(session: Session) -> None:
    row = session.get(AppSetting, CANCEL_KEY) or AppSetting(key=CANCEL_KEY)
    row.value = utcnow().isoformat()
    session.merge(row)
    session.commit()


def _cancel_requested(session: Session, since: datetime) -> bool:
    row = session.get(AppSetting, CANCEL_KEY)
    if row is None or not row.value:
        return False
    try:
        at = datetime.fromisoformat(row.value)
    except ValueError:
        return False
    at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    return at >= since


# ----------------------------------------------------------------------------- quota
def units_used_today(session: Session, now: datetime, bucket: str | None = None) -> int:
    endpoints = [e for e in UNIT_COST if bucket is None or BUCKET.get(e, "default") == bucket]
    if bucket == "search" or bucket is None:
        endpoints.append("search.list")
    total = session.scalar(select(func.coalesce(func.sum(QuotaUsage.units), 0)).where(
        QuotaUsage.quota_day == quota_day(now), QuotaUsage.endpoint.in_(set(endpoints))))
    return int(total or 0)


def watch_units_today(session: Session, now: datetime) -> int:
    """Units watch runs used this Pacific day (sum of their recorded spend)."""
    day = quota_day(now)
    total = 0
    for j in session.scalars(select(ResearchJob).where(ResearchJob.job_type == JOB_TYPE)
                             .order_by(ResearchJob.id.desc()).limit(200)):
        started = j.started_at if j.started_at.tzinfo else j.started_at.replace(tzinfo=timezone.utc)
        if quota_day(started) != day:
            continue
        try:
            total += int(json.loads(j.detail_json or "{}").get("units_used") or 0)
        except (ValueError, TypeError):
            pass
    return total


def budget_left(session: Session, settings: Settings, now: datetime) -> tuple[int, int]:
    """(search units left, other units left) of today's YouTube budgets."""
    search_used = units_used_today(session, now, "search")
    other_used = units_used_today(session, now) - search_used
    return (max(0, settings.search_daily_budget - search_used), max(0, settings.daily_quota_budget - other_used))


# ----------------------------------------------------------------------------- running
@dataclass
class ItemOutcome:
    item_id: int
    label: str
    status: str                 # succeeded | failed | skipped
    reason: str = ""
    new_results: int = 0
    units: int = 0


@dataclass
class WatchRunResult:
    status: str                 # succeeded | partial | failed | skipped | refused
    reason: str = ""
    job_id: int | None = None
    outcomes: list[ItemOutcome] = field(default_factory=list)
    units_used: int = 0
    allowance: int = 0
    cancelled: bool = False

    @property
    def summary(self) -> str:
        ok = sum(1 for o in self.outcomes if o.status == "succeeded")
        fail = sum(1 for o in self.outcomes if o.status == "failed")
        skip = sum(1 for o in self.outcomes if o.status == "skipped")
        if self.status in ("refused", "skipped") and not self.outcomes:
            return self.reason
        parts = [f"{ok} collected", f"{fail} failed", f"{skip} skipped", f"{self.units_used} quota units used"]
        return ", ".join(parts) + (" (stopped when you pressed Stop)" if self.cancelled else "")


def due_items(session: Session, now: datetime) -> list[WatchItem]:
    return [i for i in session.scalars(select(WatchItem).where(WatchItem.paused.is_(False)))
            if W.is_due(i, now) and i.consecutive_failures < W.MAX_FAILURES]


def _run_one(session: Session, client, settings: Settings, item: WatchItem, queries, *, manual: bool) -> ItemOutcome:
    out = ItemOutcome(item.id, item.label, "succeeded")
    if item.kind == "channel":
        r = collect_tracked_channels(session, client, channel_ids=[item.channel_id],
                                     recent_uploads=settings.recent_uploads_per_channel,
                                     retention_days=settings.snapshot_retention_days)
        out.new_results = r.new_videos
        if r.status == "failed" or (r.errors and not r.channels_scanned):
            out.status, out.reason = "failed", "; ".join(r.errors)[:500] or "collection failed"
        elif r.errors:
            out.reason = "; ".join(r.errors)[:500]
        return out
    r = run_discovery(session, client, query_ids=[q.id for q in queries], force=False)
    out.new_results = r.hits_recorded
    if r.status == "failed" or (r.errors and not r.queries_run):
        out.status, out.reason = "failed", "; ".join(r.errors)[:500] or "search failed"
    elif r.queries_skipped and not r.queries_run:
        out.status = "skipped"
        out.reason = "Already searched in the last 20 hours, so it was not repeated (no quota used)."
    elif r.errors:
        out.reason = "; ".join(r.errors)[:500]
    return out


def run_watches(session: Session, client, settings: Settings, *, now: datetime | None = None,
                item_ids: list[int] | None = None, group: ResearchGroup | None = None,
                allowance_units: int | None = None, scheduled: bool = False) -> WatchRunResult:
    """scheduled=True: the due items, within the saved daily allowance, only when scheduled watching is on.
    scheduled=False: the given items of this research group, within allowance_units typed for this press."""
    from . import alerts as A
    now = now or utcnow()
    if scheduled:
        auto = load_settings(session)
        if not auto.enabled or auto.daily_units <= 0:
            return WatchRunResult("skipped", "Scheduled watching is off (switch it on with a daily quota "
                                             "allowance on the Watchlist page).")
        allowance = max(0, auto.daily_units - watch_units_today(session, now))
        if allowance <= 0:
            return WatchRunResult("skipped", f"Today's watching allowance of {auto.daily_units} units is used up.")
    else:
        allowance = int(allowance_units or 0)
        if allowance <= 0:
            return WatchRunResult("refused", "Type how many quota units this run may use (above 0) first.")
    if client is None:
        return WatchRunResult("refused", "No YouTube API key is set, so nothing can be collected. No quota was used.")

    try:
        job = _start_job(session, JOB_TYPE)
    except JobAlreadyRunning as exc:
        return WatchRunResult("refused", f"Another watch run is in progress ({exc}). Nothing was started.")
    res = WatchRunResult("running", job_id=job.id, allowance=allowance)
    started = utcnow()
    try:
        if scheduled:
            chosen = due_items(session, now)
        else:
            gkey = W.group_key(group)
            chosen = [i for i in session.scalars(select(WatchItem).where(WatchItem.id.in_(item_ids or [-1])))
                      if i.group_key == gkey]
        left = allowance
        for item in chosen:
            if _cancel_requested(session, started):
                res.cancelled = True
                break
            if item.paused:
                res.outcomes.append(ItemOutcome(item.id, item.label, "skipped", "Paused."))
                continue
            queries = W.queries_of(session, item)
            why = W.blocked_reason(session, item, queries)
            if why:
                res.outcomes.append(ItemOutcome(item.id, item.label, "skipped", why))
                continue
            su, ou = W.estimate_units(session, item, settings)
            s_left, o_left = budget_left(session, settings, utcnow())
            if su + ou > left:
                res.outcomes.append(ItemOutcome(item.id, item.label, "skipped",
                                                f"Needs up to {su + ou} units; {left} left of this run's allowance."))
                continue
            if su > s_left or ou > o_left:
                res.outcomes.append(ItemOutcome(item.id, item.label, "skipped",
                                                "Not enough of today's YouTube quota left (budgets on the Quota page)."))
                continue
            before = units_used_today(session, utcnow())
            item.last_attempt_at = utcnow()
            try:
                out = _run_one(session, client, settings, item, queries, manual=not scheduled)
            except JobAlreadyRunning as exc:
                session.rollback()
                out = ItemOutcome(item.id, item.label, "skipped", f"Another collection is running ({exc}).")
            except Exception as exc:   # recorded on the item and the job, never swallowed silently
                session.rollback()
                log.exception("watch item failed")
                out = ItemOutcome(item.id, item.label, "failed", repr(exc)[:500])
            item = session.get(WatchItem, out.item_id) or item
            out.units = max(0, units_used_today(session, utcnow()) - before)
            left -= out.units
            res.units_used += out.units
            if out.status == "succeeded":
                item.last_success_at = utcnow()
                item.last_new_results = out.new_results
                item.last_error = None
                item.consecutive_failures = 0
            elif out.status == "failed":
                item.last_error = out.reason
                item.consecutive_failures = (item.consecutive_failures or 0) + 1
                if scheduled and item.consecutive_failures >= W.MAX_FAILURES:
                    item.paused = True
                    out.reason += f" Paused after {W.MAX_FAILURES} failed runs in a row."
            res.outcomes.append(out)
            session.commit()
        failed = sum(1 for o in res.outcomes if o.status == "failed")
        done = sum(1 for o in res.outcomes if o.status == "succeeded")
        if not res.outcomes:
            res.status, res.reason = "succeeded", "Nothing was due."
        elif failed and not done:
            res.status = "failed"
        elif failed:
            res.status = "partial"
        else:
            res.status = "succeeded"
    except Exception as exc:
        session.rollback()
        res.status, res.reason = "failed", repr(exc)[:500]
        log.exception("watch run failed")
    finally:
        j = session.get(ResearchJob, res.job_id)
        if j is not None:
            j.status = res.status
            j.finished_at = utcnow()
            j.items_processed = len(res.outcomes)
            j.error_summary = "\n".join(f"{o.label}: {o.reason}" for o in res.outcomes if o.status == "failed") or (
                res.reason if res.status == "failed" else None)
            j.detail_json = json.dumps({"units_used": res.units_used, "allowance": allowance, "scheduled": scheduled,
                                        "cancelled": res.cancelled,
                                        "outcomes": [asdict(o) for o in res.outcomes]})
        session.commit()
        try:
            A.refresh_alerts(session, settings, now=utcnow())
            session.commit()
        except Exception:
            session.rollback()
            log.exception("alert refresh after watch run failed")
    return res


def recent_runs(session: Session, limit: int = 10) -> list[dict]:
    out = []
    for j in session.scalars(select(ResearchJob).where(ResearchJob.job_type == JOB_TYPE)
                             .order_by(ResearchJob.id.desc()).limit(limit)):
        try:
            d = json.loads(j.detail_json or "{}")
        except ValueError:
            d = {}
        out.append({"id": j.id, "status": j.status, "started_at": j.started_at, "finished_at": j.finished_at,
                    "units_used": d.get("units_used", 0), "scheduled": d.get("scheduled", False),
                    "outcomes": d.get("outcomes", []), "error": j.error_summary})
    return out


def running_job(session: Session) -> ResearchJob | None:
    return session.scalar(select(ResearchJob).where(ResearchJob.job_type == JOB_TYPE, ResearchJob.status == "running"))
