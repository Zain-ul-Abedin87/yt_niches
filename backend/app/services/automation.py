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
from sqlalchemy import and_

from ..models import Channel, ChannelGroupLink, Report, ResearchJob, Video
from . import groups as G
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
    jobs = sorted((j for j in recent if start <= _aware(j.started_at) <= now and j.status != "skipped"),
                  key=lambda j: _aware(j.started_at))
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


def record_skipped_run(session: Session, reason: str) -> ResearchJob:
    """A daily run that was not started (today's run already succeeded, another run is in progress, or the
    daily limit was reached). Recorded as status "skipped" with the reason, so the Automation page shows
    it; a skipped record never counts as a try and never blocks a run."""
    now = datetime.now(timezone.utc)
    job = ResearchJob(job_type=DAILY_JOB, status="skipped", started_at=now, finished_at=now,
                      error_summary=f"skipped: {reason}"[:2000], items_processed=0)
    session.add(job)
    session.commit()
    return job


def group_members(session: Session) -> dict[str | None, set[int]]:
    """Enabled channels of each research group (explicit link, or an owner's channel listed for that
    group in config/channel_profiles.json; an owner's channel listed for another group never counts),
    then None: enabled channels in no group."""
    G.ensure_default_groups(session)
    enabled = {c.id: c for c in session.scalars(select(Channel).where(Channel.is_enabled.is_(True)))}
    cfg = G.configured_owned_ids()
    out: dict[str | None, set[int]] = {}
    for g in G.list_groups(session):
        linked = set(session.scalars(select(ChannelGroupLink.channel_id).where(ChannelGroupLink.group_id == g.id)))
        out[g.slug] = {i for i, c in enabled.items()
                       if (i in linked and cfg.get(c.youtube_channel_id, g.slug) in (g.slug, ""))
                       or cfg.get(c.youtube_channel_id) == g.slug}
    grouped = set().union(*out.values()) if out else set()
    out[None] = {i for i in enabled if i not in grouped}
    return out


def collection_plan(session: Session) -> list[tuple[str | None, list[int]]]:
    """Enabled channels split into one pass per research group, then one for channels in no group.
    A channel linked to several groups is collected once, in the first group's pass (raw data is
    the same whichever group asks for it)."""
    done: set[int] = set()
    plan: list[tuple[str | None, list[int]]] = []
    for slug, ids in group_members(session).items():
        mine = sorted(ids - done)
        done.update(mine)
        plan.append((slug, mine))
    return plan


def _combine(results: list[dict], counts: tuple[str, ...], lists: tuple[str, ...] = ()) -> dict:
    """One step result from several passes. Counts are plain row counts of this run; each pass is
    kept as it was under 'passes' (with its research group)."""
    statuses = [r.get("status") for r in results]
    if statuses and all(x == "failed" for x in statuses):
        status = "failed"
    elif any(x in ("failed", "partial") for x in statuses):
        status = "partial"
    else:
        status = "succeeded"
    out: dict = {"status": status}
    for k in counts:
        out[k] = sum(int(r.get(k) or 0) for r in results)
    for k in lists:
        out[k] = [x for r in results for x in (r.get(k) or [])]
    out["errors"] = [f"[{r.get('group') or 'no group'}] {e}" for r in results for e in r.get("errors", [])]
    if status == "failed" and out["errors"]:
        out["error"] = "; ".join(out["errors"])[:2000]
    out["passes"] = results
    return out


def group_summary(session: Session, run_start: datetime, new_channel_ids: list[str],
                  passes: dict[str | None, dict]) -> list[dict]:
    """One section per research group, then 'not in any research group'. Raw counts of rows this
    run touched (channels collected, new videos stored, new channels discovered) and the errors of
    that group's own passes. Groups are never added together."""
    from sqlalchemy import func
    sections = []
    cfg = G.configured_owned_ids()
    new = set(new_channel_ids)
    members = group_members(session)
    plan = dict(collection_plan(session))
    for heading, g in G.scope_sections(session, None):
        member = G.research_member(g) if g is not None else G.research_member(None)
        if g is not None:
            other_owned = {cid for cid, slug in cfg.items() if slug and slug != g.slug}
            member = and_(member, Channel.youtube_channel_id.not_in(other_owned or {""}))
        slug = g.slug if g is not None else None
        # channels this group shares with a group collected before it: collected once, in that pass
        shared = members.get(slug, set()) - set(plan.get(slug, []))
        shared_ok = sum(1 for i in shared if any(i in p.get("collected", set()) for p in passes.values()))
        collected = passes.get(slug, {}).get("channels_collected", 0) + shared_ok
        new_videos = session.scalar(select(func.count()).select_from(Video).join(
            Channel, Video.channel_id == Channel.id).where(member, Video.first_seen_at >= run_start)) or 0
        discovered = session.scalar(select(func.count()).select_from(Channel).where(
            member, Channel.youtube_channel_id.in_(new or {""}))) or 0
        sections.append({"group": slug, "name": heading, "channels_collected": collected,
                         "new_videos_stored": new_videos, "new_channels_discovered": discovered,
                         "errors": list(passes.get(slug, {}).get("errors", []))})
    return sections


