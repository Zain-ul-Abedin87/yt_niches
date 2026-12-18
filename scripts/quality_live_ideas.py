"""Quality pass live check: the improved evidence packs, with real Claude Sonnet calls, on the ISOLATED copy
data/phase2_live.db. Same budget, reservation, cache and ledger as the app (counts toward the owner's limits).
A hard cap for this run is passed with --max-usd. --rules-only makes no paid call.

    YTI_DATABASE_URL=sqlite:///data/phase2_live.db python scripts/quality_live_ideas.py --max-usd 0.60

Writes docs/audit/2026-12-19-quality/after/<scenario>.json, plus _run_summary.json and before_after.md, which
compares each scenario with its Phase 2 output (docs/audit/2026-12-19-phase2/claude_outputs). Profiles are
SYNTHETIC test personas, saved only for the run and rolled back.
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
from scripts.phase2_live_ideas import SCENARIOS as PHASE2  # noqa: E402

OUT = ROOT / "docs" / "audit" / "2026-12-19-quality" / "after"
BEFORE = ROOT / "docs" / "audit" / "2026-12-19-phase2" / "claude_outputs"
SCENARIOS = list(PHASE2) + [
    ("fitness_unrelated", "beginner home workout", None,
     {"niche": "home fitness for beginners", "format": "faceless", "audience": "adults restarting exercise at home",
      "style": "follow-along routines with on-screen timers", "objectives": "safe, simple routines"}),
    ("gardening_unrelated", "vegetable gardening for beginners", None,
     {"niche": "vegetable gardening", "sub_niches": "small space gardening, raised beds", "format": "faceless",
      "audience": "first-time gardeners with a small yard", "objectives": "first season success"}),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-usd", type=float, default=0.0)
    ap.add_argument("--rules-only", action="store_true")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    if "phase2_live.db" not in get_settings().database_url:
        print("Refusing: point YTI_DATABASE_URL at the isolated copy data/phase2_live.db.")
        return 2
    if not a.rules_only and a.max_usd <= 0:
        print("Give --max-usd for a paid run, or --rules-only.")
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    s = F.effective(get_settings())
    spent, rows = 0.0, []
    for name, q, grp, prof in SCENARIOS:
        if a.only and name not in a.only.split(","):
            continue
        with session_scope() as session:
            scope = G.resolve_scope(session, grp) if grp else None
            slug = scope.slug if scope else f"live-{name}"
            CP.save(session, slug, prof)
            profile = CP.get(session, slug)
            ctx = build_context(session, q, scope=scope)
            rejected = []
            bps = build_ideas(session, ctx, pref=prof.get("format"), profile=profile, rejected=rejected)
            rec = {"scenario": name, "input": q, "group": grp or "(all research)", "profile_synthetic": prof,
                   "packs_kept": [b.topic for b in bps],
                   "packs_left_out": [{"phrase": r.phrase, "reason": r.reason} for r in rejected],
                   "facts_from_app": [{"topic": b.topic, "sub_niche": b.subniche, "evidence": b.evidence,
                                       "references": [r.title for r in b.references]} for b in bps[:NI.MAX_IDEAS]]}
            row = {"scenario": name, "input": q, "kept": len(bps), "left_out": len(rejected), "cost_usd": 0.0}
            if bps and not a.rules_only:
                nctx = NI.build_context(s, bps, profile, prof.get("format", "faceless"))
                worst = AI.max_cost_estimate(s, nctx, task=NI.TASK)
                if spent + worst > a.max_usd:
                    row["status"] = f"skipped: worst case ${worst:.3f} would cross the run cap"
                else:
                    t0 = time.monotonic()
                    res = NI.generate(session, s, bps, group_slug=slug, profile=profile)
                    secs = round(time.monotonic() - t0, 1)
                    spent += res.cost_usd
                    rec.update({"model": res.model, "cached": res.cached, "input_tokens": res.input_tokens,
                                "output_tokens": res.output_tokens, "cost_usd": res.cost_usd, "seconds": secs,
                                "worst_case_usd": round(worst, 4), "note": res.note, "claude_ideas": res.ideas,
                                "sent_to_claude": nctx})
                    row.update({"status": "ok" if res.ideas else f"no AI ideas: {res.note}", "model": res.model,
                                "in": res.input_tokens, "out": res.output_tokens, "cost_usd": res.cost_usd,
                                "seconds": secs, "ai_ideas": len(res.ideas)})
            elif not bps:
                row["status"] = "no ideas: every pack was left out (reasons saved); Claude was not called"
            else:
                row["status"] = "rules only"
            (OUT / f"{name}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
            rows.append(row)
            session.rollback()
        print(json.dumps(row, ensure_ascii=False))
    (OUT / "_run_summary.json").write_text(json.dumps({"spent_usd": round(spent, 6), "rows": rows}, indent=1),
                                           encoding="utf-8")
    _before_after()
    print(f"run spend ${spent:.4f}")
    return 0


def _titles(ideas) -> list[str]:
    vals = ideas.values() if isinstance(ideas, dict) else ideas
    return [f"{i.get('idea_id')}: {(i.get('titles') or [''])[0]}" for i in vals]


def _before_after() -> None:
    lines = ["# Before and after: evidence packs and Claude ideas", "",
             "Before = Phase 2 run (18 Dec 2026). After = quality pass (gate on vague, off-topic, thin and "
             "overlapping packs). Profiles are synthetic test personas. Only the first title of each AI idea is "
             "listed here; the full answers are in the JSON files.", ""]
    for name, q, _g, _p in SCENARIOS:
        a = OUT / f"{name}.json"
        if not a.exists():
            continue
        after = json.loads(a.read_text(encoding="utf-8"))
        b = BEFORE / f"{name}.json"
        before = json.loads(b.read_text(encoding="utf-8")) if b.exists() else None
        lines += [f"## {name} (\"{q}\")", ""]
        if before:
            lines += ["**Before, packs:** " + ", ".join(f["topic"] for f in before.get("facts_from_app", [])),
                      "**Before, Claude:** " + "; ".join(_titles(before.get("claude_ideas", {}))) or "none", ""]
        else:
            lines += ["**Before:** not run in Phase 2 (new unrelated niche).", ""]
        lines += ["**After, packs kept:** " + (", ".join(after["packs_kept"]) or "none"),
                  "**After, left out:** " + ("; ".join(f"{r['phrase']} ({r['reason']})"
                                                       for r in after["packs_left_out"]) or "nothing"),
                  "**After, Claude:** " + ("; ".join(_titles(after.get("claude_ideas", {}))) or
                                           "not called (no pack passed)" if not after["packs_kept"] else
                                           "; ".join(_titles(after.get("claude_ideas", {})))), ""]
    (OUT.parent / "before_after.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
