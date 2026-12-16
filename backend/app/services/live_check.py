"""One-command live check against the real YouTube Data API (Day 1, then Day 2).

    python -m backend.app.cli live-check            # or: .\\scripts\\live_check.ps1

It works in its own database (data/live_check/validation.db), never in yours, and reads
the API key the same way the app does (environment variable or .env). The key is never
printed or written anywhere.

Day 1 resolves your channels from config/channel_profiles.json, runs the real daily job
(collection with pagination, discovery with one of your own queries, reports, retention),
checks error handling, the dashboard pages, that no derived figure leaks out, and that the
key appears nowhere. Day 2 (20+ hours later and on a later local day, same command) checks that a second raw
snapshot was stored per channel and video, that the query ran again without duplicating
anything, and that reports say what changed since the previous one. Two snapshots are raw
observations; nothing here calls them growth.

Outputs, both in data/live_check/:
- dayN_summary.txt: PASS/FAIL lines with counts, channel IDs and error reasons, but no
  titles or other API text, so it is safe to paste back.
- dayN_report_<time>.json: the full local record (includes API data; stays on this PC and
  is deleted after 30 days, like every other API record).
"""
from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from ..config import REPO_ROOT

STATE_DIR = REPO_ROOT / "data" / "live_check"
DAY2_AFTER = timedelta(hours=20)


def day2_ready(day1_at: datetime, offset_hours: float) -> datetime:
    """Earliest Day 2 time: 20 hours after Day 1 AND on a later local day than Day 1.
    The daily job builds each report once per local day, so a Day 2 on Day 1's local date
    would find Day 1's report and could never show "what changed since the previous one"."""
    offset = timedelta(hours=offset_hours)
    local = day1_at + offset
    next_local_day = local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1) - offset
    return max(day1_at + DAY2_AFTER, next_local_day)
UPLOADS = 60  # more than 50, so the uploads playlist needs a second page
RETENTION_DAYS = 30

EXIT_PASS, EXIT_FAIL, EXIT_FATAL, EXIT_WAIT = 0, 2, 3, 4


def purge_old_files(folder: Path = STATE_DIR, days: int = RETENTION_DAYS, now: float | None = None) -> int:
    """Delete live-check files older than the 30-day API data limit. Returns files deleted.
    A Day 1 database older than that is removed with its state, so the next run starts over."""
    if not folder.is_dir():
        return 0
    cutoff = (now or time.time()) - days * 86400
    removed = 0
    state = folder / "state.json"
    if state.exists():
        try:
            started = datetime.fromisoformat(json.loads(state.read_text(encoding="utf-8"))["day1_at"]).timestamp()
        except (ValueError, KeyError, TypeError):
            started = state.stat().st_mtime
        if started < cutoff:
            removed += len(list(folder.glob("validation.db*")))
            _remove_db_files(folder)
            state.unlink(missing_ok=True)
            removed += 1
    for p in folder.iterdir():
        if p.is_file() and p.suffix in (".json", ".txt") and p.name != "state.json" and p.stat().st_mtime < cutoff:
            p.unlink(missing_ok=True)
            removed += 1
    return removed


@dataclass
class Check:
    name: str
    result: str  # PASS | FAIL | SKIP | INFO
    detail: str = ""  # paste-safe: counts, IDs, statuses, reasons
    data: dict = field(default_factory=dict)  # local report only


@dataclass
class LiveCheckOutcome:
    exit_code: int
    day: int | None
    lines: list[str]
    summary_path: Path | None = None
    report_path: Path | None = None


class _Run:
    def __init__(self):
        self.checks: list[Check] = []

    def add(self, name, ok, detail="", **data):
        result = ok if isinstance(ok, str) else ("PASS" if ok else "FAIL")
        self.checks.append(Check(name, result, detail, data))

    @property
    def failed(self) -> int:
        return sum(c.result == "FAIL" for c in self.checks)

    @property
    def passed(self) -> int:
        return sum(c.result == "PASS" for c in self.checks)


def _read_first_query(real_db: Path | None) -> dict | None:
    """Your first enabled query from your real database, opened read-only."""
    if real_db is None or not real_db.exists():
        return None
    try:
        con = sqlite3.connect(f"file:{real_db.as_posix()}?mode=ro", uri=True)
        try:
            row = con.execute(
                "SELECT id, query_text, region_code, relevance_language, published_within_days, max_results, "
                "\"order\" FROM discovery_queries WHERE enabled = 1 AND created_by = 'user' ORDER BY id LIMIT 1"
            ).fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return None
    if not row:
        return None
    keys = ("id", "query_text", "region_code", "relevance_language", "published_within_days", "max_results", "order")
    return dict(zip(keys, row))


