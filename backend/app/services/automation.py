"""The scheduled daily run. Each step is independent: one failing step is recorded and
the others still run (status "partial"). Runs only while the PC is on and the Windows
task fires; nothing here runs in the background otherwise.

Each run is recorded as a "daily" job. That record is also the lock: a second run while
one is in progress is refused (a run left "running" for 6 hours, because the PC slept or
the process was killed, is marked failed and no longer blocks). `daily_status` tells the
scheduled task's later triggers whether today's run still needs doing: nothing if a run
succeeded today, otherwise another try, at most MAX_RUNS_PER_DAY a day. A retry repeats
only work that is still due: channels collected in the last 20 hours are skipped by
collection, searches run in the last 20 hours by discovery, and each report is built once
per local day."""
from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..collectors.youtube_client import YouTubeClient
from ..config import Settings
from ..models import Report, ResearchJob
from .backup import compact_database
from .collection import STALE_JOB_AFTER, JobAlreadyRunning, _start_job, collect_tracked_channels, enforce_retention
from .discovery import due_queries, refresh_observed_channels, run_discovery
from .reports import build_report

log = logging.getLogger(__name__)


API_STEPS = ("collect", "refresh_observed", "discover")
NO_KEY = "no YouTube API key (set YTI_YOUTUBE_API_KEY in .env); this step needs the API"
DAILY_JOB = "daily"
MAX_RUNS_PER_DAY = 3


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def local_day_start(settings: Settings, now: datetime) -> datetime:
    """Start of the owner's local day (YTI_LOCAL_UTC_OFFSET_HOURS), in UTC."""
    offset = timedelta(hours=settings.local_utc_offset_hours)
    local_now = now + offset
    return local_now.replace(hour=0, minute=0, second=0, microsecond=0) - offset


def daily_status(session: Session, settings: Settings, now: datetime | None = None) -> tuple[bool, str]:
    """(needed, reason): whether a daily run should start now."""
    now = now or datetime.now(timezone.utc)
    start = local_day_start(settings, now)
    recent = session.scalars(select(ResearchJob).where(ResearchJob.job_type == DAILY_JOB)
                             .order_by(ResearchJob.id.desc()).limit(20))
    jobs = sorted((j for j in recent if start <= _aware(j.started_at) <= now), key=lambda j: _aware(j.started_at))
    for j in jobs:
        if j.status == "succeeded":
            return False, f"today's run #{j.id} succeeded (started {_aware(j.started_at):%Y-%m-%d %H:%M} UTC)"
    for j in jobs:
        if j.status == "running" and now - _aware(j.started_at) < STALE_JOB_AFTER:
            return False, f"run #{j.id} is still in progress (started {_aware(j.started_at):%Y-%m-%d %H:%M} UTC)"
    if len(jobs) >= MAX_RUNS_PER_DAY:
        return False, (f"{len(jobs)} runs today already, none fully succeeded; not trying again until "
                       "tomorrow (see Automation for the errors)")
    if not jobs:
        return True, "no run yet today"
    last = jobs[-1]
    return True, f"trying again: run #{last.id} ended {last.status!r}"


def run_daily(session: Session, client: YouTubeClient | None, settings: Settings, *, weekly_report: bool = False,
              now: datetime | None = None) -> dict:
    """client=None (no API key) still runs the 30-day retention, the reports and compaction;
    the API steps are recorded as failed. Raises JobAlreadyRunning if another run is in progress."""
    job = _start_job(session, DAILY_JOB)
    try:
        out = _run_daily(session, client, settings, weekly_report=weekly_report, now=now)
    except BaseException as exc:  # crash or Ctrl+C: don't leave the run looking "in progress"
        session.rollback()
        job.status, job.finished_at = "failed", datetime.now(timezone.utc)
        job.error_summary = f"stopped: {type(exc).__name__}: {exc}"[:2000]
        session.commit()
        raise
    job.status = out["status"]
    job.finished_at = datetime.now(timezone.utc)
    job.items_processed = sum(1 for v in out["steps"].values() if v.get("status") == "succeeded")
    errors = [f"{k}: {v.get('error')}" for k, v in out["steps"].items() if v.get("status") == "failed"]
    job.error_summary = "; ".join(errors)[:2000] or None
    job.detail_json = json.dumps({k: v.get("status") for k, v in out["steps"].items()})
    session.commit()
    out["job_id"] = job.id
    return out


