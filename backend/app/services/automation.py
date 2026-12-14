"""The scheduled daily run. Each step is independent: one failing step is recorded and
the others still run (status "partial"). Runs only while the PC is on and the Windows
task fires; nothing here runs in the background otherwise."""
from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from ..collectors.youtube_client import YouTubeClient
from ..config import Settings
from .backup import compact_database
from .collection import collect_tracked_channels
from .discovery import due_queries, refresh_observed_channels, run_discovery
from .reports import build_report

log = logging.getLogger(__name__)


def run_daily(session: Session, client: YouTubeClient, settings: Settings, *, weekly_report: bool = False,
              now: datetime | None = None) -> dict:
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

    step("collect", lambda: asdict(collect_tracked_channels(
        session, client, recent_uploads=settings.recent_uploads_per_channel,
        retention_days=settings.snapshot_retention_days)))
    step("refresh_observed", lambda: {"status": "succeeded", "channels": refresh_observed_channels(session, client)})

    new_channels: list[str] = []
    if settings.automation_discovery_enabled:
        def discover():
            due = due_queries(session, now)[: settings.discovery_max_queries_per_run]
            if not due:
                return {"status": "succeeded", "note": "no scheduled queries due"}
            r = run_discovery(session, client, query_ids=[q.id for q in due], now=now)
            new_channels.extend(r.new_channel_ids)
            return asdict(r)
        step("discover", discover)
    else:
        out["steps"]["discover"] = {"status": "skipped", "note": "YTI_AUTOMATION_DISCOVERY_ENABLED=false"}

    wanted = ["daily_research"]
    if new_channels:
        wanted.append("emerging_discovery")
    if weekly_report or now.weekday() == settings.weekly_report_weekday:
        wanted += ["weekly_competitor", "quota"]
    for rtype in wanted:
        def make(rtype=rtype):
            r = build_report(session, rtype)
            session.commit()
            out["reports"].append({"id": r.id, "type": rtype})
            return {"status": "succeeded", "report_id": r.id}
        step(f"report:{rtype}", make)

    # Retention ran inside "collect"; make the deletions physical (free pages, WAL).
    def compact():
        session.commit()
        return compact_database(session.get_bind())
    step("compact", compact)

    if any(isinstance(v, dict) and v.get("status") in ("failed", "partial") for v in out["steps"].values()):
        out["status"] = "partial"
    return out