def run_daily(session: Session, client: YouTubeClient | None, settings: Settings, *, weekly_report: bool = False,
              now: datetime | None = None, backup_dir=None) -> dict:
    """client=None (no API key) still runs the 30-day retention, the reports and compaction;
    the API steps are recorded as failed. Raises JobAlreadyRunning if another run is in progress.

    backup_dir: the folder the scheduled run just backed up into (`cli daily` passes it). With
    YTI_AUTO_PRUNE_BACKUPS on, expired API data is then removed from those backups, each one on a
    verified temporary copy (backup.auto_prune_backups). Without it, that step is skipped."""
    job = _start_job(session, DAILY_JOB)
    try:
        out = _run_daily(session, client, settings, weekly_report=weekly_report, now=now, backup_dir=backup_dir)
    except BaseException as exc:  # crash or Ctrl+C: don't leave the run looking "in progress"
        session.rollback()
        job.status, job.finished_at = "failed", datetime.now(timezone.utc)
        job.error_summary = f"stopped: {type(exc).__name__}: {exc}"[:2000]
        session.commit()
        raise
    # The daily run report (P9). Built after the status is known so it reports the truth; if it can't be
    # built, the run is partial (the research may have worked, but the report you rely on is missing).
    try:
        from .reports import daily_run_report
        start = job.started_at if job.started_at.tzinfo else job.started_at.replace(tzinfo=timezone.utc)
        rep = daily_run_report(session, out, run_start=start, day_start=local_day_start(settings, now or start),
                               settings=settings)
        session.commit()
        out["daily_report_id"] = rep.id
    except Exception as exc:
        session.rollback()
        log.exception("daily run report failed")
        out["steps"]["report:daily_run"] = {"status": "failed", "error": str(exc)}
        if out["status"] == "succeeded":
            out["status"] = "partial"
    out["step_counts"] = {k: sum(1 for v in out["steps"].values() if isinstance(v, dict) and v.get("status") == k)
                          for k in ("succeeded", "partial", "failed", "skipped")}
    job.status = out["status"]
    job.finished_at = datetime.now(timezone.utc)
    job.items_processed = sum(1 for v in out["steps"].values() if v.get("status") == "succeeded")
    errors = [f"{k}: {v.get('error')}" for k, v in out["steps"].items() if v.get("status") == "failed"]
    job.error_summary = "; ".join(errors)[:2000] or None
    detail = {k: v.get("status") for k, v in out["steps"].items()}
    detail["_groups"] = out.get("groups", [])
    job.detail_json = json.dumps(detail, default=str)
    session.commit()
    out["job_id"] = job.id
    return out


