"""Release: add the quality-pass sample Claude ideas to ONE tester copy as saved, read-only examples.

Uses only docs/audit/2026-12-19-quality/after/*.json (answers already paid for; no API call). Each sample is labelled
as an AI example for a synthetic test profile. Refuses to run on the owner's database.

    YTI_DATABASE_URL=sqlite:///data/testers/tester1.db python scripts/release_seed_samples.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from backend.app.config import get_settings  # noqa: E402
from backend.app.db import session_scope  # noqa: E402
from backend.app.models import Opportunity, ResearchGroup  # noqa: E402
from backend.app.services import tester_access as TA  # noqa: E402

AFTER = ROOT / "docs" / "audit" / "2026-12-19-quality" / "after"
GROUP = {"survival": "firearms-survival"}          # the other samples are niches the copy has no group for
PREFIX = "Sample AI idea: "


def main() -> int:
    s = get_settings()
    if TA.personal_database(s) or "/testers/" not in s.database_url.replace("\\", "/"):
        print("Refusing: point YTI_DATABASE_URL at a tester copy in data/testers/.")
        return 2
    now = datetime.now(timezone.utc)
    added = 0
    with session_scope() as session:
        if session.scalar(select(Opportunity.id).where(Opportunity.title.like(PREFIX + "%"))):
            print("Samples already present; nothing added.")
            return 0
        groups = {g.slug: g.id for g in session.scalars(select(ResearchGroup))}
        for f in sorted(AFTER.glob("*.json")):
            if f.name.startswith("_"):
                continue
            d = json.loads(f.read_text(encoding="utf-8"))
            facts = {f"I{i + 1}": x for i, x in enumerate(d.get("facts_from_app", []))}
            for iid, a in (d.get("claude_ideas") or {}).items():
                fact = facts.get(iid, {})
                rec = {
                    "version": 1, "topic": fact.get("topic", ""), "niche": "", "sub_niche": fact.get("sub_niche", ""),
                    "angle_rules": "", "titles": a.get("titles", []), "hook": a.get("hook", ""),
                    "thumbnail_concept": a.get("thumbnail_concept", ""), "structure": a.get("structure", []),
                    "production": a.get("production", []), "viewer": a.get("viewer", ""),
                    "why_it_could_work": a.get("why_it_could_work", ""),
                    "difference_from_references": a.get("difference_from_references", ""),
                    "keyword_suggestions": a.get("phrases_to_test", []), "evidence": fact.get("evidence", []),
                    "evidence_ids_cited": a.get("evidence_ids", []), "reference_video_ids": [],
                    "limitations": (a.get("limitations") or []) + [
                        "Example made for a synthetic test profile, not for you. It shows what a saved Claude idea "
                        "contains; your own copy can't call Claude."],
                    "next_action": a.get("next_action", ""),
                    "provenance": {"source": "AI suggestion (Claude), checked by the app before it was shown",
                                   "provider": "anthropic", "model": d.get("model", ""), "prompt_version": "ideas-v1",
                                   "generated_at": "2026-12-18T18:37:00+00:00", "saved_at": now.isoformat(),
                                   "research_input": d.get("input", ""),
                                   "research_group": GROUP.get(d["scenario"], "sample (no group in this copy)"),
                                   "profile_scope": "synthetic test", "format": (d.get("profile_synthetic") or {}).get("format", "")},
                }
                o = Opportunity(
                    title=(PREFIX + (fact.get("topic") or a.get("titles", ["idea"])[0]) + f" ({d['input']})")[:256],
                    group_id=groups.get(GROUP.get(d["scenario"], "")),
                    evidence_json=json.dumps([{"kind": "keyword", "ref": fact.get("sub_niche") or d["input"],
                                               "source_url": None, "date": None}]),
                    hypothesis=a.get("why_it_could_work"), recommendation=a.get("next_action"),
                    status="proposed", created_by="claude")
                o.creative_json = json.dumps(rec, ensure_ascii=False)
                session.add(o)
                added += 1
        session.commit()
    print(f"Added {added} sample AI ideas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