def _as_utc(ts: datetime | None) -> datetime | None:
    if ts is None:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _fmt_local(ts: datetime, offset_hours: float) -> str:
    return (ts + timedelta(hours=offset_hours)).strftime("%Y-%m-%d %H:%M") + f" (UTC{offset_hours:+g})"


def _remove_db_files(folder: Path, pattern: str = "validation.db*") -> None:
    """Delete the check database and its -journal/-wal/-shm files. On Windows a file that was open a
    moment ago can stay locked briefly (antivirus, indexer), so retry a few times before giving up."""
    for p in folder.glob(pattern):
        for attempt in range(10):
            try:
                p.unlink(missing_ok=True)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.2)


def _dispose(engine) -> None:
    """Close every pooled connection, so no handle to the SQLite file stays open (Windows locks
    open files, and a later delete or replace of the file would fail with WinError 32)."""
    try:
        engine.dispose()
    except Exception:  # pragma: no cover - best effort
        pass


def run_live_check(
    *,
    key: str,
    key_source: str,
    real_db_url: str,
    folder: Path = STATE_DIR,
    query: str | None = None,
    restart: bool = False,
    seed_real_db: bool = True,
    client_factory: Callable | None = None,
    now: datetime | None = None,
    repo: Path = REPO_ROOT,
) -> LiveCheckOutcome:
    """client_factory(key) -> YouTubeClient; tests pass a fake. now: for tests."""
    from ..db import get_engine, make_engine, set_engine
    from .dbinfo import database_path, git_head

    now = now or datetime.now(timezone.utc)
    folder.mkdir(parents=True, exist_ok=True)
    purge_old_files(folder, now=now.timestamp())
    if not key:
        return LiveCheckOutcome(EXIT_FATAL, None, [
            "No YouTube API key found.",
            "Put YTI_YOUTUBE_API_KEY=<your key> in the .env file in the repo folder (it is gitignored),",
            "or set the environment variable, then run this again. Never paste the key into a chat."])

    state_path = folder / "state.json"
    db_file = folder / "validation.db"
    if restart:
        _remove_db_files(folder)
        state_path.unlink(missing_ok=True)
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}

    from ..config import get_settings
    settings = get_settings()
    offset = settings.local_utc_offset_hours

    if state.get("day2_passed"):
        return LiveCheckOutcome(EXIT_WAIT, None, [
            "Day 1 and Day 2 have both passed already. Nothing to do.",
            "Run with -Restart (PowerShell) or --restart to start a new two-day check."])
    if state.get("day1_passed"):
        day1_at = datetime.fromisoformat(state["day1_at"])
        ready = day2_ready(day1_at, offset)
        if now < ready:
            return LiveCheckOutcome(EXIT_WAIT, 2, [
                f"Day 1 passed at {_fmt_local(day1_at, offset)}.",
                f"Day 2 can run from {_fmt_local(ready, offset)}: at least 20 hours later, so YouTube's figures",
                "get a second raw snapshot, and on a later local day, so the daily report is built again.",
                "Run the same command again after that time."])
        day = 2
    else:
        if state:  # a Day 1 that failed: start it again on a fresh database
            _remove_db_files(folder)
            state = {}
        day = 1

    real_db = database_path(real_db_url)
    url = f"sqlite:///{db_file.resolve().as_posix()}"
    previous_engine = get_engine()
    check_engine = None
    run = _Run()
    report: dict = {"day": day, "run_at_utc": now.isoformat(timespec="seconds")}
    try:
        from ..migrate import upgrade_to_head
        upgrade_to_head(url)
        check_engine = make_engine(url)
        set_engine(check_engine)
        client = (client_factory or _real_client)(key)
        run.add("environment", "INFO",
                f"branch {git_head(repo) or 'unknown'}; your database {real_db or real_db_url}; "
                f"key from {key_source}; check database {db_file.resolve()}")
        run.add("policy flags", not settings.derived_metrics_approved and not settings.llm_enabled,
                f"derived_metrics_approved={settings.derived_metrics_approved}, llm_enabled={settings.llm_enabled}")
        if day == 1:
            _day1(run, report, client, settings, query, real_db, now)
        else:
            _day2(run, report, client, settings, state, now)
        _common(run, report, client, key, folder, repo)
    except Exception as exc:  # recorded; the summary still gets written
        import traceback
        run.add("unexpected error", False, type(exc).__name__, traceback=traceback.format_exc())
    finally:
        titles = _titles()
        set_engine(previous_engine)
        if check_engine is not None:
            _dispose(check_engine)

    if run.failed == 0:
        state.update({"day1_at": now.isoformat(), "day1_passed": True} if day == 1 else {"day2_passed": True,
                                                                                          "day2_at": now.isoformat()})
    elif day == 1:
        state.update({"day1_at": now.isoformat(), "day1_passed": False})
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")

    seeded: list[str] = []
    if day == 1 and run.failed == 0 and seed_real_db and real_db is not None:
        seeded = _seed_real(client_factory or _real_client, key, real_db_url)

    stamp = now.strftime("%Y%m%d-%H%M%S")
    report["checks"] = [c.__dict__ for c in run.checks]
    report["seeded_your_database"] = seeded
    report_path = folder / f"day{day}_report_{stamp}.json"
    report_text = json.dumps(report, indent=2, default=str).replace(key, "<redacted>")
    report_path.write_text(report_text, encoding="utf-8")

    lines = [f"yt_niches live check, Day {day} of 2, {_fmt_local(now, offset)}",
             f"Result: {run.passed} passed, {run.failed} failed"]
    for c in run.checks:
        lines.append(f"[{c.result}] {c.name}" + (f": {c.detail}" if c.detail else ""))
    if seeded:
        lines.append("Your own database (fill-empty only, nothing you edited was changed):")
        lines += [f"  {s}" for s in seeded]
    if run.failed:
        lines.append("Next: paste this summary back so the failures can be fixed. The full local record is "
                     f"{report_path.name} (it holds API data; don't share it).")
    elif day == 1:
        ready = day2_ready(now, offset)
        lines.append(f"Next: run the same command again after {_fmt_local(ready, offset)} for Day 2.")
    else:
        lines.append("Both days passed. The full local record is " + report_path.name + ".")
    safe = "\n".join(lines).replace(key, "<redacted>")
    for t in sorted(titles, key=len, reverse=True):
        if t and len(t) >= 3:
            safe = safe.replace(t, "<title>")
    summary_path = folder / f"day{day}_summary.txt"
    summary_path.write_text(safe + "\n", encoding="utf-8")
    return LiveCheckOutcome(EXIT_PASS if run.failed == 0 else EXIT_FAIL, day, safe.split("\n"),
                            summary_path, report_path)


