"""AI cost control for the AI Research Assistant: prices, model routing, the usage ledger, budget
reservations, the answer cache, the error breaker and a usage summary.

Everything here is local files under ai_state_dir (git-ignored), never the research database.
Nothing in this module talks to a provider; ai_assistant.py does that, through these gates.

Prices come from https://platform.claude.com/docs/en/about-claude/pricing (read 2026-12-17). Change
PRICES and PRICING_VERSION together; each ledger row keeps the version it was priced with.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import REPO_ROOT, Settings

PRICING_VERSION = "2026-12-17"


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens. cache_write is the 5-minute write; cache_read a cache hit."""
    input: float
    output: float
    cache_write: float
    cache_read: float
    long_after: int | None = None   # prompts above this many tokens use the long prices (Haiku 5.5 only)
    long_input: float = 0.0
    long_output: float = 0.0


PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(0.10, 0.50, 0.125, 0.01, long_after=100_000, long_input=0.50, long_output=2.50),
    "claude-sonnet-5-5": Price(2.0, 10.0, 2.50, 0.10),
    "claude-opus-5-5": Price(4.0, 20.0, 5.0, 0.20),
}
# Models the API can re-run on a fallback model when they decline (server-side fallback beta).
# Claude Haiku 5.5 has no server-side fallback.
SERVER_FALLBACK_MODELS = frozenset({"claude-sonnet-5-5", "claude-opus-5-5"})

TIERS = ("economy", "standard", "premium")


@dataclass(frozen=True)
class Task:
    tier: str
    label: str


# Which tier each AI task needs. Searches, lists, filters, statistics and data collection are not
# here: they never call a model (see docs/AI_COST_CONTROL.md, "Zero-AI paths").
TASKS: dict[str, Task] = {
    "brief": Task("standard", "Creator brief"),
    "brief_deep": Task("premium", "Creator brief, deeper analysis"),
    "brief_repair": Task("standard", "Fix a brief that failed a check"),
}


class BudgetError(Exception):
    """Nothing was sent: the request can't run within the limits."""


class Busy(BudgetError):
    pass


class InFlight(BudgetError):
    """The same request is already running; wait for its answer instead of paying twice."""


def est_tokens(text: str) -> int:
    """High-side estimate: 3 characters per token (the newer tokenizer gives more tokens than the old 4)."""
    return len(text) // 3 + 1


def model_for(settings: Settings, tier: str) -> str:
    return {"economy": settings.ai_model_economy, "standard": settings.ai_model_standard,
            "premium": settings.ai_model_premium}[tier]


def price_of(model: str) -> Price:
    try:
        return PRICES[model]
    except KeyError as exc:
        raise BudgetError(f"There's no price for model {model!r} in ai_finops.PRICES, so its cost can't be "
                          "capped. Nothing was sent.") from exc


def cost(model: str, input_tokens: int, output_tokens: int, cache_write: int = 0, cache_read: int = 0) -> float:
    p = price_of(model)
    prompt = input_tokens + cache_write + cache_read
    pin, pout = p.input, p.output
    cw, cr = p.cache_write, p.cache_read
    if p.long_after and prompt > p.long_after:
        k = p.long_input / p.input
        pin, pout, cw, cr = p.long_input, p.long_output, cw * k, cr * k
    return round((input_tokens * pin + output_tokens * pout + cache_write * cw + cache_read * cr) / 1e6, 6)


def worst_case(model: str, est_in: int, max_out: int) -> float:
    return cost(model, est_in, max_out)


# ---- files ---------------------------------------------------------------------------------
def state_dir(settings: Settings) -> Path:
    p = Path(settings.ai_state_dir)
    return p if p.is_absolute() else REPO_ROOT / p


def _ledger(settings: Settings) -> Path:
    return state_dir(settings) / "usage.jsonl"


def _reservations(settings: Settings) -> Path:
    return state_dir(settings) / "reservations.json"


def _cache_dir(settings: Settings) -> Path:
    return state_dir(settings) / "cache"


@contextmanager
def locked(settings: Settings, wait: float = 10.0):
    """One process at a time may read and change the ledger and reservations. A lock file left behind
    by a crash is taken over after 30 seconds."""
    d = state_dir(settings)
    d.mkdir(parents=True, exist_ok=True)
    lock = d / ".lock"
    deadline = time.monotonic() + wait
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 30:
                    lock.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() > deadline:
                raise Busy("The AI usage files are busy. Try again in a moment. Nothing was sent.")
            time.sleep(0.05)
    try:
        yield
    finally:
        os.close(fd)
        lock.unlink(missing_ok=True)


