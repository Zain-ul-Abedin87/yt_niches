"""Command line entry points. Run from the repo root:

    python -m backend.app.cli add-channel https://www.youtube.com/@handle --niche "space"
    python -m backend.app.cli collect
    python -m backend.app.cli quota
    python -m backend.app.cli serve
    python -m backend.app.cli seed-profiles          # add the channels in config/channel_profiles.json
    python -m backend.app.cli add-query "ar-15 build" --niche firearms --schedule daily
    python -m backend.app.cli add-query "bug out bag" --markets US,GB,CA,AU   # one search, several markets
    python -m backend.app.cli compare-markets "bug out bag"   # latest results per market, no quota
    python -m backend.app.cli compare-queries 3 7 9           # 2 to 5 saved searches side by side, no quota
    python -m backend.app.cli discover               # run due scheduled queries (quota-aware)
    python -m backend.app.cli search "lever action rifle" --length long   # search YouTube now, print results
    python -m backend.app.cli refresh-observed       # daily raw observation of discovered channels
    python -m backend.app.cli report emerging_discovery
    python -m backend.app.cli daily                  # everything the scheduled task runs
    python -m backend.app.cli mcp                    # local MCP server for Claude Code (stdio)
    python -m backend.app.cli export-user-data       # your profiles, notes, queries, saved briefs, keyword evidence, opportunities -> database/exports/*.json
    python -m backend.app.cli import-user-data FILE --dry-run   # show what a restore would add, change nothing
    python -m backend.app.cli db-info                # which database file is in use, and what it holds
    python -m backend.app.cli doctor                 # check the setup (read-only), with the fix for each problem
    python -m backend.app.cli restore-test           # prove the newest backup restores (reads only, writes nothing)
    python -m backend.app.cli live-check             # live API check, Day 1 now and Day 2 20+ hours later
    python -m backend.app.cli register-owned-channel --profile KEY [--apply]   # add a new channel of yours (Phase A)
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import sys
from dataclasses import asdict

from .config import REPO_ROOT, get_settings

DEFAULT_EXPORT_DIR = REPO_ROOT / "database" / "exports"
from .db import session_scope
from .migrate import MigrationBlocked, default_backup_dir, safe_upgrade_to_head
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


def _snapshot_or_stop(settings, backup_dir):
    """One new independent backup before a write. None (and a message) if it couldn't be made:
    the caller then writes nothing. Existing backups are never touched."""
    from pathlib import Path

    from .services.backup import BackupFailed, create_snapshot
    try:
        return create_snapshot(settings.resolved_database_url(), Path(backup_dir))
    except (BackupFailed, ValueError) as exc:
        print(f"Not changed: the backup could not be made ({exc}), so nothing was written.", file=sys.stderr)
        return None


def _fix_ownership(args, settings, db_path) -> int:
    from pathlib import Path

    from .services.ownership_fix import apply_ownership_fix, format_plan, plan_ownership_fix
    cfg = Path(args.file) if args.file else None
    print(f"database: {db_path or settings.database_url}")
    with session_scope() as s:
        plan = plan_ownership_fix(s, cfg)
        if not args.apply or not plan.has_work:
            print("\n".join(format_plan(plan, applied=False)))
            return 0
    snap = _snapshot_or_stop(settings, args.dir)
    if snap is None:
        return 2
    print(f"backup: {snap.name}")
    with session_scope() as s:
        plan = plan_ownership_fix(s, cfg)
        apply_ownership_fix(s, plan, cfg)
    print("\n".join(format_plan(plan, applied=True)))
    return 0


def _groups(args, settings, db_path) -> int:
    from pathlib import Path

    from sqlalchemy import select

    from .models import Channel
    from .services import groups as G
    with session_scope() as s:
        G.ensure_default_groups(s)
        if args.gcmd == "list":
            for g in G.list_groups(s):
                print(f"{g.slug}: {g.name}")
                chans = list(s.scalars(select(Channel).where(G.in_group(g)).order_by(Channel.title)))
                links = G.links_of(s, [c.id for c in chans])
                for c in chans:
                    link = next(l for l in links[c.id] if l.group_id == g.id)
                    print(f"    {link.role:<11}{c.youtube_channel_id}  {c.title}  ({link.reason or 'no reason recorded'})")
                if not chans:
                    print("    (no channels linked)")
            return 0
        if args.gcmd == "create":
            try:
                g = G.create_group(s, args.slug, args.name, args.description)
            except G.GroupError as exc:
                print(f"Not added: {exc}", file=sys.stderr)
                return 2
            print(f"Added research group {g.slug} ({g.name}). It is empty until you link channels.")
            return 0
        if args.gcmd in ("link", "unlink"):
            ch = s.scalar(select(Channel).where(Channel.youtube_channel_id == args.channel))
            if ch is None:
                print(f"{args.channel} is not in this database.", file=sys.stderr)
                return 2
            try:
                if args.gcmd == "link":
                    G.link_channel(s, ch, args.group, args.role, reason=args.reason or "Linked with the CLI")
                    print(f"Linked {ch.title or ch.youtube_channel_id} to {args.group} as {args.role}.")
                else:
                    done = G.unlink_channel(s, ch, args.group, reason="Removed with the CLI")
                    print("Removed." if done else "It wasn't in that group.")
            except G.GroupError as exc:
                print(f"Not changed: {exc}", file=sys.stderr)
                return 2
            return 0
        # repair
        print(f"database: {db_path or settings.database_url}")
        plan = G.plan_owned_links(s)
        lines = [f"Would remove {l.group.slug}:{l.role} link of channel #{l.channel_id} (your own channel)"
                 for l in plan.drop_wrong]
        lines += [f"Would add {ch.title or ch.youtube_channel_id} to {slug} as owned" for ch, slug in plan.add_owned]
        if not plan.has_work or not args.apply:
            print("\n".join(lines + plan.notes) or "Nothing to repair.")
            if plan.has_work:
                print("Preview only: nothing was written. Run again with --apply (a backup is made first).")
            return 0
    snap = _snapshot_or_stop(settings, args.dir)
    if snap is None:
        return 2
    print(f"backup: {snap.name}")
    with session_scope() as s:
        plan = G.plan_owned_links(s)
        G.apply_owned_links(s, plan)
        print(f"Done: {len(plan.drop_wrong)} wrong link(s) removed, {len(plan.add_owned)} owned link(s) added.")
    return 0


# --- own analytics ---
def _own_analytics_parser(sub) -> None:
    oa = sub.add_parser("own-analytics", help="PRIVATE YouTube Analytics for your own channels (OAuth, read-only). "
                                              "Off unless YTI_OWN_ANALYTICS_ENABLED=true")
    osub = oa.add_subparsers(dest="oa_cmd", required=True)
    osub.add_parser("status", help="Feature flag, client file, and each owned channel's authorization (no network)")
    a = osub.add_parser("authorize", help="Authorize ONE owned channel in your browser (read-only scopes)")
    a.add_argument("--channel", required=True, help="channel ID, profile key (e.g. futurestech) or @handle")
    f = osub.add_parser("fetch", help="Verify authorization, then fetch analytics (all authorized channels by default)")
    f.add_argument("--channel", action="append", help="limit to this channel (repeatable)")
    f.add_argument("--days", type=int, help="days ending yesterday (UTC); default YTI_OWN_ANALYTICS_DEFAULT_DAYS")
    v = osub.add_parser("verify", help="Re-check authorization now (Developer Policies III.E.4.b, every 30 days)")
    v.add_argument("--channel", action="append")
    r = osub.add_parser("revoke", help="Revoke at Google (flag on), delete the local token and all stored analytics")
    r.add_argument("--channel", required=True)
    rs = osub.add_parser("reach-setup", help="Thumbnail impressions and CTR: preview, or with --apply create, the "
                                             "YouTube Reporting API job (channel_reach_basic_a1) for ONE owned channel. "
                                             "The first report is ready about 48 hours later.")
    rs.add_argument("--channel", required=True)
    rs.add_argument("--apply", action="store_true", help="create the job (without it: preview only, nothing created)")
    rr = osub.add_parser("reach-remove", help="Delete this app's reach job at Google and the stored impressions/CTR rows")
    rr.add_argument("--channel", required=True)


def _own_analytics(args, settings) -> int:
    from .services.own_analytics import DISABLED_MESSAGE, OwnAnalyticsError
    from .services.own_analytics import service as OS
    from .services.own_analytics.store import show
    from .services.own_analytics.token_store import TokenStore, client_secrets_path, dpapi_available

    store = TokenStore.from_settings(settings)
    if args.oa_cmd == "status":
        print("Own-channel analytics (PRIVATE: your channels only, never mixed with competitor data)")
        print(f"feature flag: {'ENABLED' if settings.own_analytics_enabled else 'disabled'}")
        if not settings.own_analytics_enabled:
            print(DISABLED_MESSAGE)
        cs = client_secrets_path(settings)
        print(f"OAuth client file: {cs} ({'found' if cs.exists() else 'missing'})")
        print(f"token folder: {store.dir} (protection: {'Windows DPAPI' if dpapi_available() else 'file permissions only'})")
        with session_scope() as s:
            for st in OS.status(s, settings, store):
                a = st.summary["authorization"]
                run = st.summary["run"]
                line = f"- {st.key} ({st.channel_id}, {st.niche or 'no niche'}): token file {'yes' if st.token_file else 'no'}"
                if a:
                    line += f"; authorization {a['status']}"
                    if a["last_verified_at"]:
                        line += f", last verified {a['last_verified_at']:%Y-%m-%d %H:%M} UTC"
                    if a["reverify_by"]:
                        line += f", data deleted unless verified again by {a['reverify_by']:%Y-%m-%d}"
                    if a["last_error"]:
                        line += f"; last error: {a['last_error'][:160]}"
                else:
                    line += "; never authorized"
                if run:
                    line += f"; latest data {run.start_date}..{run.end_date} ({run.status}, {st.summary['rows_stored']} rows)"
                print(line)
        return 0
    if args.oa_cmd == "revoke":
        deps = OS.default_deps(settings) if settings.own_analytics_enabled else OS.Deps(None, store)  # off: no network
        try:
            with session_scope() as s:
                for m in OS.revoke_channel(s, settings, args.channel, deps):
                    print(m)
        finally:
            if deps.http is not None:
                deps.http.close()
        return 0
    if not settings.own_analytics_enabled:
        print(DISABLED_MESSAGE, file=sys.stderr)
        return 2
    deps = OS.default_deps(settings)
    try:
        with session_scope() as s:
            if args.oa_cmd == "authorize":
                r = OS.authorize_channel(s, settings, args.channel, deps)
                print(f"Authorized {r['key']} ({r['channel_id']}). Token stored with {r['token_protection']} protection.")
                return 0
            if args.oa_cmd == "reach-setup":
                r = OS.reach_setup(s, settings, args.channel, deps, apply=args.apply)
                if r["job_id"] and r["created"]:
                    print(f"{r['key']} ({r['channel_id']}): reporting job created ({r['job_id']}). Google makes the "
                          "first daily report in about 48 hours; then own-analytics fetch adds impressions and CTR.")
                elif r["job_id"]:
                    print(f"{r['key']} ({r['channel_id']}): a reach reporting job already exists ({r['job_id']}); "
                          f"{'saved for fetch' if args.apply else 'nothing changed (add --apply to use it)'}.")
                else:
                    print(f"{r['key']} ({r['channel_id']}): PREVIEW. No reach job exists. With --apply this creates "
                          "one Reporting API job (channel_reach_basic_a1: impressions and impressions CTR per video "
                          "per day). Read-only for your channel; remove it any time with own-analytics reach-remove.")
                return 0
            if args.oa_cmd == "reach-remove":
                r = OS.reach_remove(s, settings, args.channel, deps)
                print(f"{r['channel_id']}: job deleted at Google: {r['job_deleted'] or 'none found'}; "
                      f"stored reach rows deleted: {r['rows_deleted']}")
                return 0
            targets = args.channel or [st.channel_id for st in OS.status(s, settings, store) if st.token_file]
            if not targets:
                print("No owned channel is authorized yet. Run: own-analytics authorize --channel <id or key>")
                return 1
            failed = 0
            for ch in targets:
                try:
                    if args.oa_cmd == "verify":
                        r = OS.verify_channel(s, settings, ch, deps)
                        print(f"{r['channel_id']}: still authorized (verified {r['verified_at']:%Y-%m-%d %H:%M} UTC); "
                              f"rows of deleted videos removed: {r['rows_deleted']}")
                    else:
                        run = OS.fetch_channel(s, settings, ch, deps, days=args.days)
                        print(f"{run.youtube_channel_id}: {run.status}, {run.start_date}..{run.end_date}")
                        for name, m in json.loads(run.reports_json).items():
                            detail = m.get("reason") or "; ".join(m.get("errors", [])) or f"{m.get('rows', 0)} rows"
                            print(f"  {name}: {m['status']} ({detail[:200]})")
                except OwnAnalyticsError as exc:
                    failed += 1
                    print(f"{ch}: {exc}", file=sys.stderr)
            return 1 if failed else 0
    except OwnAnalyticsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        deps.http.close()
# --- end own analytics ---


# --- phase A docs/tools ---
def _add_phase_a_parsers(sub) -> None:
    rt = sub.add_parser("restore-test", help="Check that a backup can be restored, without restoring it: copies it "
                                             "to a temp folder, runs an integrity check, compares the migration "
                                             "revision and row counts. Never writes the live database or the backup.")
    rt.add_argument("--backup", help="backup file to test (default: the newest yti-*.db in the backup folder)")
    rt.add_argument("--dir", default=str(default_backup_dir()), help="backup folder to look in")


def _tester_command(args, settings) -> int:
    """Per-tester copies for the interactive private beta. Never writes to the owner's database."""
    import os

    from .services import tester_copies as TC
    try:
        if args.cmd == "tester-create":
            r = TC.create_copy(args.name, args.groups.split(","), source_url=settings.resolved_database_url(),
                               port=args.port, hosts=args.hosts)
            print(f"Tester copy {r.name}: {r.db}")
            print(f"Groups: {', '.join(r.groups)} | channels {r.counts.get('channels', 0)}, videos "
                  f"{r.counts.get('videos', 0)}, saved searches {r.counts.get('discovery_queries', 0)}")
            print(f"Port {r.port}. Password (give it to this tester only): {r.password}")
            print(f"Start it with: python -m backend.app.cli tester-serve {r.name}")
            return 0
        if args.cmd == "tester-list":
            rows = TC.list_testers()
            for t in rows:
                print(f"{t['name']}: port {t['port']}, groups {', '.join(t['groups'])}, made {t['created_at']}")
            print(f"{len(rows)} tester cop{'y' if len(rows) == 1 else 'ies'} (at most {TC.MAX_TESTERS}).")
            return 0
        if args.cmd == "tester-remove":
            if not args.yes:
                print(f"This deletes tester {args.name}'s copy and everything they saved. Add --yes to do it.")
                return 1
            print("Removed." if TC.remove_copy(args.name) else "No such tester.")
            return 0
        cfg = TC.load_config(args.name)
        os.environ.update(TC.serve_env(cfg))
        get_settings.cache_clear()
        from .services.tester_access import interactive_problems
        problems = interactive_problems(get_settings())
        if problems:
            print("Not started: " + "; ".join(problems))
            return 1
        import uvicorn
        r = TC.apply_retention(get_settings().snapshot_retention_days)
        TC.start_retention_loop(get_settings().snapshot_retention_days)
        print(f"Retention ({get_settings().snapshot_retention_days} days) applied: {r}")
        print(f"Tester {cfg['name']} on http://{args.host}:{cfg['port']}/ (saves stay in {cfg['db']})")
        uvicorn.run("backend.app.main:create_app", factory=True, host=args.host, port=cfg["port"])
        return 0
    except TC.TesterCopyError as exc:
        print(f"Error: {exc}")
        return 1