def _real_client(key):
    from ..collectors.youtube_client import YouTubeClient
    from .runtime import build_quota
    return YouTubeClient(key, build_quota())


def _titles() -> set[str]:
    """Every API title in the check database, so the summary can blank them out."""
    from sqlalchemy import select

    from ..db import session_scope
    from ..models import Channel, DiscoveryHit, Video
    out: set[str] = set()
    try:
        with session_scope() as s:
            out |= {t for t in s.scalars(select(Channel.title)) if t}
            out |= {t for t in s.scalars(select(Channel.handle)) if t}
            out |= {t for t in s.scalars(select(Video.title)) if t}
            out |= {t for t in s.scalars(select(DiscoveryHit.video_title)) if t}
    except Exception:
        pass
    return out


def _quota_used() -> dict:
    from sqlalchemy import select

    from ..collectors.quota import quota_day
    from ..db import session_scope
    from ..models import QuotaUsage
    with session_scope() as s:
        return {r.endpoint: r.units for r in s.scalars(select(QuotaUsage).where(QuotaUsage.quota_day == quota_day()))}


def _daily(run: _Run, report: dict, client, settings, now: datetime, label: str) -> dict:
    from ..db import session_scope
    from .automation import run_daily
    cfg = settings.model_copy(update={"recent_uploads_per_channel": UPLOADS})
    with session_scope() as s:
        out = run_daily(s, client, cfg, weekly_report=True, now=now)
    report[f"daily_run_{label}"] = out
    for step, v in out["steps"].items():
        if not isinstance(v, dict):
            continue
        status = v.get("status")
        extra = []
        for k in ("channels_scanned", "videos_seen", "new_videos", "video_snapshots_added", "channels",
                  "queries_run", "queries_skipped", "hits_recorded", "new_channel_ids", "videos_recorded"):
            if isinstance(v.get(k), (int, list)):
                extra.append(f"{k}={len(v[k]) if isinstance(v[k], list) else v[k]}")
        if v.get("errors"):
            extra.append(f"errors={len(v['errors'])}: " + "; ".join(str(e)[:160] for e in v["errors"][:3]))
        if v.get("error"):
            extra.append("error: " + str(v["error"])[:200])
        if v.get("note"):
            extra.append(str(v["note"])[:120])
        run.add(f"daily job step {step}", "SKIP" if status == "skipped" else status == "succeeded",
                ", ".join(extra) or status or "")
    run.add("daily job overall", out["status"] == "succeeded", out["status"])
    return out