def usage_rows(settings: Settings) -> list[dict]:
    f = _ledger(settings)
    if not f.exists():
        return []
    rows = []
    for line in f.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except ValueError:
                rows.append({"at": "", "cost_usd": 0.0, "status": "unreadable line"})
    return rows


def record_usage(settings: Settings, row: dict, *, have_lock: bool = False) -> None:
    def write():
        f = _ledger(settings)
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    if have_lock:
        write()
    else:
        with locked(settings):
            write()


def spent(settings: Settings, now: datetime | None = None) -> tuple[float, float]:
    """Dollars recorded today and this calendar month (UTC)."""
    now = now or datetime.now(timezone.utc)
    day, month = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")
    d = m = 0.0
    for r in usage_rows(settings):
        at = str(r.get("at", ""))
        c = float(r.get("cost_usd") or 0.0)
        if at.startswith(month):
            m += c
            if at.startswith(day):
                d += c
    return round(d, 6), round(m, 6)


# ---- routing -------------------------------------------------------------------------------
@dataclass
class Route:
    task: str
    tier: str
    model: str
    worst_usd: float
    reason: str = ""   # set when the model differs from the task's own tier


def route(settings: Settings, task: str, est_in: int, now: datetime | None = None) -> Route:
    """The task's own tier, stepped down (never up) when premium is off or the budget can't cover it.
    Outstanding reservations count against the budget too."""
    want = TASKS[task].tier
    d, m = spent(settings, now)
    held = sum(r["cost"] for r in _load_reservations(settings, now).values())
    order = TIERS[: TIERS.index(want) + 1][::-1]
    reasons = []
    for tier in order:
        if tier == "premium" and not settings.ai_allow_premium:
            reasons.append("the premium model is off (YTI_AI_ALLOW_PREMIUM)")
            continue
        model = model_for(settings, tier)
        w = worst_case(model, est_in, settings.ai_max_output_tokens)
        if d + held + w > settings.ai_daily_limit_usd or m + held + w > settings.ai_monthly_limit_usd:
            reasons.append(f"{model} could cost up to ${w:.3f}, more than the budget left")
            continue
        return Route(task, tier, model, w, "; ".join(reasons))
    raise BudgetError(f"No model fits the budget (today ${d:.2f} of ${settings.ai_daily_limit_usd:.2f}, this "
                      f"month ${m:.2f} of ${settings.ai_monthly_limit_usd:.2f}"
                      + (f", ${held:.2f} held for running requests" if held else "") + "). Nothing was sent.")


# ---- reservations: the worst case is held before a call, released after --------------------
def _hold_seconds(settings: Settings) -> float:
    return settings.ai_timeout_seconds * (settings.ai_max_retries + 1) + 60


def _load_reservations(settings: Settings, now: datetime | None = None) -> dict:
    f = _reservations(settings)
    if not f.exists():
        return {}
    try:
        res = json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    now = now or datetime.now(timezone.utc)
    keep = {}
    for rid, r in res.items():
        try:
            age = (now - datetime.fromisoformat(r["at"])).total_seconds()
        except (KeyError, ValueError):
            continue
        if age < _hold_seconds(settings):
            keep[rid] = r
    return keep


def reserve(settings: Settings, key: str, worst: float, now: datetime | None = None) -> str:
    """Hold the worst-case cost so two requests at once can't together pass a limit."""
    now = now or datetime.now(timezone.utc)
    with locked(settings):
        res = _load_reservations(settings, now)
        if any(r["key"] == key for r in res.values()):
            raise InFlight("The same request is already being answered.")
        if len(res) >= settings.ai_max_concurrent:
            raise Busy("Another AI request is running. The rules made this brief instead; try again in a "
                       "minute for an AI one. Nothing was sent.")
        d, m = spent(settings, now)
        held = sum(r["cost"] for r in res.values())
        if d + held + worst > settings.ai_daily_limit_usd or m + held + worst > settings.ai_monthly_limit_usd:
            raise BudgetError(f"This request could cost up to ${worst:.3f}, which would pass a spending limit. "
                              "Nothing was sent.")
        rid = uuid.uuid4().hex
        res[rid] = {"key": key, "cost": worst, "at": now.isoformat()}
        _reservations(settings).write_text(json.dumps(res), encoding="utf-8")
        return rid


def release(settings: Settings, rid: str, row: dict | None = None) -> None:
    """Drop the hold and, in the same lock, write the real cost to the ledger."""
    with locked(settings):
        res = _load_reservations(settings)
        res.pop(rid, None)
        _reservations(settings).write_text(json.dumps(res), encoding="utf-8")
        if row is not None:
            record_usage(settings, row, have_lock=True)


def in_flight(settings: Settings, key: str) -> bool:
    return any(r["key"] == key for r in _load_reservations(settings).values())