def _phase_a_command(args, settings) -> int | None:
    """Commands that must run before any migration because they only read. None = not ours."""
    if args.cmd in ("tester-create", "tester-serve", "tester-list", "tester-remove"):
        return _tester_command(args, settings)
    if args.cmd == "restore-test":
        from pathlib import Path

        from .services.dbinfo import database_path
        from .services.restore_test import format_report, run_restore_test
        rep = run_restore_test(Path(args.backup) if args.backup else None,
                               database_path(settings.resolved_database_url()), REPO_ROOT,
                               backup_dir=Path(args.dir))
        print("\n".join(format_report(rep)))
        return 0 if rep.passed else 1
    return None
# --- end phase A docs/tools ---


def _main(argv: list[str] | None) -> int:
    parser = argparse.ArgumentParser(prog="yti")
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add-channel", help="Add or refresh one of your registered channels (listed as owned in config/channel_profiles.json)")
    a.add_argument("url")
    a.add_argument("--niche")
    a.add_argument("--category")
    a.add_argument("--markets", help="comma list, e.g. US,UK")
    co = sub.add_parser("collect", help="Refresh tracked channels and their recent uploads")
    co.add_argument("--channel", type=int, action="append",
                    help="only this channel (database id, repeatable); it must be owned or tracked")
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
    aq.add_argument("--order", default="relevance", choices=["relevance", "date", "viewCount"])
    aq.add_argument("--length", default="any", choices=["any", "short", "medium", "long"],
                    help="YouTube's videoDuration filter: short < 4 min, medium 4-20 min, long > 20 min")
    aq.add_argument("--schedule", default="manual", choices=["manual", "daily", "weekly"])
    aq.add_argument("--group", help="research group slug (e.g. firearms-survival, technology); "
                                    "leave out for global discovery in any niche")
    se = sub.add_parser("search", help="Search YouTube now with words you type and print the results in API order "
                                       "(1 search unit; the same search within 20 h shows stored results)")
    se.add_argument("text")
    se.add_argument("--region", default="US", help="two-letter country code, or '' for any region")
    se.add_argument("--language", default="en", help="relevanceLanguage, or '' for any language")
    se.add_argument("--within-days", type=int, default=30, help="publishedAfter window; 0 = no filter")
    se.add_argument("--max-results", type=int, default=25)
    se.add_argument("--order", default="relevance", choices=["relevance", "date", "viewCount"])
    se.add_argument("--length", default="any", choices=["any", "short", "medium", "long"])
    se.add_argument("--niche")
    se.add_argument("--again", action="store_true", help="spend 1 search unit even if it ran in the last 20 hours")
    lq = sub.add_parser("link-query", help="Put saved searches under a niche by name (no YouTube call). "
                                           "A niche named like an Explore Niches category, e.g. Technology, "
                                           "makes that category show the search's stored results")
    lq.add_argument("ids", type=int, nargs="+", help="saved search numbers from list-queries")
    lq.add_argument("--niche", required=True)
    sub.add_parser("list-queries", help="List stored discovery queries")
    cm = sub.add_parser("compare-markets", help="Latest stored results of one search in each market it was saved for")
    cm.add_argument("text")
    cm.add_argument("--language", default="en")
    cm.add_argument("--group", default=None, help="research group, needed when the text is saved in two groups")
    cq = sub.add_parser("compare-queries", help="Latest stored results of 2 to 5 saved searches side by side")
    cq.add_argument("ids", nargs="+", help="search numbers from list-queries, e.g. 3 7 9")
    d = sub.add_parser("discover", help="Run due scheduled discovery queries (or --query ID ...)")
    d.add_argument("--query", type=int, nargs="*")
    d.add_argument("--force", action="store_true", help="run even if it ran in the last 20 hours")
    sub.add_parser("refresh-observed", help="Record today's raw observation for discovered channels")
    rp = sub.add_parser("report", help="Build a report")
    rp.add_argument("type", choices=["daily_research", "weekly_competitor", "emerging_discovery", "quota", "topic"])
    rp.add_argument("--topic", type=int)
    rp.add_argument("--group", default="all", help="research group slug, or 'all' (each group its own section)")
    gr = sub.add_parser("groups", help="Research groups: list, create, link/unlink channels, repair your channels' "
                                       "group links (repair is a preview unless --apply). No API calls.")
    gsub = gr.add_subparsers(dest="gcmd", required=True)
    gsub.add_parser("list", help="List groups and the channels linked to each")
    gc = gsub.add_parser("create", help="Add a research group (starts empty)")
    gc.add_argument("slug")
    gc.add_argument("name")
    gc.add_argument("--description")
    gl = gsub.add_parser("link", help="Link a channel to a group explicitly")
    gl.add_argument("channel", help="YouTube channel ID (UC...)")
    gl.add_argument("group")
    gl.add_argument("--role", default="competitor", choices=["competitor", "reference", "research"])
    gl.add_argument("--reason")
    gu = gsub.add_parser("unlink", help="Remove a channel from a group (history is kept)")
    gu.add_argument("channel")
    gu.add_argument("group")
    grr = gsub.add_parser("repair", help="Put your own channels in the groups config/channel_profiles.json gives "
                                         "them. Preview by default; --apply backs up first.")
    grr.add_argument("--apply", action="store_true")
    grr.add_argument("--dir", default=str(default_backup_dir()), help="where the backup goes")
    dl = sub.add_parser("daily", help="Scheduled run: collect, observe, discover, retention, reports")
    dl.add_argument("--weekly-report", action="store_true", help="also build the weekly competitor report")
    dl.add_argument("--if-needed", action="store_true",
                    help="do nothing if a run already succeeded today (or one is in progress, or 3 ran today)")
    dl.add_argument("--check", action="store_true",
                    help="only say whether a run is needed: exit 0 = needed, 3 = not needed; nothing runs")
    dl.add_argument("--record-skip", action="store_true",
                    help="with --check: when no run is needed, record a 'skipped' run with the reason (used by "
                         "the scheduled task, so a skipped try shows on the Automation page)")
    wr = sub.add_parser("watch-run", help="Phase 4 scheduled watching: run the due watch items, only when scheduled "
                                          "watching is switched on with a daily quota allowance (Watchlist page). "
                                          "Off by default; never calls AI; registers no Windows task.")
    wr.add_argument("--check", action="store_true", help="only show what is due and the allowance left; nothing runs")
    sub.add_parser("watch-alerts", help="Phase 4: add the in-app alerts stored data calls for (no API, no AI)")
    sub.add_parser("mcp", help="Run the local MCP server over stdio (for Claude Code)")
    sub.add_parser("quota", help="Show today's quota usage")
    bk = sub.add_parser("backup", help="Make one new, independent database backup (existing backups are never "
                                       "changed), plus a user-data export")
    bk.add_argument("--dir", default=str(default_backup_dir()))
    bk.add_argument("--keep", type=int, default=14, help="with --prune-old: number of newest backups to keep")
    bk.add_argument("--no-create", action="store_true", help="don't make a new backup")
    bk.add_argument("--prune-old", action="store_true",
                    help="separate clean-up of EXISTING backups (delete beyond --keep, apply the 30-day rule, VACUUM). "
                         "Preview unless --apply is given")
    bk.add_argument("--apply", action="store_true", help="with --prune-old: really change and delete old backup files")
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
    di = sub.add_parser("db-info", help="Show which database file is in use, where that path comes from, "
                                        "and how many rows each table holds. Safe to paste: no key, no API content.")
    di.add_argument("--json", action="store_true")
    dr = sub.add_parser("doctor", help="Check the local setup and print the fix for each problem. Read-only: "
                                       "no migrations, no API calls. Safe to paste: no key, no API content.")
    dr.add_argument("--json", action="store_true")
    rc_ = sub.add_parser("relevance-check", help="Why was each discovered channel found? Shows the search, the matched "
                         "video, its category and the matched words, and flags likely off-topic channels. "
                         "Read-only by default (database opened mode=ro); --apply only adds/removes the "
                         "'likely_off_topic' label, after a backup.")
    rc_.add_argument("--apply", action="store_true", help="store the labels (a database backup is made first)")
    rc_.add_argument("--all", action="store_true", help="also list on-topic channels (default: off-topic only)")
    lc = sub.add_parser("live-check", help="Check the app against the real YouTube API in a separate database "
                                           "(Day 1, then Day 2 20+ hours later). Prints a paste-safe summary.")
    lc.add_argument("--query", help="a search to test discovery with (default: your first saved query)")
    lc.add_argument("--restart", action="store_true", help="discard the check's own database and start at Day 1")
    lc.add_argument("--no-seed", action="store_true",
                    help="after a passing Day 1, don't add your channels to your own database")
    fo = sub.add_parser("fix-ownership", help="Make the channels config/channel_profiles.json lists as owned "
                                             "owned in this database, with its niche. Preview by default; "
                                             "--apply backs up first. No API calls.")
    fo.add_argument("--apply", action="store_true", help="write the changes (a database backup is made first)")
    fo.add_argument("--file")
    fo.add_argument("--dir", default=str(default_backup_dir()), help="where the backup goes")
    idb = sub.add_parser("init-db", help="Set up a new database, or with --apply migrate one that holds data "
                                         "(a backup is made first)")
    idb.add_argument("--apply", action="store_true", help="migrate a database that already holds data")
    srv = sub.add_parser("serve", help="Run the dashboard")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8000)
    tc = sub.add_parser("tester-create", help="Make a tester's own copy (data/testers/NAME.db) with only the "
                                              "research groups you share. Your database is only read.")
    tc.add_argument("name")
    tc.add_argument("--groups", required=True, help="comma-separated group slugs, e.g. technology")
    tc.add_argument("--port", type=int, help="default: the next free port from 8101")
    tc.add_argument("--hosts", default="", help="host names testers use to reach it (e.g. your PC's LAN address)")
    ts = sub.add_parser("tester-serve", help="Serve one tester's copy: their password, saves on, no YouTube key, "
                                             "no AI, no automation")
    ts.add_argument("name")
    ts.add_argument("--host", default="127.0.0.1")
    sub.add_parser("tester-list", help="List tester copies (no passwords)")
    tr = sub.add_parser("tester-remove", help="Delete one tester's copy and its config")
    tr.add_argument("name")
    tr.add_argument("--yes", action="store_true", help="really delete it")
    _phase_a_add_parsers(sub)  # --- phase A backend --- (commands defined at the end of this file)
    _own_analytics_parser(sub)  # --- own analytics ---
    _add_phase_a_parsers(sub)  # --- phase A docs/tools ---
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

    rc = _phase_a_command(args, settings)  # --- phase A docs/tools --- (read-only, before any migration)
    if rc is not None:
        return rc

    if args.cmd == "relevance-check" and not args.apply:  # before upgrade_to_head: only looks
        return _relevance_check(settings, show_all=args.all)

    if args.cmd == "doctor":  # before upgrade_to_head: doctor only looks
        from .services.doctor import checks_json, format_checks, run_doctor
        checks = run_doctor(settings)
        print(checks_json(checks) if args.json else "\n".join(format_checks(checks)))
        return 1 if any(c.status == "FAIL" for c in checks) else 0

    from .services.dbinfo import database_path
    db_path = database_path(settings.resolved_database_url())
    db_existed = db_path.exists() if db_path is not None else None
    # Back up before any migration: a database with data that is behind the latest revision
    # gets an independent before-migration backup first; if that fails nothing is migrated.
    try:
        up = safe_upgrade_to_head(allow_migration=True if args.cmd == "init-db" and args.apply else None)
    except MigrationBlocked as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    if up.migrated and up.backup is not None:
        print(f"Migrated the database from {up.from_revision or 'no revision'} to {up.to_revision}; "
              f"backup made first: {up.backup.name}", file=sys.stderr)
    if args.cmd == "db-info":
        return _db_info(settings, db_existed, as_json=args.json)
    if args.cmd == "live-check":
        from .services.dbinfo import setting_source
        from .services.live_check import run_live_check
        out = run_live_check(key=settings.youtube_api_key, key_source=setting_source("YTI_YOUTUBE_API_KEY"),
                             real_db_url=settings.resolved_database_url(), query=args.query,
                             restart=args.restart, seed_real_db=not args.no_seed)
        print("\n".join(out.lines))
        if out.summary_path:
            print(f"\nSummary saved to {out.summary_path}")
        return out.exit_code
    if args.cmd == "relevance-check":  # --apply
        from .services.backup import create_snapshot
        snap = create_snapshot(settings.resolved_database_url(), default_backup_dir(), label="before-relevance")
        print(f"Backup made first: {snap.name}")
        return _relevance_check(settings, show_all=args.all, apply=True)
    if args.cmd == "init-db":
        print("Database is at the latest migration.")
        return 0
    if args.cmd == "own-analytics":  # --- own analytics ---
        return _own_analytics(args, settings)

    if args.cmd in PHASE_A_COMMANDS:  # --- phase A backend ---
        return _phase_a_dispatch(args, settings, db_path)

    if args.cmd == "fix-ownership":
        return _fix_ownership(args, settings, db_path)

    if args.cmd == "groups":
        return _groups(args, settings, db_path)

    if args.cmd == "backup":
        from pathlib import Path

        from .services.backup import plan_prune, prune_backups
        print(f"database: {db_path or settings.database_url}")
        r_errors: dict[str, str] = {}
        if not args.no_create:
            snap = _snapshot_or_stop(settings, args.dir)
            if snap is None:
                return 1
            print(f"created: {snap.name} (existing backups were not touched)")
        else:
            print("created: none")
        if args.prune_old:
            keep = max(1, args.keep)
            if not args.apply:
                pp = plan_prune(Path(args.dir), keep=keep)
                for name in pp.delete:
                    print(f"would delete (older than the newest {keep}): {name}")
                for name in pp.clean:
                    print(f"would rewrite with the 30-day rule (migrate + clean + VACUUM): {name}")
                print("Preview only: no backup file was changed. Add --apply to clean up old backups.")
            else:
                r = prune_backups(Path(args.dir), keep=keep, retention_days=settings.snapshot_retention_days)
                for name in r.removed_old:
                    print(f"removed (older than the newest {keep}): {name}")
                for name, counts in r.retention.items():
                    print(f"30-day rule applied to {name}: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
                for name, err in r.errors.items():
                    print(f"FAILED to clean {name}: {err}. This file may hold API data older "
                          f"than 30 days; fix or delete it.", file=sys.stderr)
                r_errors = r.errors
        export_failed = False
        if not args.no_export:
            from .services.user_data import write_export
            try:
                with session_scope() as s:
                    path, doc, removed = write_export(s, Path(args.export_dir), keep=max(1, args.keep_exports))
                print(f"user-data export: {path.name} (" + ", ".join(f"{k}={v}" for k, v in doc["counts"].items()) + ")")
                # The built-in research groups exist in every database, so they don't count as your data.
                if not any(v for k, v in doc["counts"].items() if k != "research_groups"):
                    print("warning: the user-data export is empty: this database holds none of your own data. "
                          "Run `python -m backend.app.cli db-info` to check which database this is.", file=sys.stderr)
                for name in removed:
                    print(f"removed export (older than the newest {args.keep_exports}): {name}")
            except Exception as exc:  # the database backup above still stands
                export_failed = True
                print(f"FAILED to write the user-data export: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2 if (r_errors or export_failed) else 0

    if args.cmd in ("export-user-data", "import-user-data"):
        return _user_data(args, settings, db_existed)

    from .services.runtime import build_client, build_quota

    if args.cmd == "quota":
        q = build_quota(settings)
        for b in q.budgets:
            print(f"{b}: {q.used_today(b)}/{q.budgets[b]} units used today (Pacific day)")
        return 0

    if args.cmd in ("add-query", "link-query", "list-queries", "compare-markets", "compare-queries", "report"):
        return _offline(args)

    if args.cmd == "watch-alerts":
        from .services.alerts import refresh_alerts
        with session_scope() as s:
            print(f"{refresh_alerts(s, settings)} new alert(s)")
        return 0

    if args.cmd == "watch-run":
        from .collectors.youtube_client import MissingApiKey
        from .services import watch_scheduler as WS
        with session_scope() as s:
            auto = WS.load_settings(s)
            due = WS.due_items(s, datetime.now(timezone.utc))
            left = max(0, auto.daily_units - WS.watch_units_today(s, datetime.now(timezone.utc)))
            print(f"scheduled watching: {'on' if auto.enabled else 'off'}; allowance left today: {left} units; "
                  f"due items: {len(due)}")
            if args.check or not auto.enabled:
                return 0 if auto.enabled else 3
        try:
            client = build_client(settings)
        except MissingApiKey as exc:
            print(f"not started: {exc}", file=sys.stderr)
            return 3
        with session_scope() as s:
            res = WS.run_watches(s, client, settings, scheduled=True)
        print(f"watch run {res.status}: {res.summary}")
        return {"succeeded": 0, "skipped": 0, "partial": 2}.get(res.status, 1)

    if args.cmd == "daily":
        from .collectors.youtube_client import MissingApiKey
        from .services.automation import daily_status, run_daily
        from .services.collection import JobAlreadyRunning
        if args.check or args.if_needed:
            with session_scope() as s:
                needed, reason = daily_status(s, settings)
            print(f"daily run {'needed' if needed else 'not needed'}: {reason}")
            if args.check:
                if not needed and args.record_skip:
                    from .services.automation import record_skipped_run
                    with session_scope() as s:
                        record_skipped_run(s, reason)
                return 0 if needed else 3
            if not needed:
                from .services.automation import record_skipped_run
                with session_scope() as s:
                    record_skipped_run(s, reason)
                return 0
        try:
            client = build_client(settings)
        except MissingApiKey as exc:  # retention, reports and compaction still run
            client = None
            print(f"warning: {exc} Only the steps that need no API will run.", file=sys.stderr)
        print(f"database: {db_path or settings.database_url}", file=sys.stderr)
        try:
            with session_scope() as s:
                r = run_daily(s, client, settings, weekly_report=args.weekly_report,
                              backup_dir=default_backup_dir())  # --- phase A backend --- (auto backup clean-up)
        except JobAlreadyRunning as exc:
            print(f"not started: {exc}", file=sys.stderr)
            from .services.automation import record_skipped_run
            with session_scope() as s:
                record_skipped_run(s, str(exc))
            return 3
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

    if args.cmd == "search":
        from .services.discovery import InvalidQuery
        from .services.video_search import latest_run_results, live_search
        with session_scope() as s:
            try:
                ls = live_search(s, client, args.text, niche=args.niche, region_code=args.region or None,
                                 relevance_language=args.language or None,
                                 published_within_days=args.within_days or None, max_results=args.max_results,
                                 order=args.order, video_duration=args.length, again=args.again)
            except InvalidQuery as exc:
                print(f"Not run: {exc}", file=sys.stderr)
                return 2
            print(ls.message)
            res = latest_run_results(s, ls.query.id)
            for r in res.rows if res else []:
                vs, c = r.video_snapshot, r.channel
                views = f"{vs.view_count:,}" if vs and vs.view_count is not None else "-"
                print(f"{r.position:>3}  {r.youtube_video_id}  views {views:>12}  "
                      f"{(c.title if c else r.youtube_channel_id)[:40]:<40}  {(r.title or '')[:70]}")
            print(f"Saved as search #{ls.query.id}; dashboard: /videos?search={ls.query.id}")
        return 0 if ls.result is None or not ls.result.errors else 2

    if args.cmd == "refresh-observed":
        from .services.discovery import refresh_observed_channels
        with session_scope() as s:
            print(f"Observed {refresh_observed_channels(s, client)} channels.")
        return 0

    if args.cmd == "add-channel":
        from .services.channels import OwnershipNotAuthorized, add_owned_channel
        try:
            with session_scope() as s:
                ch, created = add_owned_channel(s, client, args.url, category_label=args.category,
                                                niche_label=args.niche, target_markets=args.markets)
                print(f"{'Added' if created else 'Refreshed'}: {ch.title} ({ch.youtube_channel_id})")
        except OwnershipNotAuthorized as exc:
            print(f"Refused: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.cmd == "collect":
        from .services.collection import collect_tracked_channels
        with session_scope() as s:
            r = collect_tracked_channels(s, client, recent_uploads=settings.recent_uploads_per_channel,
                                         retention_days=settings.snapshot_retention_days,
                                         channel_ids=args.channel)
        print(json.dumps(asdict(r), indent=2, default=str))
        return 0 if r.status == "succeeded" else 2
    return 1


def _db_info(settings, db_existed: bool | None, *, as_json: bool) -> int:
    from .services.dbinfo import collect_info, format_info
    with session_scope() as s:
        info = collect_info(s, settings, existed_before=db_existed)
    if as_json:
        d = asdict(info)
        d["has_user_data"], d["has_api_data"] = info.has_user_data, info.has_api_data
        print(json.dumps(d, indent=2, default=str))
    else:
        print("\n".join(format_info(info)))
    return 0


def _user_data(args, settings, db_existed: bool | None) -> int:
    from pathlib import Path

    from .services.dbinfo import database_path
    from .services.user_data import UserDataError, import_user_data, load_export, write_export
    db_path = database_path(settings.resolved_database_url())
    print(f"Database: {db_path or settings.database_url}")
    if db_existed is False and args.cmd == "export-user-data":
        print("NOTE: this database file did not exist before this command, so it was just created, empty. "
              "Check YTI_DATABASE_URL in .env, or run `db-info` to list the other database files in the repo.")
    elif db_existed is False:
        print("This is a new, empty database.")
    if args.cmd == "export-user-data":
        with session_scope() as s:
            path, doc, removed = write_export(s, Path(args.dir), keep=args.keep)
            from .services.dbinfo import collect_info
            info = collect_info(s, settings, existed_before=db_existed)
        print(f"Wrote {path.resolve()}")
        print("Contains (your own data only):")
        for k, v in doc["counts"].items():
            print(f"  {k:<24}{v}")
        # The built-in research groups exist in every database, so they don't count as your data.
        if not any(v for k, v in doc["counts"].items() if k != "research_groups"):
            print("", file=sys.stderr)
            print("WARNING: every count is 0, so this export file holds nothing.", file=sys.stderr)
            print("  The export only holds what you typed in: niches, searches, channel labels, profiles, topics and "
                  "notes. It never holds YouTube data (titles, statistics, videos).", file=sys.stderr)
            if info.has_api_data:
                print(f"  This database does hold YouTube data ({info.api_counts['channels']} channels, "
                      f"{info.api_counts['videos']} videos), but none of it is yours to export.", file=sys.stderr)
            else:
                print("  This database is completely empty. Either nothing has been set up yet (seed-profiles and "
                      "add-query come first), or this is not the database you meant.", file=sys.stderr)
            if info.other_databases:
                print("  Other database files in this repo:", file=sys.stderr)
                for o in info.other_databases[:5]:
                    print(f"    {o.path} ({o.size_bytes} bytes, modified {o.modified:%Y-%m-%d %H:%M} UTC)",
                          file=sys.stderr)
            print("  Run `python -m backend.app.cli db-info` for the full picture.", file=sys.stderr)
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


def _categories_for_query(session, q) -> list[str]:
    """Names of the Explore Niches categories that count this saved search (reads stored rows only)."""
    from .services import niche_radar as NR
    out = []
    for cat in NR.load_categories(session):
        if any(x.id == q.id for x in NR._queries_for(session, cat, None)):
            out.append(cat.name)
    return out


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
                                           schedule=args.schedule, group=args.group)
            except InvalidQuery as exc:
                print(f"Not saved: {exc}", file=sys.stderr)
                return 2
            for q, created in pairs:
                print(f"{'Added' if created else 'Already stored'}: #{q.id} \"{q.query_text}\" "
                      f"region={q.region_code} ({q.schedule})")
            print(f"Running these costs {search_cost(len(pairs))}.")
        return 0
    if args.cmd == "compare-markets":
        from .services.discovery import InvalidQuery
        from .services.markets import compare_markets, market_name
        with session_scope() as s:
            try:
                cmp = compare_markets(s, args.text, args.language, group=getattr(args, "group", None))
            except InvalidQuery as exc:
                print(f"Not compared: {exc}", file=sys.stderr)
                return 2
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
    if args.cmd == "compare-queries":
        from .services.discovery import InvalidQuery
        from .services.markets import compare_queries, describe_query
        with session_scope() as s:
            try:
                sbs = compare_queries(s, args.ids)
            except InvalidQuery as exc:
                print(exc, file=sys.stderr)
                return 2
            if sbs.missing:
                print(f"Search not found: {', '.join(f'#{i}' for i in sbs.missing)}", file=sys.stderr)
                return 1
            print("Saved searches side by side. Positions are YouTube's order for that run, not a ranking, "
                  "and not search volume or audience location.")
            for m in sbs.columns:
                when = f"{m.observed_at:%Y-%m-%d %H:%M} UTC" if m.observed_at else "never run"
                print(f"\n{m.market} {describe_query(m.query)}, latest run {when}")
                for h in m.hits:
                    ch = sbs.channels.get(h.youtube_channel_id)
                    print(f"  {h.result_position:>2}. {h.video_title}  [{ch.title if ch else h.youtube_channel_id}]")
        return 0
    if args.cmd == "add-query":
        from .services.discovery import add_query
        with session_scope() as s:
            q, created = add_query(s, args.text, niche=args.niche, region_code=args.region,
                                   relevance_language=args.language,
                                   published_within_days=args.within_days or None,
                                   max_results=args.max_results, order=args.order, schedule=args.schedule,
                                   video_duration=args.length, group=args.group)
            print(f"{'Added' if created else 'Already stored'}: #{q.id} \"{q.query_text}\" ({q.schedule})")
            cats = _categories_for_query(s, q)
            if not cats:
                print("  Explore Niches: no category counts this search (its words are not a category seed and "
                      "it has no niche named after a category). To show its results there, link it, e.g. "
                      f"link-query {q.id} --niche Technology")
        return 0
    if args.cmd == "link-query":
        from .services.discovery import InvalidQuery, link_queries
        with session_scope() as s:
            try:
                linked = link_queries(s, args.ids, args.niche)
            except InvalidQuery as exc:
                print(f"Not linked: {exc}", file=sys.stderr)
                return 2
            for q in linked:
                cats = _categories_for_query(s, q)
                shown = ", ".join(cats) if cats else "none (no category is named like this niche)"
                print(f"Linked: #{q.id} \"{q.query_text}\" -> niche \"{args.niche.strip()}\"; "
                      f"Explore Niches categories: {shown}")
        return 0
    if args.cmd == "list-queries":
        from sqlalchemy import select
        from .models import DiscoveryQuery
        with session_scope() as s:
            from .models import Niche, ResearchGroup
            niches = {n.id: n.name for n in s.scalars(select(Niche))}
            groups = {g.id: g.slug for g in s.scalars(select(ResearchGroup))}
            for q in s.scalars(select(DiscoveryQuery).order_by(DiscoveryQuery.id)):
                print(f"#{q.id} [{q.schedule}{'' if q.enabled else ', disabled'}] \"{q.query_text}\" "
                      f"region={q.region_code} lang={q.relevance_language} "
                      f"group={groups.get(q.group_id, 'none')} niche={niches.get(q.niche_id, 'none')} "
                      f"last_run={q.last_run_at}")
        return 0
    if args.cmd == "report":
        from .services.reports import build_report
        with session_scope() as s:
            from .services.groups import resolve_scope
            r = build_report(s, args.type, args.topic, group=resolve_scope(s, args.group))
            print(r.body_markdown)
        return 0
    return 1


# --- phase A backend ---------------------------------------------------------------------
# Commands added in Phase A (2026-12-16). Kept in one block so parallel edits to cli.py don't clash.
PHASE_A_COMMANDS = ("register-owned-channel", "research", "providers")


def _phase_a_add_parsers(sub) -> None:
    ro = sub.add_parser("register-owned-channel",
                        help="Register a new channel of yours from config/channel_profiles.json: checks its ID "
                             "through the YouTube API (1 unit). Preview by default; --apply backs up first.")
    ro.add_argument("--profile", required=True, help="the profile's \"key\" in config/channel_profiles.json")
    ro.add_argument("--apply", action="store_true", help="store it (a database backup is made first)")
    ro.add_argument("--file", help="another profiles file (default: config/channel_profiles.json)")
    ro.add_argument("--dir", default=str(default_backup_dir()), help="where the backup goes")


    rs = sub.add_parser("research", help="Research workflow: your audience problems, saved research briefs, "
                                         "and one owned channel's research view. Never calls YouTube.")
    rsub = rs.add_subparsers(dest="research_cmd", required=True)
    pa = rsub.add_parser("problem-add", help="Save an audience problem you found yourself (your own words)")
    pa.add_argument("--topic", type=int, required=True, help="topic id (see Topic Research)")
    pa.add_argument("--text", required=True, help="the problem, in your words")
    pa.add_argument("--words", help="up to 6 match words a video must contain to count as covering it")
    pa.add_argument("--source", help="link to where you saw it")
    pl = rsub.add_parser("problems", help="List a topic's audience problems and which stored videos contain "
                                          "their match words")
    pl.add_argument("--topic", type=int, required=True)
    bl = rsub.add_parser("briefs", help="List saved research briefs")
    bl.add_argument("--group", default="all")
    bl.add_argument("--status", choices=["draft", "reviewed", "used", "rejected"])
    bs = rsub.add_parser("brief", help="Show one saved research brief")
    bs.add_argument("id", type=int)
    br = rsub.add_parser("brief-review", help="Mark a saved brief reviewed, used or rejected")
    br.add_argument("id", type=int)
    br.add_argument("--status", required=True, choices=["draft", "reviewed", "used", "rejected"])
    br.add_argument("--note")
    rc = rsub.add_parser("channel", help="One of your channels: its group's open topics and which searches it "
                                         "has an upload for")
    rc.add_argument("channel", help="profile key, channel ID, @handle or title")
    ph = rsub.add_parser("phrases", help="Search phrases to try, built from your topic title and problem notes")
    ph.add_argument("--topic", type=int, required=True)
    from .models import KEYWORD_SOURCE_TYPES, OPPORTUNITY_STATUSES, SEARCH_INTENTS
    ka = rsub.add_parser("keyword-add", help="Record what ONE named source showed for a phrase (Trends, Keyword "
                                             "Planner, your Studio, vidIQ...). You type it; the app computes nothing.")
    ka.add_argument("--phrase", required=True)
    ka.add_argument("--source-type", required=True, choices=KEYWORD_SOURCE_TYPES)
    ka.add_argument("--observation", required=True, help="what the source showed, in your words")
    ka.add_argument("--source-url", help="link to the source (required except own_analytics)")
    ka.add_argument("--source-name", help='e.g. "Google Trends, YouTube Search, US, past 12 months"')
    ka.add_argument("--value", help="a figure exactly as the source showed it, e.g. 1K-10K or 100 (relative)")
    ka.add_argument("--intent", default="unknown", choices=SEARCH_INTENTS, help="your own label")
    ka.add_argument("--group", help="research group; omit for global research")
    ka.add_argument("--market", help="region the source was read for, e.g. US")
    ka.add_argument("--language")
    ka.add_argument("--date", help="YYYY-MM-DD you read it (default today)")
    kl = rsub.add_parser("keyword", help="One phrase: your recorded evidence by source type, its saved YouTube "
                                         "searches with dated runs, related phrases, and what's missing")
    kl.add_argument("phrase")
    kl.add_argument("--group")
    kl.add_argument("--market")
    nr = rsub.add_parser("niche", help="Global niche research from your saved searches: newly discovered "
                                       "channels with age, subscribers and uploads. Needs no owned channel.")
    nr.add_argument("phrase")
    nr.add_argument("--market")
    nr.add_argument("--language")
    nr.add_argument("--created-within-days", type=int)
    nr.add_argument("--subs-min", type=int)
    nr.add_argument("--subs-max", type=int)
    nr.add_argument("--videos-min", type=int)
    nr.add_argument("--videos-max", type=int)
    wf = rsub.add_parser("workflow", help="One research workflow for a phrase or niche, no owned channel needed: "
                                          "discovery (automated), keyword evidence, competitors, audience problems, "
                                          "opportunities, missing evidence and next actions")
    wf.add_argument("phrase")
    wf.add_argument("--group", default="global", help="research group slug, or global (records in no group)")
    wf.add_argument("--market")
    wf.add_argument("--language")
    wf.add_argument("--created-within-days", type=int)
    cr = rsub.add_parser("competitor", help="One competitor: recent uploads, your searches it appeared in, and "
                                            "your notes as facts / hypotheses / recommendations")
    cr.add_argument("channel", help="channel ID, @handle or exact title")
    oa = rsub.add_parser("opportunity-add", help="Record a content opportunity: problem, evidence, coverage, idea")
    oa.add_argument("--title", required=True)
    oa.add_argument("--group")
    oa.add_argument("--topic", type=int)
    oa.add_argument("--problem-note", type=int, help="id of an audience problem you recorded")
    oa.add_argument("--evidence", action="append", required=True,
                    help="kind:ref[:url], e.g. audience_question:12 or keyword_evidence:4; brief IDs like Q1 need --brief "
                         "(repeatable). Refs must name stored records of the same group")
    oa.add_argument("--competitor-coverage")
    oa.add_argument("--owned-coverage")
    oa.add_argument("--hypothesis")
    oa.add_argument("--recommendation")
    oa.add_argument("--channel", help="your channel this is for (same group)")
    for a in (oa,):
        a.add_argument("--audience", help="target audience, your words")
        a.add_argument("--intent", choices=SEARCH_INTENTS, help="search intent, your label")
        a.add_argument("--gap", help="the POTENTIAL content gap (not proof of demand)")
        a.add_argument("--angle", help="proposed content angle")
        a.add_argument("--market-relevance", help="which markets this suits and why")
        a.add_argument("--limitations", help="what the evidence does not show")
        a.add_argument("--brief", type=int, help="id of a saved brief of the same group")
    ou = rsub.add_parser("opportunity-update", help="Edit an opportunity or replace its evidence (kept in history)")
    ou.add_argument("id", type=int)
    ou.add_argument("--title")
    ou.add_argument("--problem")
    ou.add_argument("--audience")
    ou.add_argument("--intent", choices=SEARCH_INTENTS)
    ou.add_argument("--competitor-coverage")
    ou.add_argument("--owned-coverage")
    ou.add_argument("--gap")
    ou.add_argument("--angle")
    ou.add_argument("--market-relevance")
    ou.add_argument("--limitations")
    ou.add_argument("--hypothesis")
    ou.add_argument("--recommendation")
    ou.add_argument("--brief", type=int)
    ou.add_argument("--evidence", action="append", help="kind:ref[:url]; replaces all evidence (repeatable)")
    ou.add_argument("--note", help="why it changed")
    oh = rsub.add_parser("opportunity-history", help="Every change to one opportunity")
    oh.add_argument("id", type=int)
    oc = rsub.add_parser("opportunity-compare", help="Two to six opportunities side by side (same group only)")
    oc.add_argument("ids", type=int, nargs="+")
    tr = rsub.add_parser("title-review", help="Approve, reject or mark a saved title idea used; add feedback; "
                                              "link the published video")
    tr.add_argument("brief", type=int)
    tr.add_argument("title_index", type=int, help="1 to 7")
    tr.add_argument("--status", choices=("unreviewed", "approved", "rejected", "used"))
    tr.add_argument("--feedback")
    tr.add_argument("--video", help="the 11-character ID of your published video")
    kln = rsub.add_parser("kwlist-new", help="Create a saved keyword list")
    kln.add_argument("name")
    kln.add_argument("--group")
    kln.add_argument("--market")
    kln.add_argument("--language")
    kln.add_argument("--note")
    kla = rsub.add_parser("kwlist-add", help="Add phrases to a keyword list (your own words or a named source)")
    kla.add_argument("list")
    kla.add_argument("phrases", nargs="+")
    kla.add_argument("--kind", default="seed",
                     choices=("seed", "related", "long_tail", "variation", "question", "problem"))
    kla.add_argument("--cluster")
    kla.add_argument("--intent", default="unknown", choices=SEARCH_INTENTS)
    kla.add_argument("--source", help="where the phrases came from")
    kll = rsub.add_parser("kwlist-label", help="Change one phrase's kind, cluster, intent or note")
    kll.add_argument("list")
    kll.add_argument("phrase")
    kll.add_argument("--kind", choices=("seed", "related", "long_tail", "variation", "question", "problem"))
    kll.add_argument("--cluster")
    kll.add_argument("--intent", choices=SEARCH_INTENTS)
    kll.add_argument("--note")
    klr = rsub.add_parser("kwlist-remove", help="Remove a phrase from a keyword list")
    klr.add_argument("list")
    klr.add_argument("phrase")
    kls = rsub.add_parser("kwlist", help="Show keyword lists, or one list by cluster")
    kls.add_argument("list", nargs="?")
    kls.add_argument("--group", default="all")
    klc = rsub.add_parser("kwlist-compare", help="Phrases in both lists and in only one (same group only)")
    klc.add_argument("a")
    klc.add_argument("b")
    ol = rsub.add_parser("opportunities", help="List opportunities")
    ol.add_argument("--group", default="all")
    ol.add_argument("--status", choices=OPPORTUNITY_STATUSES)
    os_ = rsub.add_parser("opportunity-status", help="Approve, reject or move an opportunity on")
    os_.add_argument("id", type=int)
    os_.add_argument("--status", required=True, choices=OPPORTUNITY_STATUSES)
    os_.add_argument("--note")
    sub.add_parser("providers", help="External research sources and whether you have access (calls none of them)")


def _research_cli(args, settings) -> int:
    import json as _json

    from .services import research_workflow as W
    with session_scope() as s:
        c = args.research_cmd
        if c == "problem-add":
            n = W.record_audience_problem(s, args.topic, args.text, match_words=args.words, source_url=args.source)
            print(f"Saved audience problem #{n.id} on topic {args.topic}.")
            return 0
        if c in ("problems", "phrases"):
            t = s.get(W.ResearchTopic, args.topic)
            if t is None:
                raise ValueError(f"topic {args.topic} not found")
            if c == "phrases":
                for ph in W.phrase_ideas(s, t):
                    print(f"- {ph['phrase']}  ({ph['from']}{', already saved' if ph['already_saved'] else ''})")
                print("\n".join("note: " + x for x in W.PHRASE_LIMITATIONS))
                return 0
            ids = W.topic_result_video_ids(s, t, t.group)
            probs = W.audience_problems(s, t)
            if not probs:
                print("No audience problems saved for this topic yet.")
            for n in probs:
                cov = W.problem_coverage(s, t, t.group, n, ids)
                print(f"#{n.id} {n.body}")
                print(f"   {cov['status']}")
                for v in cov["competitor_videos"]:
                    print(f"   other channel: https://www.youtube.com/watch?v={v.youtube_video_id}")
                for v in cov["your_uploads"]:
                    print(f"   your upload:   https://www.youtube.com/watch?v={v.youtube_video_id}")
            print("\n".join("note: " + x for x in W.COVERAGE_LIMITATIONS))
            return 0
        if c == "briefs":
            items = W.list_briefs(s, group=args.group, status=args.status, limit=100)
            if not items:
                print("No saved briefs.")
            for b in items:
                print(f"#{b.id}  {b.status:9} {b.topic_title}  ({b.group.slug if b.group else '-'}, {b.created_at:%Y-%m-%d})")
            return 0
        if c == "brief":
            print(_json.dumps(W.brief_dict(W.get_brief(s, args.id)), indent=2, ensure_ascii=False))
            return 0
        if c == "brief-review":
            b = W.review_brief(s, args.id, args.status, args.note)
            print(f"Brief {b.id} marked {b.status}.")
            return 0
        if c == "channel":
            print(_json.dumps(W.channel_research(s, W.owned_channel(s, args.channel)), indent=2,
                              ensure_ascii=False, default=str))
            return 0
        if c == "title-review":
            r = W.review_title(s, args.brief, args.title_index, status=args.status, feedback=args.feedback,
                               published_video_id=args.video)
            print(f"Brief {args.brief}, title {r.title_index}: {r.status}"
                  + (f", video {r.published_video_id}" if r.published_video_id else "") + ".")
            return 0
        if c in ("keyword-add", "keyword", "niche", "workflow", "competitor", "opportunity-add", "opportunities",
                 "opportunity-status", "opportunity-update", "opportunity-history", "opportunity-compare",
                 "kwlist-new", "kwlist-add", "kwlist-label", "kwlist-remove", "kwlist", "kwlist-compare"):
            return _intel_cli(s, args, _json)
    raise ValueError(f"unknown research command {args.research_cmd}")


def _cli_evidence(items) -> list[dict]:
    ev = []
    for item in items or []:
        parts = item.split(":", 2)
        if len(parts) < 2:
            raise ValueError("--evidence must be kind:ref[:url]")
        ev.append({"kind": parts[0], "ref": parts[1], "source_url": parts[2] if len(parts) > 2 else None})
    return ev


def _intel_cli(s, args, _json) -> int:
    from datetime import date as _date

    from .services import intelligence as I
    c = args.research_cmd
    if c == "keyword-add":
        r = I.record_keyword_evidence(s, args.phrase, source_type=args.source_type, observation=args.observation,
                                      group=args.group, region_code=args.market, language=args.language,
                                      source_name=args.source_name, value_text=args.value,
                                      search_intent=args.intent, source_url=args.source_url,
                                      observed_on=_date.fromisoformat(args.date) if args.date else None)
        print(f"Saved keyword evidence #{r.id} ({r.source_type}) for \"{r.phrase}\".")
        return 0
    if c == "keyword":
        out = I.keyword_research(s, args.phrase, group=args.group, region_code=args.market)
    elif c == "niche":
        out = I.niche_research(s, args.phrase, region_code=args.market, language=args.language,
                               created_within_days=args.created_within_days, subscribers_min=args.subs_min,
                               subscribers_max=args.subs_max, videos_min=args.videos_min, videos_max=args.videos_max)
    elif c == "workflow":
        out = I.research_workflow(s, args.phrase, group=args.group, region_code=args.market,
                                  language=args.language, created_within_days=args.created_within_days)
    elif c == "competitor":
        from .mcp_server import _find_channel
        out = I.competitor_research(s, _find_channel(s, args.channel))
    elif c == "opportunity-add":
        o = I.create_opportunity(s, title=args.title, group=args.group, topic_id=args.topic,
                                 problem_note_id=args.problem_note, evidence=_cli_evidence(args.evidence),
                                 competitor_coverage=args.competitor_coverage, owned_coverage=args.owned_coverage,
                                 hypothesis=args.hypothesis, recommendation=args.recommendation,
                                 target_channel=args.channel, target_audience=args.audience,
                                 search_intent=args.intent, content_gap=args.gap, content_angle=args.angle,
                                 market_relevance=args.market_relevance, evidence_limitations=args.limitations,
                                 saved_brief_id=args.brief)
        sup = I.opportunity_support(o)
        print(f"Saved opportunity #{o.id} (status proposed; {sup['label']}).")
        if sup["missing_fields"]:
            print("Still empty: " + ", ".join(sup["missing_fields"]))
        return 0
    elif c == "opportunity-update":
        fields = {k: v for k, v in (
            ("title", args.title), ("audience_problem", args.problem), ("target_audience", args.audience),
            ("competitor_coverage", args.competitor_coverage), ("owned_coverage", args.owned_coverage),
            ("content_gap", args.gap), ("content_angle", args.angle), ("market_relevance", args.market_relevance),
            ("evidence_limitations", args.limitations), ("hypothesis", args.hypothesis),
            ("recommendation", args.recommendation)) if v is not None}
        o = I.update_opportunity(s, args.id, note=args.note, search_intent=args.intent, saved_brief_id=args.brief,
                                 evidence=_cli_evidence(args.evidence) if args.evidence else None, **fields)
        print(f"Opportunity #{o.id} updated ({I.opportunity_support(o)['label']}).")
        return 0
    elif c == "opportunity-history":
        out = I.opportunity_history(s, args.id)
    elif c == "opportunity-compare":
        out = I.compare_opportunities(s, args.ids)
    elif c == "kwlist-new":
        kl = I.create_keyword_list(s, args.name, group=args.group, region_code=args.market, language=args.language,
                                   note=args.note)
        print(f"Created keyword list #{kl.id} {kl.name!r}.")
        return 0
    elif c == "kwlist-add":
        out = I.add_keywords(s, args.list, args.phrases, kind=args.kind, cluster=args.cluster,
                             search_intent=args.intent, source=args.source)
    elif c == "kwlist-label":
        i = I.label_keyword(s, args.list, args.phrase, kind=args.kind, cluster=args.cluster,
                            search_intent=args.intent, note=args.note)
        print(f"{i.phrase!r}: {i.kind}, cluster {i.cluster or '-'}, intent {i.search_intent}.")
        return 0
    elif c == "kwlist-remove":
        print("Removed." if I.remove_keyword(s, args.list, args.phrase) else "That phrase is not in the list.")
        return 0
    elif c == "kwlist":
        if args.list:
            out = I.keyword_list_dict(s, I.get_keyword_list(s, args.list))
        else:
            out = [{"id": k.id, "name": k.name, "group": k.group.slug if k.group else "global",
                    "market": k.region_code, "phrases": len(k.items)} for k in I.list_keyword_lists(s, group=args.group)]
    elif c == "kwlist-compare":
        out = I.compare_keyword_lists(s, args.a, args.b)
    elif c == "opportunities":
        out = [I.opportunity_dict(o) for o in I.list_opportunities(s, group=args.group, status=args.status)]
    else:
        o = I.set_opportunity_status(s, args.id, args.status, args.note)
        print(f"Opportunity #{o.id} is now {o.status}.")
        return 0
    print(_json.dumps(out, indent=2, ensure_ascii=False, default=str))
    return 0


def _phase_a_dispatch(args, settings, db_path) -> int:
    if args.cmd == "register-owned-channel":
        return _register_owned_channel(args, settings, db_path)
    if args.cmd == "research":
        return _research_cli(args, settings)
    if args.cmd == "providers":
        from .services.providers import providers_status
        with session_scope() as s:
            st = providers_status(settings, s)
        for p in st["items"]:
            extra = ""
            if p["key"] == "youtube_data_api":
                extra = f"\n    last successful call: {p.get('last_successful_call') or 'none on record'}"
            if p["key"] == "youtube_analytics_own":
                extra = (f"\n    flag on: {p.get('enabled')}; channels authorized and verified: "
                         f"{p.get('authorized_channels')}/{p.get('owned_channels')}")
            con = p.get("connector")
            if con:
                extra += f"\n    connector: {'can run' if con['can_run'] else 'off'} ({con['reason']})"
            rec = p.get("recorded_by_you")
            if rec:
                extra += f"\n    recorded by you: {rec['rows']} rows, latest {rec['latest_reading'] or 'none'}"
            print(f"- {p['name']}: {p['access']}{extra}\n    measures: {p['demand_type']}"
                  f"\n    kind of figure: {p['data_kind']}; configured: {p['configuration_status']}; "
                  f"authorized: {p['authorization_status']}; connection: {p['connection_status']}"
                  f"\n    last verified call: {p['last_verified_successful_call'] or 'none on record'}"
                  f"\n    limits: {' '.join(p['limitations'])}"
                  f"\n    access: {p['how_to_get_access']}")
        print("\n".join("rule: " + r for r in st["rules"]))
        return 0
    raise ValueError(f"unknown command {args.cmd}")


def _register_owned_channel(args, settings, db_path) -> int:
    from pathlib import Path

    from .services.channels import ChannelIdentityMismatch, ChannelNotFound
    from .services.owned_registration import (
        RegistrationError, apply_registration, plan_registration, verify_registration,
    )
    from .services.runtime import build_client
    cfg = Path(args.file) if args.file else None
    print(f"database: {db_path or settings.database_url}")
    try:
        client = build_client(settings)
        with session_scope() as s:
            plan = plan_registration(s, args.profile, cfg)
            s.rollback()  # the preview writes nothing
        verify_registration(client, plan)
    except (RegistrationError, ChannelIdentityMismatch, ChannelNotFound) as exc:
        print(f"Not registered, nothing written: {exc}", file=sys.stderr)
        return 2
    if not args.apply:
        print("\n".join(plan.lines(applied=False)))
        return 0
    snap = _snapshot_or_stop(settings, args.dir)
    if snap is None:
        return 2
    print(f"backup: {snap.name}")
    try:
        with session_scope() as s:
            checked = plan
            plan = plan_registration(s, args.profile, cfg)
            # same profile, same ID: add_owned_channel checks the API's answer against it again
            plan.verified, plan.resolved_title = checked.verified, checked.resolved_title
            apply_registration(s, client, plan)
    except (RegistrationError, ChannelIdentityMismatch, ChannelNotFound) as exc:
        print(f"Not registered, nothing written: {exc}", file=sys.stderr)
        return 2
    print("\n".join(plan.lines(applied=True)))
    return 0
# --- end phase A backend -----------------------------------------------------------------



def _relevance_check(settings, *, show_all: bool = False, apply: bool = False) -> int:
    """Print the evidence behind each discovered channel. Without apply the database is opened read-only."""
    import sqlite3
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session as _S
    from .services.dbinfo import database_path
    from collections import defaultdict as _dd
    from .models import ResearchGroup
    from .services.relevance import CATEGORY_NAMES, assess_channels, group_vocab_counts, label_off_topic
    path = database_path(settings.resolved_database_url())
    if path is None or not path.exists():
        print("No database file found.", file=sys.stderr)
        return 1
    if apply:
        eng = create_engine(settings.resolved_database_url())
    else:
        eng = create_engine("sqlite://", creator=lambda: sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True))
    with _S(eng) as s:
        verdicts = assess_channels(s)
        off = [v for v in verdicts if v.off_topic]
        unsure = [v for v in verdicts if v.unsure]
        nohit = [v for v in verdicts if not v.hits]
        print(f"Database: {path} ({'read-write, labels only' if apply else 'read-only'})")
        print(f"Discovered/reviewed channels checked: {len(verdicts)}; likely off topic: {len(off)}; "
              f"unsure (please review, never labelled automatically): {len(unsure)}; "
              f"no stored search hit: {len(nohit)}\n")
        names = {g.id: g.name for g in s.query(ResearchGroup)}
        for gid, cnt in sorted(group_vocab_counts(s).items()):
            print(f"Group {names.get(gid, gid)}: {len(cnt)} niche words from your own uploads; most used: "
                  f"{', '.join(w for w, _ in cnt.most_common(25)) or 'none'}")
        # A search whose words appear in none of its results is likely misspelled (YouTube corrects it).
        per_q: dict[str, list[int]] = _dd(lambda: [0, 0])
        for v in verdicts:
            for h in v.hits:
                per_q[h.query_text][0] += 1
                per_q[h.query_text][1] += bool(h.matched)
        for q, (n, m) in sorted(per_q.items()):
            if n >= 3 and m == 0:
                print(f'Note: search "{q}" brought {n} results and none contain its words. '
                      "Check its spelling; YouTube may have searched for something else.")
        print()
        for v in sorted(verdicts, key=lambda v: (not v.off_topic, not v.unsure, v.channel.title or "")):
            if not v.hits or (not v.off_topic and not v.unsure and not show_all):
                continue
            tag = "OFF TOPIC" if v.off_topic else ("UNSURE   " if v.unsure else "on topic ")
            print(f"[{tag}] {v.channel.title} ({v.channel.youtube_channel_id})")
            for h in v.hits[:3]:
                cat = CATEGORY_NAMES.get(h.category_id or "", h.category_id or "unknown")
                print(f'    search "{h.query_text}" -> "{(h.video_title or "")[:70]}" | category {cat} | '
                      f"matched {', '.join(h.matched) or 'none'}"
                      + (f" | shared {', '.join(h.shared[:6])}" if h.shared else "")
                      + (f" | {'; '.join(h.reasons)}" if h.reasons else ""))
        if apply:
            n = label_off_topic(s, verdicts)
            print(f"\nLabels changed: {n} (only 'likely_off_topic'; channels and history are kept)")
    eng.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())