def _day1(run: _Run, report: dict, client, settings, query, real_db, now) -> None:
    from sqlalchemy import func, select

    from ..collectors.youtube_client import YouTubeApiError, YouTubeClient
    from ..collectors.quota import QuotaTracker
    from ..db import session_scope
    from ..models import Channel, DiscoveryHit, Video
    from .channels import ChannelNotFound, resolve_channel_resource
    from .discovery import add_query
    from .profiles import seed_profiles

    q0 = sum(_quota_used().values())
    with session_scope() as s:
        r = seed_profiles(s, client)
    for o in r.outcomes:
        ok = o.status in ("added", "refreshed")
        detail = f"{o.status}, channel ID {o.channel_id}" if ok else o.status
        if o.status == "mismatch":
            detail += " (the API returned a different channel ID than config/channel_profiles.json expects)"
        if ok and o.detail:
            detail += "; no expected ID in the config: confirm this ID is the channel you meant"
        run.add(f"resolve channel {o.key}", ok, detail, error=o.detail)

    with session_scope() as s:
        owned = s.scalars(select(Channel).where(Channel.is_owned.is_(True))).all()
        first = owned[0].youtube_channel_id if owned else None
    if first:
        try:
            same = resolve_channel_resource(client, f"https://www.youtube.com/channel/{first}")["id"] == first
            run.add("same channel through a /channel/ URL", same, first)
        except Exception as exc:
            run.add("same channel through a /channel/ URL", False, type(exc).__name__)

    source = None
    if query:
        source = {"query_text": query, "from": "the -Query you gave"}
    else:
        found = _read_first_query(real_db)
        if found:
            source = dict(found, **{"from": f"your saved query #{found['id']}"})
    if source:
        with session_scope() as s:
            kw = {k: source[k] for k in ("region_code", "relevance_language", "published_within_days",
                                          "max_results", "order") if source.get(k) is not None}
            add_query(s, source["query_text"], schedule="daily", **kw)
        run.add("discovery query", "INFO", f"using {source['from']} (text not shown here), scheduled daily")
    else:
        run.add("discovery query", "SKIP", "no query saved and none given; search was not tested. "
                "Run again with -Query \"words you would search\" to include it")

    _daily(run, report, client, settings, now, "day1")

    with session_scope() as s:
        for ch in s.scalars(select(Channel).where(Channel.is_owned.is_(True))):
            n = s.scalar(select(func.count()).select_from(Video).where(Video.channel_id == ch.id))
            public = ch.snapshots[-1].video_count if ch.snapshots else None
            expected = min(UPLOADS, public or 0)
            run.add(f"uploads stored {ch.youtube_channel_id}", n >= int(expected * 0.95),
                    f"{n} stored of {UPLOADS} requested; public video count {public}"
                    + ("; more than 50, so the second playlist page was read" if n > 50 else ""))
        hits = s.scalar(select(func.count()).select_from(DiscoveryHit))
        if source:
            run.add("search results recorded", "PASS", f"{hits} results stored (0 is possible for a narrow query)")

    try:
        with session_scope() as s:
            from .channels import add_owned_channel
            add_owned_channel(s, client, "@zz9-no-such-handle-q7")
        run.add("unknown handle is reported, nothing stored", False)
    except ChannelNotFound:
        run.add("unknown handle is reported, nothing stored", True)
    except Exception as exc:
        run.add("unknown handle is reported, nothing stored", False, type(exc).__name__)
    try:
        run.add("nonexistent video ID returns nothing", client.videos_by_ids(["AAAAAAAAAAA"]) == [])
    except Exception as exc:
        run.add("nonexistent video ID returns nothing", False, type(exc).__name__)

    class _Free(QuotaTracker):  # invalid keys aren't charged to your project
        def ensure_available(self, endpoint):
            return None

        def record(self, endpoint):
            return 0
    bad = YouTubeClient("invalid-key-for-test", _Free(0), max_retries=0, http=getattr(client, "_http", None))
    try:
        bad.channel_by_handle("@YouTube")
        run.add("invalid key is rejected cleanly", False)
    except YouTubeApiError as exc:
        run.add("invalid key is rejected cleanly", True, f"HTTP {exc.status} {exc.reason}")
    except Exception as exc:
        run.add("invalid key is rejected cleanly", False, type(exc).__name__)
    report["quota_units_day1"] = sum(_quota_used().values()) - q0


