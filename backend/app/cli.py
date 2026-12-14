"""Command line entry points. Run from the repo root:

    python -m backend.app.cli add-channel https://www.youtube.com/@handle --niche "space"
    python -m backend.app.cli collect
    python -m backend.app.cli quota
    python -m backend.app.cli serve
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from .config import get_settings
from .db import session_scope
from .migrate import upgrade_to_head
from .logging_setup import configure_logging


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="yti")
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add-channel", help="Add a channel you own by URL")
    a.add_argument("url")
    a.add_argument("--niche")
    a.add_argument("--category")
    a.add_argument("--markets", help="comma list, e.g. US,UK")
    sub.add_parser("collect", help="Refresh tracked channels and their recent uploads")
    sub.add_parser("quota", help="Show today's quota usage")
    sub.add_parser("init-db", help="Apply database migrations (alembic upgrade head)")
    srv = sub.add_parser("serve", help="Run the dashboard")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.log_level)

    if args.cmd == "serve":
        import uvicorn
        uvicorn.run("backend.app.main:create_app", factory=True, host=args.host, port=args.port)
        return 0

    upgrade_to_head()
    if args.cmd == "init-db":
        print("Database is at the latest migration.")
        return 0

    from .services.runtime import build_client, build_quota

    if args.cmd == "quota":
        q = build_quota(settings)
        for b in q.budgets:
            print(f"{b}: {q.used_today(b)}/{q.budgets[b]} units used today (Pacific day)")
        return 0

    client = build_client(settings)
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


if __name__ == "__main__":
    sys.exit(main())
