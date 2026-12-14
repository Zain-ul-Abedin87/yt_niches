"""Command line entry points. Run from the repo root:

    python -m backend.app.cli add-channel https://www.youtube.com/@handle --niche "space"
    python -m backend.app.cli collect
    python -m backend.app.cli quota
    python -m backend.app.cli serve
    python -m backend.app.cli seed-profiles          # add the channels in config/channel_profiles.json
    python -m backend.app.cli add-query "ar-15 build" --niche firearms --schedule daily
    python -m backend.app.cli add-query "bug out bag" --markets US,GB,CA,AU   # one search, several markets
    python -m backend.app.cli compare-markets "bug out bag"   # latest results per market, no quota
    python -m backend.app.cli discover               # run due scheduled queries (quota-aware)
    python -m backend.app.cli refresh-observed       # daily raw observation of discovered channels
    python -m backend.app.cli report emerging_discovery
    python -m backend.app.cli daily                  # everything the scheduled task runs
    python -m backend.app.cli mcp                    # local MCP server for Claude Code (stdio)
    python -m backend.app.cli export-user-data       # your profiles, notes, queries -> database/exports/*.json
    python -m backend.app.cli import-user-data FILE --dry-run   # show what a restore would add, change nothing
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from .config import REPO_ROOT, get_settings

DEFAULT_EXPORT_DIR = REPO_ROOT / "database" / "exports"
from .db import session_scope
from .migrate import upgrade_to_head
from .logging_setup import configure_logging


def _safe_console() -> None:
    """Windows writes redirected output (Task Scheduler logs, `| Out-File`) in the ANSI code
    page, which can't encode emoji or most non-Latin titles. Replace what can't be encoded
    instead of crashing halfway through a command."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):  # not a text stream we can reconfigure
            pass