def _day2(run: _Run, report: dict, client, settings, state, now) -> None:
    from sqlalchemy import func, select

    from ..db import session_scope
    from ..models import Channel, DiscoveryHit, DiscoveryQuery, Report, Video, VideoSnapshot
    from .discovery import GROWTH_DISABLED, list_emerging

    q0 = sum(_quota_used().values())
    with session_scope() as s:
        before_videos = set(s.scalars(select(Video.id)))
        queries = s.scalars(select(DiscoveryQuery)).all()
        query_runs_before = {q.id: q.last_run_at for q in queries}
    _daily(run, report, client, settings, now, "day2")
    with session_scope() as s:
        for ch in s.scalars(select(Channel).where(Channel.is_owned.is_(True))):
            run.add(f"second channel snapshot {ch.youtube_channel_id}", len(ch.snapshots) >= 2,
                    f"{len(ch.snapshots)} raw snapshots stored")
            vids = [v for v in s.scalars(select(Video).where(Video.channel_id == ch.id)) if v.id in before_videos]
            two = sum(1 for v in vids if s.scalar(select(func.count()).select_from(VideoSnapshot)
                                                    .where(VideoSnapshot.video_id == v.id)) >= 2)
            run.add(f"second video snapshots {ch.youtube_channel_id}", bool(vids) and two >= int(len(vids) * 0.9),
                    f"{two} of {len(vids)} videos from Day 1 have 2 raw snapshots (videos that left the latest "
                    f"{UPLOADS} uploads are not re-read)")
        dup_v = s.scalar(select(func.count()).select_from(Video)) - s.scalar(
            select(func.count(func.distinct(Video.youtube_video_id))))
        dup_c = s.scalar(select(func.count()).select_from(Channel)) - s.scalar(
            select(func.count(func.distinct(Channel.youtube_channel_id))))
        run.add("no duplicate videos or channels", dup_v == 0 and dup_c == 0, f"{dup_v} duplicate videos, {dup_c} "
                "duplicate channels")
        # Judged against Day 1, not against this run: an earlier Day 2 try that failed on something
        # else has already run the query and built today's report, and a retry must still see them.
        day1_at = datetime.fromisoformat(state["day1_at"])
        after = day1_at + DAY2_AFTER
        for q in s.scalars(select(DiscoveryQuery)):
            last = _as_utc(q.last_run_at)
            ran_again = last is not None and last >= after
            jobs = s.scalar(select(func.count(func.distinct(DiscoveryHit.job_id))).where(DiscoveryHit.query_id == q.id))
            when = (f"last run {_fmt_local(last, settings.local_utc_offset_hours)}" if last else "never run")
            this_run = "in this run" if last is not None and q.last_run_at != query_runs_before.get(q.id) else \
                "in an earlier Day 2 try"
            run.add(f"query #{q.id} ran again on Day 2", ran_again and jobs >= 2,
                    f"results recorded from {jobs} separate runs; {when}"
                    + (f" ({this_run})" if ran_again else "; Day 2 needs a run at least 20 hours after Day 1"))
        prev = s.scalars(select(Report).where(Report.report_type == "daily_research")
                         .order_by(Report.id.desc()).limit(1)).first()
        built = _as_utc(prev.created_at) if prev else None
        says = prev is not None and "since the previous report" in (prev.body_markdown or "")
        # Day 1 builds exactly one daily report (the first, "nothing to compare with"), so a daily
        # report that compares with a previous one was built after Day 1.
        run.add("daily report says what changed since the previous one", says,
                (f"report #{prev.id}, built {_fmt_local(built, settings.local_utc_offset_hours)}"
                 + ("" if says else "; it is the first daily report, so it has nothing to compare with"))
                if prev else "no daily report")
        views = list_emerging(s)
        no_growth_claim = all(v.evidence_statement.endswith(GROWTH_DISABLED) for v in views)
        run.add("discovered channels shown as raw observations, not growth", no_growth_claim,
                f"{len(views)} discovered channels listed")
    report["quota_units_day2"] = sum(_quota_used().values()) - q0