def _run_daily(session: Session, client: YouTubeClient | None, settings: Settings, *, weekly_report: bool,
               now: datetime | None) -> dict:
    now = now or datetime.now(timezone.utc)
    out: dict = {"steps": {}, "reports": [], "status": "succeeded",
                 "notifications": "in-app alerts only; no e-mail or push integration is connected"}

    def step(name, fn):
        try:
            out["steps"][name] = fn()
        except Exception as exc:  # recorded, next step still runs
            session.rollback()
            out["steps"][name] = {"status": "failed", "error": str(exc)}
            log.exception("daily step failed", extra={"data": {"step": name}})

    # The 30-day rule first, with no API call, so it holds even when every API step fails.
    def retention():
        r = enforce_retention(session, settings.snapshot_retention_days)
        session.commit()
        from .live_check import purge_old_files  # the live check's own files follow the same rule
        r["live_check_files_deleted"] = purge_old_files(days=settings.snapshot_retention_days)
        return {"status": "succeeded", **r}
    step("retention", retention)

    def needs_api(fn):
        def run():
            if client is None:
                return {"status": "failed", "error": NO_KEY}
            return fn()
        return run

    step("collect", needs_api(lambda: asdict(collect_tracked_channels(
        session, client, recent_uploads=settings.recent_uploads_per_channel,
        retention_days=settings.snapshot_retention_days))))
    step("refresh_observed", needs_api(
        lambda: {"status": "succeeded", "channels": refresh_observed_channels(session, client)}))

    new_channels: list[str] = []
    if settings.automation_discovery_enabled:
        def discover():
            due = due_queries(session, now)[: settings.discovery_max_queries_per_run]
            if not due:
                return {"status": "succeeded", "note": "no scheduled queries due"}
            r = run_discovery(session, client, query_ids=[q.id for q in due], now=now)
            new_channels.extend(r.new_channel_ids)
            return asdict(r)
        step("discover", needs_api(discover))
    else:
        out["steps"]["discover"] = {"status": "skipped", "note": "YTI_AUTOMATION_DISCOVERY_ENABLED=false"}

    local_now = now + timedelta(hours=settings.local_utc_offset_hours)
    day_start_utc = local_day_start(settings, now)

    wanted = ["daily_research"]
    if new_channels:
        wanted.append("emerging_discovery")
    if weekly_report or local_now.weekday() == settings.weekly_report_weekday:
        wanted += ["weekly_competitor", "quota"]
    for rtype in wanted:
        if rtype != "emerging_discovery":  # new channels are new news; the others are one per local day
            done = session.scalar(select(Report.id).where(
                Report.report_type == rtype, Report.created_at >= day_start_utc).limit(1))
            if done is not None:
                out["steps"][f"report:{rtype}"] = {"status": "succeeded", "report_id": done,
                                                   "note": "already built today; not built again"}
                continue

        def make(rtype=rtype):
            r = build_report(session, rtype)
            session.commit()
            out["reports"].append({"id": r.id, "type": rtype})
            return {"status": "succeeded", "report_id": r.id}
        step(f"report:{rtype}", make)

    # Make the retention deletions physical (free pages, WAL).
    def compact():
        session.commit()
        return compact_database(session.get_bind())
    step("compact", compact)

    def bad(v):
        return isinstance(v, dict) and v.get("status") in ("failed", "partial")
    if any(bad(v) for v in out["steps"].values()):
        out["status"] = "partial"
    def idle(v):  # succeeded without calling the API (nothing due, nothing to observe)
        return v.get("status") == "succeeded" and (v.get("channels") == 0 or "note" in v)
    api = [v for k in API_STEPS if isinstance(v := out["steps"].get(k), dict)
           and v.get("status") != "skipped" and not idle(v)]
    if out["steps"]["retention"].get("status") == "failed" or (
            api and all(isinstance(v, dict) and v.get("status") == "failed" for v in api)):
        out["status"] = "failed"  # nothing reached YouTube (dead key, network), or the 30-day rule failed
    return out