def main(argv: list[str] | None = None) -> int:
    """Known user-facing errors (no API key, a bad value, a missing record) print one line,
    not a traceback. Exit code 1, as before."""
    _safe_console()
    from .collectors.youtube_client import MissingApiKey
    from .services.discovery import InvalidQuery
    from .services.research import ResearchError
    try:
        return _main(argv)
    except (MissingApiKey, InvalidQuery, ResearchError, LookupError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _main(argv: list[str] | None) -> int:
    parser = argparse.ArgumentParser(prog="yti")
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add-channel", help="Add a channel you own by URL")
    a.add_argument("url")
    a.add_argument("--niche")
    a.add_argument("--category")
    a.add_argument("--markets", help="comma list, e.g. US,UK")
    sub.add_parser("collect", help="Refresh tracked channels and their recent uploads")
    sp = sub.add_parser("seed-profiles", help="Add/refresh channels from config/channel_profiles.json (API-verified)")
    sp.add_argument("--file")
    aq = sub.add_parser("add-query", help="Store a discovery search you typed (never generated)")
    aq.add_argument("text")
    aq.add_argument("--niche")
    aq.add_argument("--region", default="US")
    aq.add_argument("--markets", help="Store the same search for several regions, e.g. US,GB,CA,AU,NZ,IE "
                                      "(1 search unit per market per run). Overrides --region.")
    aq.add_argument("--language", default="en")
    aq.add_argument("--within-days", type=int, default=30, help="publishedAfter window; 0 = no filter")
    aq.add_argument("--max-results", type=int, default=25)
    aq.add_argument("--order", default="relevance", choices=["relevance", "date"])
    aq.add_argument("--schedule", default="manual", choices=["manual", "daily", "weekly"])
    sub.add_parser("list-queries", help="List stored discovery queries")
    cm = sub.add_parser("compare-markets", help="Latest stored results of one search in each market it was saved for")
    cm.add_argument("text")
    cm.add_argument("--language", default="en")
    d = sub.add_parser("discover", help="Run due scheduled discovery queries (or --query ID ...)")
    d.add_argument("--query", type=int, nargs="*")
    d.add_argument("--force", action="store_true", help="run even if it ran in the last 20 hours")
    sub.add_parser("refresh-observed", help="Record today's raw observation for discovered channels")
    rp = sub.add_parser("report", help="Build a report")
    rp.add_argument("type", choices=["daily_research", "weekly_competitor", "emerging_discovery", "quota", "topic"])
    rp.add_argument("--topic", type=int)
    dl = sub.add_parser("daily", help="Scheduled run: collect, observe, discover, retention, reports")
    dl.add_argument("--weekly-report", action="store_true", help="also build the weekly competitor report")
    sub.add_parser("mcp", help="Run the local MCP server over stdio (for Claude Code)")
    sub.add_parser("quota", help="Show today's quota usage")
    bk = sub.add_parser("backup", help="Back up the database and apply the 30-day rule to every backup")
    bk.add_argument("--dir", default=str(REPO_ROOT / "database" / "backups"))
    bk.add_argument("--keep", type=int, default=14, help="number of newest backups to keep")
    bk.add_argument("--no-create", action="store_true", help="only clean existing backups")
    bk.add_argument("--no-export", action="store_true", help="don't also write a user-data export")
    bk.add_argument("--export-dir", default=str(DEFAULT_EXPORT_DIR))
    bk.add_argument("--keep-exports", type=int, default=60, help="number of newest user-data exports to keep")
    ex = sub.add_parser("export-user-data",
                        help="Write your own data (profiles, notes, queries, labels) to JSON. No YouTube API data.")
    ex.add_argument("--dir", default=str(DEFAULT_EXPORT_DIR))
    ex.add_argument("--keep", type=int, help="also delete exports beyond the newest N")
    im = sub.add_parser("import-user-data",
                        help="Add the records from an export that this database is missing. Never deletes or overwrites.")
    im.add_argument("file")
    im.add_argument("--dry-run", action="store_true", help="show what would change, write nothing")
    sub.add_parser("init-db", help="Apply database migrations (alembic upgrade head)")
    srv = sub.add_parser("serve", help="Run the dashboard")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.log_level)

    if args.cmd == "mcp":
        from .mcp_server import run_stdio
        run_stdio()
        return 0

    if args.cmd == "serve":
        import uvicorn
        uvicorn.run("backend.app.main:create_app", factory=True, host=args.host, port=args.port)
        return 0

    upgrade_to_head()
    if args.cmd == "init-db":
        print("Database is at the latest migration.")
        return 0

    if args.cmd == "backup":
        from pathlib import Path

        from .services.backup import backup_database
        r = backup_database(settings.resolved_database_url(), Path(args.dir), keep=max(1, args.keep),
                            retention_days=settings.snapshot_retention_days, create=not args.no_create)
        print(f"created: {r.created or 'none'}")
        for name in r.removed_old:
            print(f"removed (older than the newest {args.keep}): {name}")
        for name, counts in r.retention.items():
            print(f"30-day rule applied to {name}: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
        for name, err in r.errors.items():
            print(f"FAILED to apply the 30-day rule to {name}: {err}. This file may hold API data older "
                  f"than 30 days; fix or delete it.", file=sys.stderr)
        export_failed = False
        if not args.no_export:
            from .services.user_data import write_export
            try:
                with session_scope() as s:
                    path, doc, removed = write_export(s, Path(args.export_dir), keep=max(1, args.keep_exports))
                print(f"user-data export: {path.name} (" + ", ".join(f"{k}={v}" for k, v in doc["counts"].items()) + ")")
                for name in removed:
                    print(f"removed export (older than the newest {args.keep_exports}): {name}")
            except Exception as exc:  # the database backup above still stands
                export_failed = True
                print(f"FAILED to write the user-data export: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2 if (r.errors or export_failed) else 0

    if args.cmd in ("export-user-data", "import-user-data"):
        return _user_data(args)

    from .services.runtime import build_client, build_quota

    if args.cmd == "quota":
        q = build_quota(settings)
        for b in q.budgets:
            print(f"{b}: {q.used_today(b)}/{q.budgets[b]} units used today (Pacific day)")
        return 0

    if args.cmd in ("add-query", "list-queries", "compare-markets", "report"):
        return _offline(args)

    if args.cmd == "daily":
        from .collectors.youtube_client import MissingApiKey
        from .services.automation import run_daily
        try:
            client = build_client(settings)
        except MissingApiKey as exc:  # retention, reports and compaction still run
            client = None
            print(f"warning: {exc} Only the steps that need no API will run.", file=sys.stderr)
        with session_scope() as s:
            r = run_daily(s, client, settings, weekly_report=args.weekly_report)
        print(json.dumps(r, indent=2, default=str))
        return {"succeeded": 0, "partial": 2}.get(r["status"], 1)

    client = build_client(settings)
    if args.cmd == "seed-profiles":
        from pathlib import Path
        from .services.profiles import seed_profiles
        with session_scope() as s:
            r = seed_profiles(s, client, Path(args.file) if args.file else None)
        for o in r.outcomes:
            print(f"{o.key}: {o.status} {o.channel_id or ''} {o.title or ''} {o.detail}".rstrip())
        return 0 if r.ok else 2

    if args.cmd == "discover":
        from .services.discovery import run_discovery
        with session_scope() as s:
            r = run_discovery(s, client, query_ids=args.query or None, force=args.force)
        print(json.dumps(asdict(r), indent=2, default=str))
        return 0 if r.status == "succeeded" else 2

    if args.cmd == "refresh-observed":
        from .services.discovery import refresh_observed_channels
        with session_scope() as s:
            print(f"Observed {refresh_observed_channels(s, client)} channels.")
        return 0

    if args.cmd == "add-channel":
        from .services.channels import add_owned_channel
        with session_scope() as s:
            ch, created = add_owned_channel(s, client, args.url, category_label=args.category,
                                            niche_label=args.niche, target_markets=args.markets)
            print(f"{'Added' if created else 'Refreshed'}: {ch.title} ({ch.youtube_channel_id})")
        return 0

    if args.cmd == "collect":
        from .services.collection import collect_tracked_channels
        with session_scope() as s:
            r = collect_tracked_channels(s, client, recent_uploads=settings.recent_uploads_per_channel,
                                         retention_days=settings.snapshot_retention_days)
        print(json.dumps(asdict(r), indent=2, default=str))
        return 0 if r.status == "succeeded" else 2
    return 1


def _user_data(args) -> int:
    from pathlib import Path

    from .services.user_data import UserDataError, import_user_data, load_export, write_export
    if args.cmd == "export-user-data":
        with session_scope() as s:
            path, doc, removed = write_export(s, Path(args.dir), keep=args.keep)
        print(f"Wrote {path}")
        print("Contains: " + ", ".join(f"{k}={v}" for k, v in doc["counts"].items()))
        if doc["notes_without_subject"]:
            print(f"{doc['notes_without_subject']} note(s) point to a video or channel that is no longer stored; "
                  f"they are exported without it.")
        for name in removed:
            print(f"removed older export: {name}")
        print("No YouTube API data (titles, statistics, videos, search hits, reports) is in this file.")
        return 0
    try:
        doc = load_export(Path(args.file))
        with session_scope() as s:
            r = import_user_data(s, doc, dry_run=args.dry_run)
    except UserDataError as exc:
        print(f"Import refused, nothing written: {exc}", file=sys.stderr)
        return 2
    print("DRY RUN: nothing was written." if r.dry_run else "Import done.")
    for label, d in (("added", r.added), ("filled empty fields", r.filled), ("already present", r.unchanged)):
        if d:
            print(f"{label}: " + ", ".join(f"{k}={v}" for k, v in sorted(d.items())))
    for w in r.warnings:
        print(f"warning: {w}")
    if r.added.get("channels"):
        print("Restored channels show a placeholder title until the next `collect` or `daily` run refreshes them "
              "from the API.")
    return 0


def _offline(args) -> int:
    """Commands that need no API key."""
    if args.cmd == "add-query" and args.markets:
        from .services.discovery import InvalidQuery
        from .services.markets import add_market_queries, search_cost
        with session_scope() as s:
            try:
                pairs = add_market_queries(s, args.text, args.markets, language=args.language, niche=args.niche,
                                           published_within_days=args.within_days or None,
                                           max_results=args.max_results, order=args.order,
                                           schedule=args.schedule)
            except InvalidQuery as exc:
                print(f"Not saved: {exc}", file=sys.stderr)
                return 2
            for q, created in pairs:
                print(f"{'Added' if created else 'Already stored'}: #{q.id} \"{q.query_text}\" "
                      f"region={q.region_code} ({q.schedule})")
            print(f"Running these costs {search_cost(len(pairs))}.")
        return 0
    if args.cmd == "compare-markets":
        from .services.markets import compare_markets, market_name
        with session_scope() as s:
            cmp = compare_markets(s, args.text, args.language)
            if not cmp.markets:
                print(f'No stored search "{args.text}" ({args.language or "any language"}).', file=sys.stderr)
                return 1
            print(f'"{cmp.query_text}" by market. Positions are YouTube\'s order for that run, not a ranking, '
                  "and not search volume or audience location.")
            for m in cmp.markets:
                when = f"{m.observed_at:%Y-%m-%d %H:%M} UTC" if m.observed_at else "never run"
                print(f"\n{market_name(m.market)} ({m.market}), query #{m.query.id}, latest run {when}")
                for h in m.hits:
                    ch = cmp.channels.get(h.youtube_channel_id)
                    print(f"  {h.result_position:>2}. {h.video_title}  [{ch.title if ch else h.youtube_channel_id}]")
        return 0
    if args.cmd == "add-query":
        from .services.discovery import add_query
        with session_scope() as s:
            q, created = add_query(s, args.text, niche=args.niche, region_code=args.region,
                                   relevance_language=args.language,
                                   published_within_days=args.within_days or None,
                                   max_results=args.max_results, order=args.order, schedule=args.schedule)
            print(f"{'Added' if created else 'Already stored'}: #{q.id} \"{q.query_text}\" ({q.schedule})")
        return 0
    if args.cmd == "list-queries":
        from sqlalchemy import select
        from .models import DiscoveryQuery
        with session_scope() as s:
            for q in s.scalars(select(DiscoveryQuery).order_by(DiscoveryQuery.id)):
                print(f"#{q.id} [{q.schedule}{'' if q.enabled else ', disabled'}] \"{q.query_text}\" "
                      f"region={q.region_code} lang={q.relevance_language} last_run={q.last_run_at}")
        return 0
    if args.cmd == "report":
        from .services.reports import build_report
        with session_scope() as s:
            r = build_report(s, args.type, args.topic)
            print(r.body_markdown)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