def _common(run: _Run, report: dict, client, key: str, folder: Path, repo: Path) -> None:
    import os

    from fastapi.testclient import TestClient
    from sqlalchemy import select

    from ..analyzers.performance import DERIVED_FIELDS
    from ..config import get_settings
    from ..db import session_scope
    from ..main import create_app
    from ..models import Channel

    with session_scope() as s:
        ids = list(s.scalars(select(Channel.id).where(Channel.is_owned.is_(True))))
    saved = os.environ.get("YTI_REQUIRE_PRIVACY_ACCEPTANCE")
    os.environ["YTI_REQUIRE_PRIVACY_ACCEPTANCE"] = "false"  # only inside this check, on its own database
    get_settings.cache_clear()
    bodies: list[str] = []
    try:
        app = create_app(run_migrations=False)
        tc = TestClient(app, base_url="http://127.0.0.1")  # a host the app allows by default
        paths = sorted({r.path for r in app.routes if "GET" in getattr(r, "methods", set()) and "{" not in r.path
                        and not r.path.startswith(("/docs", "/redoc", "/openapi"))})
        paths += [f"/channels/{i}" for i in ids] + [f"/api/channels/{i}/performance" for i in ids]
        bad = []
        for p in paths:
            resp = tc.get(p)
            bodies.append(resp.text)
            if resp.status_code != 200:
                bad.append(f"{p} -> {resp.status_code}")
        run.add("dashboard and API pages load", not bad, f"{len(paths) - len(bad)} of {len(paths)} returned 200"
                + (": " + ", ".join(bad[:8]) if bad else ""))
        leaked = set()
        for i in ids:
            rows = tc.get(f"/api/channels/{i}/performance").json()
            for row in rows if isinstance(rows, list) else rows.get("videos", []):
                leaked |= {k for k in DERIVED_FIELDS if k in row}
        run.add("no derived figures in the output", not leaked, ", ".join(sorted(leaked)) or "none found")
    finally:
        if saved is None:
            os.environ.pop("YTI_REQUIRE_PRIVACY_ACCEPTANCE", None)
        else:
            os.environ["YTI_REQUIRE_PRIVACY_ACCEPTANCE"] = saved
        get_settings.cache_clear()

    places = {
        "page and API responses": "\n".join(bodies),
        "log files": "".join(f.read_text(encoding="utf-8", errors="ignore") for f in (repo / "logs").glob("yti*.log"))
        if (repo / "logs").is_dir() else "",
        "check database": "".join(p.read_bytes().decode("latin-1") for p in folder.glob("validation.db*")),
        "earlier check files": "".join(p.read_text(encoding="utf-8", errors="ignore")
                                       for p in folder.glob("day*_*.*")),
    }
    for place, text in places.items():
        run.add(f"key absent from {place}", key not in text)
    used = _quota_used()
    run.add("quota units recorded today in the check database", "INFO",
            f"{sum(used.values())} units, " + ", ".join(f"{k} {v}" for k, v in sorted(used.items()))
            + ". Your real database's counter doesn't include these")


def _seed_real(client_factory, key: str, real_db_url: str) -> list[str]:
    """After a passing Day 1: add your channels to your own database. Fill-empty only."""
    from ..db import get_engine, make_engine, set_engine
    from ..db import session_scope
    from .dbinfo import USER_TABLES
    from .profiles import seed_profiles
    previous = get_engine()
    out: list[str] = []
    real_engine = None
    try:
        real_engine = make_engine(real_db_url)
        set_engine(real_engine)
        client = client_factory(key)
        with session_scope() as s:
            r = seed_profiles(s, client)
        out += [f"{o.key}: {o.status}" + (f", channel ID {o.channel_id}" if o.channel_id else "") for o in r.outcomes]
        from sqlalchemy import text
        with session_scope() as s:
            counts = {t: s.execute(text(f'SELECT COUNT(*) FROM "{t}"')).scalar() for t in USER_TABLES}
        out.append("user-data rows now: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    except Exception as exc:
        out.append(f"could not add your channels to your database: {type(exc).__name__}")
    finally:
        set_engine(previous)
        if real_engine is not None:
            _dispose(real_engine)
    return out
