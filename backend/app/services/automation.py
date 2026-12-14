"""The scheduled daily run. Each step is independent: one failing step is recorded and
the others still run (status "partial"). Runs only while the PC is on and the Windows
task fires; nothing here runs in the background otherwise."""
from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..collectors.youtube_client import YouTubeClient
from ..config import Settings
from ..models import Report
from .backup import compact_database
from .collection import collect_tracked_channels, enforce_retention
from .discovery import due_queries, refresh_observed_channels, run_discovery
from .reports import build_report

log = logging.getLogger(__name__)


API_STEPS = ("collect", "refresh_observed", "discover")
NO_KEY = "no YouTube API key (set YTI_YOUTUBE_API_KEY in .env); this step needs the API"


def run_daily(session: Session, client: YouTubeClient | None, settings: Settings, *, weekly_report: bool = False,
              now: datetime | None = None) -> dict:
    """client=None (no API key) still runs the 30-day retention, the reports and compaction;
    the API steps are recorded as failed."""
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

    offset = timedelta(hours=settings.local_utc_offset_hours)
    local_now = now + offset
    day_start_utc = (local_now.replace(hour=0, minute=0, second=0, microsecond=0) - offset)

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
