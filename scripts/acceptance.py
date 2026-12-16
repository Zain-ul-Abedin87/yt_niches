"""End-to-end acceptance check on YOUR REAL STORED DATA, read from a temporary copy.

    .venv\\Scripts\\python scripts\\acceptance.py              (uses data\\yti.db)
    .venv\\Scripts\\python scripts\\acceptance.py --db path\\to\\copy.db

What it does:
- Copies the database with SQLite's backup API into a temp folder (the live file is opened read-only).
- Brings the COPY to the latest migration (your real database is never migrated or written).
- Walks the research pipeline for each research group, separately:
  niche → channel discovery → competitors → audience problems → content opportunities → evidence brief →
  7 titles with hooks and angles → saved research.
- Prints PASS / NOT YET / FAIL per stage, then deletes the copy.

It makes no YouTube API call and spends no quota. It checks that the workflow has real evidence to work
with; it does NOT judge research quality. Quality is judged by you reading a saved brief.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PASS, NOT_YET, FAIL = "PASS", "NOT YET", "FAIL"


def copy_db(src: Path, dst: Path) -> None:
    con = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True)
    out = sqlite3.connect(dst)
    try:
        con.backup(out)
    finally:
        out.close()
        con.close()


def check_group(s, grp) -> list[tuple[str, str, str]]:
    from sqlalchemy import select

    from backend.app.models import (
        AudienceQuestion, DiscoveryEvent, DiscoveryQuery, ResearchTopic, SavedBrief,
    )
    from backend.app.services import groups as G
    from backend.app.services import research_workflow as W
    from backend.app.services.research_brief import build_research_brief
    from backend.app.services.topics import topic_coverage
    rows = []
    owned = G.owned_channels(s, grp)
    rows.append(("0. Your channels in this group", PASS if owned else NOT_YET,
                 ", ".join(c.title for c in owned) or "No owned channel linked to this group (Research groups page)."))
    queries = list(s.scalars(select(DiscoveryQuery).where(DiscoveryQuery.group_id == grp.id)))
    rows.append(("1. Niche discovery (saved searches)", PASS if queries else NOT_YET,
                 "Saved searches exist in this group." if queries else "No saved search in this group yet."))
    found = s.scalar(select(DiscoveryEvent.id).where(DiscoveryEvent.group_id == grp.id).limit(1))
    rows.append(("2. Channel discovery", PASS if found else NOT_YET,
                 "Discovery has found channels from this group's searches." if found
                 else "No discovery run has stored results for this group."))
    comps = G.competitor_channels(s, grp)
    bad = [c for c in comps if G.is_owners_channel(c)]
    if bad:
        rows.append(("3. Competitor research", FAIL, "Your own channel is listed as a competitor: "
                     + ", ".join(c.title for c in bad)))
    else:
        rows.append(("3. Competitor research", PASS if comps else NOT_YET,
                     "Competitors are linked; none of them is your channel." if comps
                     else "No competitor linked to this group."))
    topics = list(s.scalars(select(ResearchTopic).where(ResearchTopic.group_id == grp.id)))
    problems = [n for t in topics for n in W.audience_problems(s, t)]
    has_q = s.scalar(select(AudienceQuestion.id).limit(1)) is not None
    rows.append(("4. Audience problems", PASS if problems else NOT_YET,
                 "You have recorded audience problems on this group's topics." if problems else
                 "No audience problem recorded yet (topic page > Audience problems)."
                 + (" Stored comment questions exist that you can read for ideas." if has_q else "")))
    gap_ok = False
    for t in topics:
        if any(c.checked and c.results is not None for c in topic_coverage(s, t)):
            gap_ok = True
            break
    rows.append(("5. Content opportunities (gap check)", PASS if gap_ok else NOT_YET,
                 "At least one topic has stored search results to compare with your uploads." if gap_ok
                 else "No topic in this group has stored search results yet (run a topic search)."))
    brief_ok, detail = False, "No topic in this group yet."
    for t in topics:
        try:
            b = build_research_brief(s, grp.slug, str(t.id))
        except Exception as exc:  # report, never crash
            rows.append(("6. Evidence brief", FAIL, f"Topic '{t.title}': {exc}"))
            brief_ok = None
            break
        if b["videos"]:
            brief_ok, detail = True, f"Topic '{t.title}' has a brief with stored evidence."
            break
        detail = f"Briefs build, but no topic has stored videos yet (e.g. '{t.title}')."
    if brief_ok is not None:
        rows.append(("6. Evidence brief", PASS if brief_ok else NOT_YET, detail))
    briefs = list(s.scalars(select(SavedBrief).where(SavedBrief.group_id == grp.id)))
    seven = [b for b in briefs if len(W.brief_dict(b)["titles"]) == W.TITLES_REQUIRED and W.brief_dict(b)["complete"]]
    rows.append(("7. Seven titles with hooks and angles", PASS if seven else NOT_YET,
                 "A saved brief holds 7 titles, each with hook, angle and evidence IDs." if seven
                 else "No saved brief yet: ask Claude for a brief on a topic and to save it."))
    reviewed = [b for b in briefs if b.status in ("reviewed", "used")]
    rows.append(("8. Saved research reviewed by you", PASS if reviewed else NOT_YET,
                 "You have reviewed at least one saved brief." if reviewed
                 else "No saved brief marked reviewed or used yet (Saved Briefs page)."))
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", help="database file (default: data/yti.db)")
    args = ap.parse_args()
    src = Path(args.db) if args.db else ROOT / "data" / "yti.db"
    if not src.exists():
        print(f"Database not found: {src}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="yti-accept-", ignore_cleanup_errors=True) as tmp:
        copy = Path(tmp) / "copy.db"
        copy_db(src, copy)
        url = f"sqlite:///{copy.as_posix()}"
        os.environ["YTI_DATABASE_URL"] = url
        from backend.app.config import get_settings
        get_settings.cache_clear()
        from backend.app.db import make_engine, session_scope, set_engine
        from backend.app.migrate import upgrade_to_head
        upgrade_to_head(url)
        engine = make_engine(url)
        set_engine(engine)
        failed = False
        try:
            from backend.app.services import groups as G
            print("Acceptance check on REAL STORED DATA (a temporary copy; your database was only read).")
            print("No YouTube API call was made. This checks the workflow has evidence, not research quality.\n")
            with session_scope() as s:
                for grp in G.list_groups(s):
                    print(f"== {grp.name} ({grp.slug}) ==")
                    for stage, status, why in check_group(s, grp):
                        failed |= status == FAIL
                        print(f"  [{status:7}] {stage}: {why}")
                    print()
                s.rollback()
        finally:
            engine.dispose()
    print("Groups are checked one at a time; nothing is compared across groups.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