def _run_daily(session: Session, client: YouTubeClient | None, settings: Settings, *, weekly_report: bool,
               now: datetime | None, backup_dir=None) -> dict:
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

    run_start = datetime.now(timezone.utc)
    passes: dict[str | None, dict] = {}  # research group slug (None = no group) -> what its passes did

    def collect():
        plan = collection_plan(session)
        if not any(ids for _, ids in plan):  # nothing enabled: one plain pass, as before groups existed
            return asdict(collect_tracked_channels(
                session, client, recent_uploads=settings.recent_uploads_per_channel,
                retention_days=settings.snapshot_retention_days))
        results = []
        for slug, ids in plan:
            if not ids:
                continue
            try:  # one group's failure never stops the next group
                r = asdict(collect_tracked_channels(
                    session, client, recent_uploads=settings.recent_uploads_per_channel,
                    retention_days=settings.snapshot_retention_days, channel_ids=ids))
            except Exception as exc:
                session.rollback()
                log.exception("daily collection failed for a research group", extra={"data": {"group": slug}})
                r = {"status": "failed", "errors": [f"{type(exc).__name__}: {exc}"]}
            r["group"] = slug
            p = passes.setdefault(slug, {})
            p.setdefault("errors", []).extend(f"collect: {e}" for e in r.get("errors", []))
            p["channels_collected"] = int(r.get("channels_scanned") or 0)
            p["collected"] = set(ids) if r.get("status") == "succeeded" else set()
            results.append(r)
        return _combine(results, ("channels_scanned", "videos_seen", "new_videos", "video_snapshots_added",
                                  "snapshots_purged"))
    step("collect", needs_api(collect))
    step("refresh_observed", needs_api(
        lambda: {"status": "succeeded", "channels": refresh_observed_channels(session, client)}))

    new_channels: list[str] = []
    if settings.automation_discovery_enabled:
        def discover():
            due = due_queries(session, now)[: settings.discovery_max_queries_per_run]
            if not due:
                return {"status": "succeeded", "note": "no scheduled queries due"}
            slugs = {g.id: g.slug for g in G.list_groups(session)}
            by_group: dict[str | None, list[int]] = {}
            for q in due:  # each group's searches run on their own; global searches last
                by_group.setdefault(slugs.get(q.group_id) if q.group_id else None, []).append(q.id)
            order = [s_ for s_ in by_group if s_ is not None] + ([None] if None in by_group else [])
            results = []
            for slug in order:
                try:
                    r = asdict(run_discovery(session, client, query_ids=by_group[slug], now=now))
                except Exception as exc:
                    session.rollback()
                    log.exception("daily discovery failed for a research group", extra={"data": {"group": slug}})
                    r = {"status": "failed", "errors": [f"{type(exc).__name__}: {exc}"]}
                r["group"] = slug
                new_channels.extend(r.get("new_channel_ids", []))
                passes.setdefault(slug, {}).setdefault("errors", []).extend(
                    f"discover: {e}" for e in r.get("errors", []))
                results.append(r)
            return _combine(results, ("hits_recorded", "videos_recorded"),
                            lists=("queries_run", "queries_skipped", "new_channel_ids"))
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

    # Own-channel analytics (private, OAuth). Off unless YTI_OWN_ANALYTICS_ENABLED=true. When on, each
    # authorized channel is fetched; fetch re-verifies the authorization first, which also keeps the
    # stored data within Developer Policies III.E.4.b (re-check every 30 days). One channel's failure
    # never stops the others or the run; it is reported as a warning.
    def own_analytics():
        if not settings.own_analytics_enabled:
            return {"status": "skipped", "note": "YTI_OWN_ANALYTICS_ENABLED is off"}
        from .own_analytics import OwnAnalyticsError
        from .own_analytics import service as OS
        deps = OS.default_deps(settings)
        done, errors = [], {}
        try:
            targets = [st.channel_id for st in OS.status(session, settings, deps.store) if st.token_file]
            for ch in targets:
                try:
                    run = OS.fetch_channel(session, settings, ch, deps)
                    session.commit()
                    done.append({"channel_id": ch, "status": run.status})
                except OwnAnalyticsError as exc:
                    session.rollback()
                    errors[ch] = str(exc)[:300]
        finally:
            deps.http.close()
        res = {"status": "succeeded", "fetched": done}
        if not targets:
            res["note"] = "no owned channel is authorized yet (own-analytics authorize --channel ...)"
        if errors:
            res["warning"] = errors
        return res
    step("own_analytics", own_analytics)

    # Make the retention deletions physical (free pages, WAL).
    def compact():
        session.commit()
        return compact_database(session.get_bind())
    step("compact", compact)

    # Phase A (D1): clean expired API data out of existing backups, safely, one file at a time.
    def backup_retention():
        if not settings.auto_prune_backups:
            return {"status": "skipped", "note": "YTI_AUTO_PRUNE_BACKUPS=false; clean old backups with "
                                                 "`backup --no-create --prune-old --apply`"}
        if backup_dir is None:
            return {"status": "skipped", "note": "no backup folder given (the scheduled `cli daily` passes it)"}
        from pathlib import Path

        from .backup import auto_prune_backups, sqlite_path
        try:
            live = sqlite_path(settings.resolved_database_url())
        except ValueError:
            live = None
        r = auto_prune_backups(Path(backup_dir), retention_days=settings.snapshot_retention_days, live_db=live)
        res = {"status": "succeeded", "cleaned": r.cleaned, "unchanged": r.unchanged, "failed": r.failed}
        if r.failed:  # a warning, not a failed run: the originals are untouched and `doctor` shows it
            res["warning"] = (f"{len(r.failed)} backup(s) could not be cleaned and were left as they were; "
                              "see 'failed' and run `doctor`")
        return res
    step("backup_retention", backup_retention)

    try:
        out["groups"] = group_summary(session, run_start, new_channels, passes)
    except Exception as exc:  # the summary is a report, never a reason for the run to fail
        session.rollback()
        log.exception("daily per-group summary failed")
        out["groups"] = [{"error": f"per-group summary could not be built: {exc}"}]
    for sec in out["groups"]:
        log.info("daily run research group summary", extra={"data": sec})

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
