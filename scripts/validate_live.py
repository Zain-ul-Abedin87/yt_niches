"""Live validation of Phase 1 against the real YouTube Data API.

Run from the repo root, on a machine that has your API key in an env var:

    python scripts/validate_live.py --key-env YTI_YOUTUBE_API_KEY --out day1.json @channelOne @channelTwo

On PowerShell, quote handles ('@name'): an unquoted leading @ is splatting.

Run it once on day 1, then again 20+ hours later with the same --db to test
snapshots and velocity. It prints a JSON report. The API key is never printed;
the report ends with a scan proving the key is absent from logs, DB and HTML.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    try:
        return _main()
    except Exception as exc:
        import traceback
        report = {"fatal_error": repr(exc), "traceback": traceback.format_exc()}
        key = os.environ.get(_KEY_ENV[0], "") if _KEY_ENV else ""
        out = json.dumps(report, indent=2)
        if key:
            out = out.replace(key, "<redacted>")
        Path(_OUT[0] or "validation_error.json").write_text(out, encoding="utf-8")
        print(f"Fatal error; details written to {Path(_OUT[0] or 'validation_error.json').resolve()}", file=sys.stderr)
        return 3


_KEY_ENV: list[str] = []
_OUT: list[str | None] = [None]


def _main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("channels", nargs=2, help="two channel URLs or @handles")
    ap.add_argument("--key-env", default="YTI_YOUTUBE_API_KEY", help="name of env var holding the key")
    ap.add_argument("--db", default="data/validation.db")
    ap.add_argument("--out", help="write the JSON report to this file (UTF-8)")
    ap.add_argument("--uploads", type=int, default=60, help=">50 forces playlist pagination")
    args = ap.parse_args()

    _KEY_ENV.append(args.key_env)
    _OUT[0] = args.out
    key = os.environ.get(args.key_env, "")
    if not key:
        print(f"Env var {args.key_env} is empty or missing.", file=sys.stderr)
        return 1
    db_path = (ROOT / args.db).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    os.environ["YTI_YOUTUBE_API_KEY"] = key
    os.environ["YTI_DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"

    from fastapi.testclient import TestClient
    from sqlalchemy import func, select

    from backend.app.analyzers.performance import (DERIVED_FIELDS, channel_video_performance,
                                                   derived_approved, public_dict)
    from backend.app.collectors.quota import QuotaTracker
    from backend.app.collectors.youtube_client import YouTubeApiError, YouTubeClient
    from backend.app.config import get_settings
    from backend.app.db import session_scope
    from backend.app.logging_setup import configure_logging
    from backend.app.main import create_app
    from backend.app.migrate import upgrade_to_head
    from backend.app.models import Channel, ChannelSnapshot, QuotaUsage, Video, VideoSnapshot
    from backend.app.services.channels import ChannelNotFound, add_owned_channel
    from backend.app.services.collection import collect_tracked_channels

    configure_logging("DEBUG")  # most verbose: worst case for key leakage
    upgrade_to_head()
    report: dict = {"run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "tests": []}

    def record(name, passed, **detail):
        report["tests"].append({"test": name, "result": "PASS" if passed else "FAIL", **detail})

    quota = QuotaTracker(daily_budget=get_settings().daily_quota_budget)
    client = YouTubeClient(key, quota)

    def units():
        with session_scope() as s:
            return {r.endpoint: {"calls": r.calls, "units": r.units} for r in s.scalars(select(QuotaUsage))}

    units_before = quota.used_today()

    # 1-3: resolution + metadata
    ids = []
    for raw in args.channels:
        try:
            with session_scope() as s:
                ch, created = add_owned_channel(s, client, raw)
                snap = ch.snapshots[-1]
                ids.append(ch.id)
                record(f"resolve {raw}", True, channel_id=ch.youtube_channel_id, title=ch.title,
                       handle=ch.handle, created_at=str(ch.channel_created_at), country=ch.country,
                       uploads_playlist=ch.uploads_playlist_id, subscribers=snap.subscriber_count,
                       subscribers_hidden=snap.subscriber_count_hidden, views=snap.view_count,
                       video_count=snap.video_count, newly_added=created)
                ok = bool(ch.youtube_channel_id.startswith("UC") and ch.uploads_playlist_id and ch.channel_created_at)
                record(f"metadata complete {raw}", ok)
        except Exception as exc:
            record(f"resolve {raw}", False, error=repr(exc))

    if not ids:
        record("abort: no channel resolved; later tests skipped", False)
        report["summary"] = {"passed": 0, "failed": len(report["tests"])}
        out = json.dumps(report, indent=2, default=str)
        if args.out:
            Path(args.out).write_text(out, encoding="utf-8")
            print(f"Report written to {Path(args.out).resolve()} (all failed: no channel resolved)")
        else:
            print(out)
        return 2

    # alternate URL forms resolve to the same channel (uses first channel)
    with session_scope() as s:
        first = s.get(Channel, ids[0]) if ids else None
        if first:
            for form in (f"https://www.youtube.com/channel/{first.youtube_channel_id}",):
                try:
                    ch2, created2 = add_owned_channel(s, client, form)
                    record(f"same channel via {form}", ch2.id == first.id and not created2)
                except Exception as exc:
                    record(f"same channel via {form}", False, error=repr(exc))

    # collection: 50+ videos, pagination, stats
    before = quota.used_today()
    with session_scope() as s:
        r = collect_tracked_channels(s, client, recent_uploads=args.uploads, retention_days=30)
    report["collection"] = {k: v for k, v in r.__dict__.items()}
    record("collection status", r.status == "succeeded", status=r.status, errors=r.errors)
    with session_scope() as s:
        for cid in ids:
            ch = s.get(Channel, cid)
            n = s.scalar(select(func.count()).select_from(Video).where(Video.channel_id == cid))
            expected = min(args.uploads, ch.snapshots[-1].video_count or 0)
            record(f"videos stored {ch.title}", n >= min(expected, args.uploads) * 0.95,
                   stored=n, public_video_count=ch.snapshots[-1].video_count, requested=args.uploads,
                   note="public videoCount can exceed playlist items (e.g. members-only/premieres); small gaps are explained, not failures")
            vs = s.scalars(select(Video).where(Video.channel_id == cid).limit(3)).all()
            record(f"sample stats {ch.title}", all(v.snapshots and v.snapshots[-1].view_count is not None for v in vs),
                   sample=[{"id": v.youtube_video_id, "title": v.title[:60], "published": str(v.published_at),
                            "duration_s": v.duration_seconds, "views": v.snapshots[-1].view_count if v.snapshots else None,
                            "likes": v.snapshots[-1].like_count if v.snapshots else None} for v in vs])

    # quota: predicted vs recorded
    n_ch = len(ids)
    pages = -(-args.uploads // 50)
    predicted = (-(-n_ch // 50)) + n_ch * pages + (-(-(n_ch * args.uploads) // 50))
    spent = quota.used_today() - before
    record("collection quota matches formula", spent <= predicted + n_ch, predicted_max=predicted, recorded=spent,
           note="recorded can be lower if a channel has fewer uploads than requested")

    # error handling against the real API
    try:
        with session_scope() as s:
            add_owned_channel(s, client, "@zz9-no-such-handle-q7")
        record("unknown handle -> ChannelNotFound", False)
    except ChannelNotFound:
        record("unknown handle -> ChannelNotFound", True)
    except Exception as exc:
        record("unknown handle -> ChannelNotFound", False, error=repr(exc))
    try:
        vids = client.videos_by_ids(["AAAAAAAAAAA"])
        record("nonexistent video id -> empty result", vids == [])
    except Exception as exc:
        record("nonexistent video id -> empty result", False, error=repr(exc))
    class _Isolated(QuotaTracker):
        """Invalid keys aren't charged to your project, so neither check nor record."""
        def ensure_available(self, endpoint):
            return None
        def record(self, endpoint):
            return 0
    bad = YouTubeClient("invalid-key-for-test", _Isolated(0), max_retries=0)
    try:
        bad.channel_by_handle("@YouTube")
        record("invalid key -> YouTubeApiError", False)
    except YouTubeApiError as exc:
        record("invalid key -> YouTubeApiError", True, status=exc.status, reason=exc.reason)
    except Exception as exc:
        record("invalid key -> YouTubeApiError", False, error=repr(exc))

    # snapshots + velocity (meaningful on the second day)
    with session_scope() as s:
        for cid in ids:
            ch = s.get(Channel, cid)
            nsnap = len(ch.snapshots)
            # velocity depends on video snapshots, so judge day 1 vs day 2 by those
            vsnap_max = max((len(v.snapshots) for v in s.scalars(select(Video).where(Video.channel_id == cid))), default=0)
            approved = derived_approved()
            perf = channel_video_performance(s, cid, include_derived=approved)
            top = [public_dict(p, approved) for p in perf[:5]]
            if approved:
                with_vel = [p for p in perf if p.daily_view_velocity is not None]
                ok = True if vsnap_max < 2 else len(with_vel) > 0
                extra = {"videos_with_velocity": len(with_vel),
                         "note": "day 1: velocity is expected to be empty" if vsnap_max < 2 else "day 2+"}
            else:
                # Derived figures are off (decision 2026-12-14): day 2 proves two raw snapshots per video
                # exist, and that no derived figure leaks into the output.
                leaked = [k for row in top for k in DERIVED_FIELDS if k in row]
                ok = (vsnap_max >= 2 or nsnap < 2) and not leaked
                extra = {"derived_fields_leaked": leaked,
                         "note": "derived off: day 1 needs 1 snapshot, day 2+ needs 2 per video"}
            record(f"snapshots {ch.title}", ok, channel_snapshots=nsnap, max_snapshots_per_video=vsnap_max,
                   derived_metrics_approved=approved, top5=top, **extra)
        report["db_totals"] = {
            "channel_snapshots": s.scalar(select(func.count()).select_from(ChannelSnapshot)),
            "video_snapshots": s.scalar(select(func.count()).select_from(VideoSnapshot)),
        }

    # API + dashboard responses
    app = create_app(run_migrations=False)
    tc = TestClient(app)
    bodies = [tc.get(p).text for p in ("/", "/api/channels", "/api/jobs", "/api/quota",
                                       *[f"/channels/{i}" for i in ids], *[f"/api/channels/{i}/performance" for i in ids])]

    # key-leak scan
    places = {"http responses": "\n".join(bodies),
              "logs/yti-*.log": "".join(f.read_text(encoding="utf-8", errors="ignore") for f in (ROOT / "logs").glob("yti*.log")),
              "sqlite db": db_path.read_bytes().decode("latin-1"),
              "templates": "".join(p.read_text(encoding="utf-8") for p in (ROOT / "backend/app/templates").glob("*.html"))}
    for place, text in places.items():
        record(f"key absent from {place}", key not in text and "key=" not in text.replace("api-key", ""))

    report["quota"] = {"units_this_run": quota.used_today() - units_before, "used_today_pt": quota.used_today(),
                       "by_endpoint_today": units()}
    report["summary"] = {"passed": sum(t["result"] == "PASS" for t in report["tests"]),
                         "failed": sum(t["result"] == "FAIL" for t in report["tests"])}
    out = json.dumps(report, indent=2, default=str)
    assert key not in out
    if args.out:
        Path(args.out).write_text(out, encoding="utf-8")
        print(f"Report written to {Path(args.out).resolve()}  "
              f"(passed {report['summary']['passed']}, failed {report['summary']['failed']})")
    else:
        print(out)
    return 0 if report["summary"]["failed"] == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
