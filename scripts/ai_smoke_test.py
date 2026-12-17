"""First live check of the Claude API set-up. Two steps; the second costs money and needs your yes.

Step 1 (free, no tokens): asks Anthropic's Models API whether each model this app may use exists for your key,
and prints the price list the app charges against.
    .venv\\Scripts\\python scripts\\ai_smoke_test.py

Step 2 (PAID, at most YTI's cap of $0.25): one creator brief through the app's own path (Sonnet 5.5, the
same checks, budget hold and usage file as the dashboard), on a made-up topic with only your words in it.
No YouTube data is sent. It refuses to start if the largest possible cost is over --max-usd.
    .venv\\Scripts\\python scripts\\ai_smoke_test.py --paid --max-usd 0.25

The key is read from .env (YTI_ANTHROPIC_API_KEY) and never printed.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

HARD_CAP_USD = 0.25   # owner's limit for the first live test (17 Dec); --max-usd can only go lower


def check_models(settings, client) -> list[dict]:
    from backend.app.services import ai_finops as F
    out = []
    for tier in F.TIERS:
        m = getattr(settings, f"ai_model_{tier}")
        row = {"tier": tier, "model": m, "price_per_mtok": vars(F.PRICES[m]) if m in F.PRICES else None,
               "pricing_version": F.PRICING_VERSION}
        try:
            info = client.models.retrieve(m)
            row["available"] = True
            row["display_name"] = getattr(info, "display_name", None)
        except Exception as exc:  # noqa: BLE001 - shown, not hidden
            row["available"] = False
            row["error"] = type(exc).__name__ + (f" (HTTP {exc.status_code})" if hasattr(exc, "status_code") else "")
        out.append(row)
    return out


def paid_brief(settings, client, max_usd: float) -> dict:
    from backend.app.services import ai_assistant as AI
    from backend.app.services import ai_finops as F
    ctx = {"research_group": {"name": "smoke test", "description": "A test group, not real research."},
           "topic": {"title": "Packing a 72-hour emergency kit", "description": ""},
           "youtube_data_shared": False, "owner_preferences": "", "stored_videos": [], "markets": []}
    worst = F.worst_case(F.model_for(settings, F.task_tier(settings, "brief")), AI.est_input_tokens(ctx),
                         F.max_output(settings, "brief"))
    if worst > max_usd:
        return {"sent": False, "reason": f"largest possible cost ${worst:.4f} is over --max-usd ${max_usd:.2f}"}
    r = AI.claude_brief(settings, ctx, client=client, check=lambda b: AI.check_brief(b, []))
    return {"sent": True, "model": r.model, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
            "cost_usd": r.cost_usd, "worst_case_usd": round(worst, 4), "cached": r.cached,
            "titles": len(r.brief.get("titles") or [])}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paid", action="store_true", help="also make one paid brief (needs your approval)")
    ap.add_argument("--max-usd", type=float, default=HARD_CAP_USD)
    a = ap.parse_args(argv)
    from backend.app.config import get_settings
    from backend.app.services import ai_assistant as AI
    from backend.app.services import ai_finops as F
    settings = F.effective(get_settings())
    if not settings.anthropic_api_key.strip():
        print("No YTI_ANTHROPIC_API_KEY in .env. Nothing was sent.")
        return 2
    if not AI.sdk_installed():
        print("The anthropic package isn't installed: .venv\\Scripts\\python -m pip install -r requirements-ai.txt")
        return 2
    client = AI.make_client(settings)
    print("Step 1, free: models this app may use")
    rows = check_models(settings, client)
    for r in rows:
        print(f"  {r['tier']:9} {r['model']:20} {'available' if r['available'] else 'NOT available: ' + r['error']}"
              + (f"  ${r['price_per_mtok']['input']}/${r['price_per_mtok']['output']} per million tokens"
                 if r["price_per_mtok"] else ""))
    if not a.paid:
        print("Stopped before any paid call (add --paid --max-usd 0.25 after the owner approves).")
        return 0 if all(r["available"] for r in rows if r["tier"] != "premium") else 1
    cap = min(a.max_usd, HARD_CAP_USD)
    if not (settings.ai_assistant_enabled and settings.ai_provider == "anthropic"):
        print("YTI_AI_ASSISTANT_ENABLED=true and YTI_AI_PROVIDER=anthropic are needed for the paid step.")
        return 2
    print(f"Step 2, PAID (cap ${cap:.2f}): one brief")
    try:
        res = paid_brief(settings, client, cap)
    except AI.AssistantError as exc:
        print(f"  Not made: {exc}")
        return 1
    print("  " + ", ".join(f"{k}={v}" for k, v in res.items()))
    print("  Written to data/ai/usage.jsonl. Compare it with the Anthropic Console usage page.")
    return 0 if res.get("sent") else 1


if __name__ == "__main__":
    raise SystemExit(main())