# ---- answer cache --------------------------------------------------------------------------
def cache_key(**parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
                          .encode("utf-8")).hexdigest()


def cache_get(settings: Settings, key: str, now: datetime | None = None) -> dict | None:
    if settings.ai_cache_hours <= 0:
        return None
    f = _cache_dir(settings) / f"{key}.json"
    if not f.exists():
        return None
    try:
        item = json.loads(f.read_text(encoding="utf-8"))
        at = datetime.fromisoformat(item["at"])
    except (ValueError, KeyError):
        f.unlink(missing_ok=True)
        return None
    now = now or datetime.now(timezone.utc)
    if now - at > timedelta(hours=settings.ai_cache_hours):
        f.unlink(missing_ok=True)
        return None
    return item


def cache_put(settings: Settings, key: str, item: dict, now: datetime | None = None) -> None:
    if settings.ai_cache_hours <= 0:
        return
    now = now or datetime.now(timezone.utc)
    d = _cache_dir(settings)
    d.mkdir(parents=True, exist_ok=True)
    for old in d.glob("*.json"):  # expired answers are deleted, not kept
        try:
            at = datetime.fromisoformat(json.loads(old.read_text(encoding="utf-8"))["at"])
            if now - at > timedelta(hours=settings.ai_cache_hours):
                old.unlink(missing_ok=True)
        except (ValueError, KeyError, OSError):
            old.unlink(missing_ok=True)
    tmp = d / f"{key}.tmp"
    tmp.write_text(json.dumps({**item, "at": now.isoformat()}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, d / f"{key}.json")


def cache_clear(settings: Settings) -> int:
    d = _cache_dir(settings)
    n = 0
    if d.exists():
        for f in d.glob("*.json"):
            f.unlink(missing_ok=True)
            n += 1
    return n


# ---- breaker -------------------------------------------------------------------------------
def breaker_until(settings: Settings, now: datetime | None = None) -> datetime | None:
    """After N provider errors in a row, AI stays off until the last error is ai_breaker_minutes old."""
    now = now or datetime.now(timezone.utc)
    calls = [r for r in usage_rows(settings) if r.get("provider") == "anthropic" and r.get("status") != "cache hit"]
    last = calls[-settings.ai_breaker_errors:]
    if len(last) < settings.ai_breaker_errors or not all(str(r.get("status", "")).startswith("error") for r in last):
        return None
    try:
        until = datetime.fromisoformat(last[-1]["at"]) + timedelta(minutes=settings.ai_breaker_minutes)
    except (KeyError, ValueError):
        return None
    return until if until > now else None


# ---- summary -------------------------------------------------------------------------------
def usage_summary(settings: Settings, now: datetime | None = None) -> dict:
    """This month's AI use, from the ledger (measured from what the API reported)."""
    now = now or datetime.now(timezone.utc)
    month = now.strftime("%Y-%m")
    rows = [r for r in usage_rows(settings) if str(r.get("at", "")).startswith(month)]
    hits = [r for r in rows if r.get("status") == "cache hit"]
    calls = [r for r in rows if r.get("status") != "cache hit"]
    ok = [r for r in calls if r.get("status") == "ok"]
    secs = sorted(float(r["seconds"]) for r in calls if r.get("seconds") is not None)
    total = round(sum(float(r.get("cost_usd") or 0) for r in rows), 6)
    by_model: dict[str, int] = {}
    for r in calls:
        by_model[r.get("model", "?")] = by_model.get(r.get("model", "?"), 0) + 1

    def tok(k):
        return sum(int(r.get(k) or 0) for r in calls)
    return {
        "requests": len(rows), "api_calls": len(calls), "ok": len(ok), "cache_hits": len(hits),
        "cache_hit_rate": round(len(hits) / len(rows), 3) if rows else None,
        "errors": sum(1 for r in calls if str(r.get("status", "")).startswith("error")),
        "refused": sum(1 for r in calls if r.get("status") == "refused"),
        "structured_ok_rate": round(len(ok) / len(calls), 3) if calls else None,
        "cost_usd": total, "cost_per_success_usd": round(total / len(ok), 6) if ok else None,
        "avg_seconds": round(sum(secs) / len(secs), 1) if secs else None,
        "p95_seconds": secs[min(len(secs) - 1, int(0.95 * len(secs)))] if secs else None,
        "input_tokens": tok("input_tokens"), "output_tokens": tok("output_tokens"),
        "cache_read_tokens": tok("cache_read_tokens"), "cache_write_tokens": tok("cache_write_tokens"),
        "calls_by_model": by_model, "pricing_version": PRICING_VERSION,
    }
