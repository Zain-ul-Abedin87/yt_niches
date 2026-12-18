"""Phase 2 live test: real Claude Sonnet calls for AI Next-Level Ideas, on an ISOLATED copy of the database.

Spends real money (Anthropic). Every call goes through the app's own budget, reservation, cache and ledger
(data/ai/usage.jsonl), so it counts toward the owner's daily and monthly limits. A hard cap for this run is
passed with --max-usd; the script stops before a call whose worst case would cross it.

    YTI_DATABASE_URL=sqlite:///data/phase2_live.db python scripts/phase2_live_ideas.py --max-usd 1.00

Writes docs/audit/2026-12-19-phase2/claude_outputs/<scenario>.json and claude_live_results.md.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.config import get_settings  # noqa: E402
from backend.app.db import session_scope  # noqa: E402
from backend.app.services import ai_assistant as AI  # noqa: E402
from backend.app.services import ai_finops as F  # noqa: E402
from backend.app.services import creator_profile as CP  # noqa: E402
from backend.app.services import groups as G  # noqa: E402
from backend.app.services import next_ideas as NI  # noqa: E402
from backend.app.services.idea_blueprint import build_ideas  # noqa: E402
from backend.app.services.research_context import build_context  # noqa: E402

OUT = ROOT / "docs" / "audit" / "2026-12-19-phase2" / "claude_outputs"

# name, research input, group, profile (typed as a creator would; profiles here are SYNTHETIC test personas)
SCENARIOS = [
    ("tech", "budget phone", "technology",
     {"niche": "budget phones", "format": "faceless", "audience": "students and parents buying a first phone",
      "language": "English", "objectives": "explain value for money without reviews of every spec"}),
    ("survival", "survival knife", "firearms-survival",
     {"niche": "survival gear", "format": "faceless", "audience": "beginner campers and preppers",
      "style": "calm, practical, 10-12 minute videos", "objectives": "trustworthy buying advice"}),
    ("history_faceless", "history documentary", None,
     {"niche": "history documentaries", "sub_niches": "ancient history, forgotten events", "format": "faceless",
      "style": "narrated documentary, archive images and maps, 15-20 minutes",
      "objectives": "grow a faceless documentary channel"}),
    ("travel", "budget travel europe", None,
     {"niche": "budget travel", "format": "mixed", "audience": "students travelling Europe by train",
      "country": "United Kingdom", "objectives": "practical trip planning"}),
    ("business_education", "personal finance for beginners", None,
     {"niche": "personal finance education", "format": "faceless", "audience": "people in their first job",
      "objectives": "clear explanations, no investment advice"}),
    ("new_channel", "start a youtube channel", None,
     {"channel": "(not created yet)", "niche": "helping new creators", "format": "faceless",
      "objectives": "first 10 videos for a channel with no uploads"}),
    ("spanish_profile", "history documentary", None,
     {"niche": "documentales de historia", "format": "faceless", "language": "Spanish",
      "country": "Mexico, Spain", "audience": "hispanohablantes interesados en historia antigua"}),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-usd", type=float, required=True)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    if "phase2_live.db" not in get_settings().database_url:
        print("Refusing: point YTI_DATABASE_URL at the isolated copy data/phase2_live.db.")
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    s = F.effective(get_settings())
    spent_run = 0.0
    rows = []
    for name, q, grp, prof in SCENARIOS:
        if a.only and name not in a.only.split(","):
            continue
        with session_scope() as session:
            scope = G.resolve_scope(session, grp) if grp else None
            slug = scope.slug if scope else f"live-{name}"
            CP.save(session, slug, prof)
            ctx = build_context(session, q, scope=scope)
            bps = build_ideas(session, ctx, pref=prof.get("format"))
            if not bps:
                rows.append({"scenario": name, "input": q, "status": "no ideas: insufficient stored evidence",
                             "cost_usd": 0.0})
                continue
            nctx = NI.build_context(s, bps, CP.get(session, slug), prof.get("format", "faceless"))
            worst = AI.max_cost_estimate(s, nctx, task=NI.TASK)
            if spent_run + worst > a.max_usd:
                rows.append({"scenario": name, "input": q, "status": f"skipped: worst case ${worst:.3f} would cross "
                             f"the run cap", "cost_usd": 0.0})
                continue
            t0 = time.monotonic()
            res = NI.generate(session, s, bps, group_slug=slug)
            secs = round(time.monotonic() - t0, 1)
            spent_run += res.cost_usd
            rules = [{"topic": b.topic, "title_ideas": b.title_ideas, "hook": b.hook, "thumbnail": b.thumbnail,
                      "production": b.production, "structure": b.structure} for b in bps[:NI.MAX_IDEAS]]
            facts = [{"topic": b.topic, "niche": b.niche, "sub_niche": b.subniche, "fit": b.fit,
                      "evidence": b.evidence, "references": [r.title for r in b.references],
                      "overlap": b.overlap} for b in bps[:NI.MAX_IDEAS]]
            rec = {"scenario": name, "input": q, "group": grp or "(all research)", "profile_synthetic": prof,
                   "model": res.model, "cached": res.cached, "input_tokens": res.input_tokens,
                   "output_tokens": res.output_tokens, "cost_usd": res.cost_usd, "seconds": secs,
                   "worst_case_usd": round(worst, 4), "note": res.note, "trimmed": res.trimmed,
                   "facts_from_app": facts, "rules_suggestions": rules, "claude_ideas": res.ideas,
                   "sent_to_claude": nctx}
            (OUT / f"{name}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
            rows.append({"scenario": name, "input": q, "status": "ok" if res.ideas else f"no AI ideas: {res.note}",
                         "model": res.model, "in": res.input_tokens, "out": res.output_tokens,
                         "cost_usd": res.cost_usd, "seconds": secs, "ideas": len(res.ideas),
                         "worst_case_usd": round(worst, 4)})
            session.rollback()  # the profiles were only for this run
        print(json.dumps(rows[-1], ensure_ascii=False))
    (OUT / "_run_summary.json").write_text(json.dumps({"spent_usd": round(spent_run, 6), "rows": rows}, indent=1),
                                           encoding="utf-8")
    print(f"run spend ${spent_run:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
