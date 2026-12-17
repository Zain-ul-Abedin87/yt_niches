"""Free AI cost and speed benchmark. It makes NO Anthropic call and NO YouTube call, and never writes to
your database: it copies the database to a temporary folder first (SQLite's own backup, read-only on the
original) and works on the copy.

Three kinds of numbers, always labelled:
- MEASURED: timings of the app's own pages on the copy of your data, and your real AI usage file
  (data/ai/usage.jsonl) if it exists. Only what actually ran.
- ESTIMATE: input tokens of an AI brief, counted from the real context the app would send (characters / 3,
  which overcounts on purpose). Output tokens are a range: the size of the rules brief (low) up to
  YTI_AI_MAX_OUTPUT_TOKENS (high). A real call's output is not known until one is made.
- PROJECTION: monthly cost for 10 / 100 / 500 / 1000 daily users from the estimate and the assumptions you
  pass (briefs per user per day, share of reused briefs). Not a measurement.

Usage (from the repo folder):
    .venv\\Scripts\\python scripts\\ai_benchmark.py
    .venv\\Scripts\\python scripts\\ai_benchmark.py --repeats 10 --briefs-per-user 2 --cache-hit-rate 0.3
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Deterministic tasks and the page that does each. None of them may call an AI provider.
TASKS = (
    ("Channel search (stored data)", "GET", "/search?q={word}"),
    ("Competitor list", "GET", "/competitors"),
    ("Emerging channel discovery (stored results)", "GET", "/emerging"),
    ("Topic research list", "GET", "/topics"),
    ("Audience research", "GET", "/audience"),
    ("Opportunities / strategy", "GET", "/opportunities"),
    ("Keyword evidence", "GET", "/keyword-evidence"),
    ("Creator brief with 7 titles, rules (no AI)", "POST", "/ui/assistant/brief"),
)
DAU = (10, 100, 500, 1000)
# MCP read tools that take no required argument: each is called once on the copy and its answer measured.
MCP_TOOLS = ("list_research_groups", "list_tracked_channels", "list_owned_channels", "get_saved_research_topics",
             "list_discovery_queries", "list_emerging_channels", "get_quota_status", "list_research_providers",
             "list_opportunities", "list_keyword_lists", "list_keyword_evidence", "list_saved_research_briefs")


def measure_mcp() -> list[dict]:
    try:
        import asyncio

        from mcp import Client

        import backend.app.mcp_server as M
    except ImportError:
        return []

    async def go():
        out = []
        async with Client(M.server) as c:
            for name in MCP_TOOLS:
                t0 = time.perf_counter()
                try:
                    res = await c.call_tool(name, {})
                except Exception as exc:  # noqa: BLE001 - reported, not hidden
                    out.append({"tool": name, "error": type(exc).__name__})
                    continue
                ms = round((time.perf_counter() - t0) * 1000, 1)
                text = "".join(getattr(x, "text", "") for x in res.content)
                out.append({"tool": name, "ok": not res.is_error, "bytes": len(text.encode("utf-8")),
                            "tokens_estimate": len(text) // 3 + 1, "ms": ms,
                            "over_limit": res.is_error and "byte limit" in text})
        return out
    return asyncio.run(go())


def pct(values: list[float], p: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(round(p * (len(s) - 1))))]


def time_tasks(tc, group: str, topic: str, word: str, repeats: int) -> list[dict]:
    out = []
    for label, method, path in TASKS:
        times, codes = [], set()
        for _ in range(repeats):
            t0 = time.perf_counter()
            if method == "GET":
                r = tc.get(path.format(word=word))
            else:
                r = tc.post(path, data={"group": group, "topic": topic})
            times.append((time.perf_counter() - t0) * 1000)
            codes.add(r.status_code)
        out.append({"task": label, "path": path.split("?")[0], "status": sorted(codes),
                    "p50_ms": round(statistics.median(times), 1), "p95_ms": round(pct(times, 0.95), 1),
                    "ai_calls": 0})
    return out


def estimate_brief(session, settings, group: str, topic: str) -> dict:
    from backend.app.services import ai_assistant as AI
    from backend.app.services import ai_finops as F
    ctx, local = AI.build_context(session, settings, group, topic)
    trimmed = AI.fit_context(settings, ctx)
    est_in = AI.est_input_tokens(ctx)
    rules = AI.rules_brief(ctx, local)
    out_low = F.est_tokens(json.dumps(rules, ensure_ascii=False))
    out_high = F.max_output(settings, "brief")
    per_model = {}
    for tier in F.TIERS:
        m = F.model_for(settings, tier)
        per_model[m] = {"tier": tier, "low_usd": F.cost(m, est_in, out_low), "high_usd": F.cost(m, est_in, out_high)}
    return {"group": group, "topic": topic, "input_tokens_estimate": est_in, "output_tokens_low": out_low,
            "output_tokens_high": out_high, "context_trimmed": trimmed, "cost_per_brief": per_model,
            "prompt_cache_note": ("The fixed part of the prompt (instructions + output schema) is at most about "
                                  f"{F.est_tokens(AI.SYSTEM_PROMPT + json.dumps(AI.BRIEF_SCHEMA))} tokens, below "
                                  "the 512-token minimum the provider caches, so provider prompt caching would "
                                  "not apply. The app's own saved-brief reuse is used instead.")}


def project(est: dict, briefs_per_user: float, hit_rate: float, days: int = 30) -> list[dict]:
    rows = []
    for users in DAU:
        calls = users * briefs_per_user * days * (1 - hit_rate)
        row = {"daily_users": users, "briefs_per_month": int(users * briefs_per_user * days),
               "api_calls_per_month": int(calls)}
        for m, c in est["cost_per_brief"].items():
            row[m] = {"low_usd": round(calls * c["low_usd"], 2), "high_usd": round(calls * c["high_usd"], 2)}
        rows.append(row)
    return rows


def copy_db(src: Path, dst: Path) -> None:
    """SQLite online backup: reads the original (no write, no lock held after), writes only the copy."""
    s = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True)
    d = sqlite3.connect(dst)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def _first_group_topic(session) -> tuple[str, str, str]:
    from sqlalchemy import select

    from backend.app.models import ResearchGroup, ResearchTopic
    for g in session.scalars(select(ResearchGroup).order_by(ResearchGroup.id)):
        t = session.scalar(select(ResearchTopic).where(ResearchTopic.group_id == g.id).order_by(ResearchTopic.id))
        if t is not None:
            return g.slug, t.title, (t.title.split() or ["survival"])[0]
    return "", "", "survival"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", help="database file to copy (default: the app's configured database)")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--briefs-per-user", type=float, default=2.0, help="AI briefs per user per day (assumption)")
    ap.add_argument("--cache-hit-rate", type=float, default=0.0, help="share of briefs reused (assumption, 0-1)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    a = ap.parse_args(argv)

    from backend.app.config import Settings
    from backend.app.services import ai_finops as F
    real = Settings()
    measured_usage = F.usage_summary(real) if F.usage_rows(real) else None
    src = Path(a.db) if a.db else Path(real.resolved_database_url().replace("sqlite:///", "", 1))
    if not src.exists():
        print(f"No database at {src}.", file=sys.stderr)
        return 2

    tmp = Path(tempfile.mkdtemp(prefix="yti-bench-"))
    copy = tmp / "bench.db"
    copy_db(src, copy)
    os.environ.update(YTI_DATABASE_URL=f"sqlite:///{copy.as_posix()}", YTI_AI_STATE_DIR=str(tmp / "ai"),
                      YTI_AI_ASSISTANT_ENABLED="false", YTI_AI_PROVIDER="rules", YTI_ANTHROPIC_API_KEY="",
                      YTI_YOUTUBE_API_KEY="", YTI_TESTER_PASSWORD="")
    from fastapi.testclient import TestClient

    import backend.app.main as main_mod
    import backend.app.ui as ui
    from backend.app.config import get_settings
    from backend.app.db import session_scope
    from backend.app.services import ai_assistant as AI
    from backend.app.db import make_engine, set_engine
    get_settings.cache_clear()
    set_engine(make_engine(f"sqlite:///{copy.as_posix()}"))
    assert Path(get_settings().resolved_database_url().replace("sqlite:///", "", 1)).resolve() == copy.resolve()

    def no_network(*_a, **_k):
        raise RuntimeError("The benchmark makes no YouTube or Anthropic call.")
    ui.build_client = main_mod.build_client = no_network
    AI.make_client = no_network
    tc = TestClient(main_mod.create_app(run_migrations=False))
    tc.post("/ui/privacy/accept")  # on the copy only

    with session_scope() as s:
        group, topic, word = _first_group_topic(s)
        est = estimate_brief(s, get_settings(), group, topic) if group else None
    timings = time_tasks(tc, group, topic, word, a.repeats)
    mcp_sizes = measure_mcp()
    ai_rows = F.usage_rows(get_settings())
    report = {
        "measured": {"source_db": str(src), "copy_used": True, "repeats": a.repeats, "tasks": timings,
                     "ai_calls_during_benchmark": len(ai_rows),
                     "mcp_answers": mcp_sizes, "your_ai_usage_this_month": measured_usage},
        "estimate": est,
        "projection": {"assumptions": {"briefs_per_user_per_day": a.briefs_per_user,
                                       "cache_hit_rate": a.cache_hit_rate, "days": 30,
                                       "prices": F.PRICING_VERSION},
                       "rows": project(est, a.briefs_per_user, a.cache_hit_rate) if est else []},
    }
    if a.json:
        print(json.dumps(report, indent=2))
        return 0
    print("MEASURED on a copy of your database (no AI, no YouTube call):")
    for t in timings:
        print(f"  {t['task']:<48} p50 {t['p50_ms']:>7} ms   p95 {t['p95_ms']:>7} ms   HTTP {t['status']}   AI calls 0")
    print(f"  AI calls made during the benchmark: {len(ai_rows)}")
    if mcp_sizes:
        print("  MCP answer sizes (limit per answer: 120,000 bytes):")
        for t in mcp_sizes:
            if "error" in t:
                print(f"    {t['tool']:<36} error {t['error']}")
            else:
                print(f"    {t['tool']:<36} {t['bytes']:>8} bytes (~{t['tokens_estimate']} tokens)  {t['ms']} ms"
                      + ("  OVER LIMIT, refused" if t["over_limit"] else ""))
    if measured_usage:
        u = measured_usage
        print(f"  Your real AI use this month: {u['api_calls']} calls, {u['cache_hits']} reused, ${u['cost_usd']:.4f}")
    else:
        print("  Your real AI use: none recorded (no data/ai/usage.jsonl).")
    if est:
        print(f"\nESTIMATE for one AI brief ({est['group']} / {est['topic']}):")
        print(f"  input ~{est['input_tokens_estimate']} tokens; output {est['output_tokens_low']} to "
              f"{est['output_tokens_high']} tokens (low = the brief's text alone; the model's thinking is billed "
              "as output too and is only inside the high figure, the output cap)")
        for m, c in est["cost_per_brief"].items():
            print(f"  {m:<20} ({c['tier']}): ${c['low_usd']:.4f} to ${c['high_usd']:.4f} per brief")
        print("  " + est["prompt_cache_note"])
        print(f"\nPROJECTION per month ({a.briefs_per_user} briefs per user per day, {a.cache_hit_rate:.0%} reused, "
              "30 days). Not a measurement:")
        for r in report["projection"]["rows"]:
            parts = ", ".join(f"{m.split('-')[1]} ${v['low_usd']}-${v['high_usd']}" for m, v in r.items()
                              if isinstance(v, dict))
            print(f"  {r['daily_users']:>5} users: {r['api_calls_per_month']} calls; {parts}")
    else:
        print("\nNo research group with a topic yet, so no brief estimate.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
