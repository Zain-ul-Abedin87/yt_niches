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
# No automatic model fallback (owner's 17 Dec directive: "expensive automatic model fallbacks prohibited").
# The API's server-side refusal fallback would re-run a declined Sonnet or Opus request on Claude Opus 5 or
# Opus 4.8 ($5 / $25), so it is not requested. A declined or failed request falls back to the rules (free).
# FALLBACK_CEILING is kept only to price a response whose served model has no price here (it should never
# happen; if it does, the cost is written down at the dearest documented price, never at a cheaper one).
FALLBACK_CEILING = Price(5.0, 25.0, 6.25, 0.50)
FALLBACK_PRICES: dict[str, Price] = {
    "claude-opus-5": Price(5.0, 25.0, 6.25, 0.50),
    "claude-opus-4-8": Price(5.0, 25.0, 6.25, 0.50),
    "claude-sonnet-5": Price(2.0, 10.0, 2.50, 0.20),
}

TIERS = ("economy", "standard", "premium")
# The only models each tier may use (owner's approved list). Opus is premium-only and premium is off unless
# ai_allow_premium is true, so Opus can never be reached by a setting typo or an automatic step.
TIER_MODELS: dict[str, tuple[str, ...]] = {
    "economy": ("claude-haiku-5-5", "claude-sonnet-5-5"),
    "standard": ("claude-sonnet-5-5", "claude-haiku-5-5"),
    "premium": ("claude-opus-5-5",),
}
EFFORTS = ("low", "medium", "high")   # xhigh and max are left out on purpose: cost
SIZES = ("simple", "standard", "advanced")
SIZE_LABELS = {"simple": "Simple (titles, classification, short summaries)",
               "standard": "Standard (recommendations, audience grouping)",
               "advanced": "Advanced research (briefs, next-level ideas)"}


@dataclass(frozen=True)
class Task:
    tier: str
    label: str
    size: str               # simple | standard | advanced: picks the input and output token limits
    step_down: bool = False  # may a cheaper model take over when the budget is short?
    min_output: int = 0      # a floor under the size's output limit, still capped by ai_max_output_tokens


# Deterministic routing: each AI task has a fixed tier and size, set here. No model call picks the model.
# Searches, lists, filters, statistics, competitor discovery, pagination, collection and reports are not
# here: they never call a model (docs/AI_COST_CONTROL.md, "Zero-AI paths").
# The economy tier (Claude Haiku 5.5) is the default for any task not listed. Today the only AI feature is
# the creator brief, which the owner listed as Sonnet work (detailed research brief with titles, hooks and
# thumbnail concepts). It never steps down to Haiku when the budget is short: that would lower the quality
# of next-level ideas to save money, so the rules make the brief instead (free) and the page says why.
TASKS: dict[str, Task] = {
    "brief": Task("standard", "Creator brief (research brief, titles, hooks, thumbnails)", "advanced"),
    "brief_repair": Task("standard", "Fix a brief that failed a check", "standard"),
    # Sonnet, never stepped down to Haiku: next-level ideas are creator intelligence the owner wants at full
    # quality (services/next_ideas.py). Only the creative layer is AI; the facts come from stored research.
    # Three ideas of 13 parts each plus adaptive thinking need about 3,000 tokens: at the shared 2,500 limit two
    # of seven live Phase 2 calls were cut off (and billed). The floor keeps that from happening.
    "ideas": Task("standard", "Next-level video ideas (titles, hooks, structure, production)", "advanced",
                  min_output=4500),
    "brief_deep": Task("premium", "Creator brief, deeper analysis (Opus, needs your approval)", "advanced"),
}
DEFAULT_TASK = Task("economy", "Other AI task", "simple", step_down=False)


def task_def(task: str) -> Task:
    return TASKS.get(task, DEFAULT_TASK)


def task_tier(settings: Settings, task: str) -> str:
    """The task's tier, or the owner's override from YTI_AI_TASK_TIERS (only known tiers are taken)."""
    over = (settings.ai_task_tiers or {}).get(task)
    return over if over in TIERS else task_def(task).tier


def task_enabled(settings: Settings, task: str) -> bool:
    return task not in set(_admin(settings).get("disabled_tasks") or [])


def input_limit(settings: Settings, task: str) -> int:
    size = task_def(task).size
    return min(int(getattr(settings, f"ai_{size}_input_tokens")), settings.ai_max_input_tokens)


def max_output(settings: Settings, task: str) -> int:
    """Output tokens one call may use, thinking included (Anthropic bills thinking as output)."""
    t = task_def(task)
    return min(max(int(getattr(settings, f"ai_{t.size}_output_tokens")), t.min_output),
               settings.ai_max_output_tokens)


def effort_for(settings: Settings, tier: str) -> str:
    e = getattr(settings, f"ai_effort_{tier}", "medium")
    return e if e in EFFORTS else "medium"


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
    m = {"economy": settings.ai_model_economy, "standard": settings.ai_model_standard,
         "premium": settings.ai_model_premium}[tier]
    if m not in TIER_MODELS[tier]:
        raise BudgetError(f"{m!r} isn't an approved model for the {tier} tier "
                          f"({', '.join(TIER_MODELS[tier])}). Nothing was sent.")
    return m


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


def _cost_at(p: Price, input_tokens: int, output_tokens: int, cache_write: int = 0, cache_read: int = 0) -> float:
    return round((input_tokens * p.input + output_tokens * p.output + cache_write * p.cache_write
                  + cache_read * p.cache_read) / 1e6, 6)


def worst_case(model: str, est_in: int, max_out: int) -> float:
    """Most one call can cost: the input plus every output token the limit allows (thinking included).
    No server-side fallback is requested, so there is no second attempt to add."""
    return round(cost(model, est_in, max_out), 6)


def _get(obj, name):
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def usage_cost(usage, requested: str, served: str | None = None) -> tuple[float, str]:
    """Dollars for a response's usage and how they were priced. With fallbacks, usage.iterations lists every
    attempt and the top-level usage only the last, so the attempts are added up. An attempt or served model
    with no price in PRICES is costed at FALLBACK_CEILING, never at the cheaper requested model."""
    def n(o, attr):
        return int(_get(o, attr) or 0)

    def one(o, model):
        args = (n(o, "input_tokens"), n(o, "output_tokens"), n(o, "cache_creation_input_tokens"),
                n(o, "cache_read_input_tokens"))
        if model in PRICES:
            return cost(model, *args), "price list"
        if model in FALLBACK_PRICES:
            return _cost_at(FALLBACK_PRICES[model], *args), "price list"
        return _cost_at(FALLBACK_CEILING, *args), "fallback ceiling"
    its = list(_get(usage, "iterations") or []) if usage is not None else []
    if its:
        total, basis = 0.0, "price list"
        for it in its:
            m = _get(it, "model") or (requested if _get(it, "type") != "fallback_message" else None)
            c, b = one(it, m)
            total += c
            if b != "price list":
                basis = b
        return round(total, 6), basis + " (all attempts)"
    if usage is None:
        return 0.0, "no usage reported"
    return one(usage, served or requested)


# Errors where Anthropic turned the request down before running it: nothing was billed.
NOT_BILLED_STATUS = frozenset({400, 401, 403, 404, 413, 422, 429, 529})
RETRY_STATUS = frozenset({429, 529})   # rate limited or overloaded: safe to try again, nothing was billed


def error_kind(exc: Exception) -> str:
    """'retry' (refused before it ran, try again), 'rejected' (refused before it ran, don't retry) or
    'ambiguous' (a timeout, a dropped connection or a server error: the request may have run and been billed)."""
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        if status in RETRY_STATUS:
            return "retry"
        if status in NOT_BILLED_STATUS:
            return "rejected"
    return "ambiguous"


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
        except (FileExistsError, PermissionError):
            # Windows raises PermissionError (Errno 13) instead of FileExistsError while another thread is
            # creating or deleting the same lock file, so both mean "someone else holds it, wait".
            try:
                if time.time() - lock.stat().st_mtime > 30:
                    lock.unlink(missing_ok=True)
                    continue
            except (FileNotFoundError, PermissionError):
                pass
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


@dataclass
class BudgetAlert:
    period: str      # day | month
    level: str       # warn | stop
    spent: float
    limit: float
    text: str


def budget_alerts(settings: Settings, now: datetime | None = None) -> list[BudgetAlert]:
    """Warnings for the AI pages: spend at or past ai_budget_alert_percent of a limit ("warn"), or at the
    limit ("stop", requests are refused). Reads the usage ledger only; sends nothing anywhere."""
    d, m = spent(settings, now)
    pct = settings.ai_budget_alert_percent / 100.0
    out = []
    for period, used, limit, name in (("day", d, settings.ai_daily_limit_usd, "today's"),
                                      ("month", m, settings.ai_monthly_limit_usd, "this month's")):
        if limit <= 0:
            out.append(BudgetAlert(period, "stop", used, limit, f"The {'daily' if period == 'day' else 'monthly'} AI limit is $0, "
                                   "so no paid request can be sent."))
        elif used >= limit:
            out.append(BudgetAlert(period, "stop", used, limit, f"${used:.2f} spent, {name} limit of ${limit:.2f} "
                                   "is used up. Paid requests are refused until it resets."))
        elif used >= limit * pct:
            out.append(BudgetAlert(period, "warn", used, limit, f"${used:.2f} of {name} ${limit:.2f} limit spent "
                                   f"({used / limit:.0%}). Requests stop at the limit."))
    return out


# ---- routing -------------------------------------------------------------------------------
@dataclass
class Route:
    task: str
    tier: str
    model: str
    worst_usd: float
    reason: str = ""   # set when the model differs from the task's own tier


def _order(settings: Settings, task: str) -> list[str]:
    """Tiers to try, the task's own first. Never up; down only for tasks marked step_down; premium only when
    the owner has switched it on."""
    want = task_tier(settings, task)
    tiers = TIERS[: TIERS.index(want) + 1][::-1] if task_def(task).step_down else [want]
    return list(tiers)


def route(settings: Settings, task: str, est_in: int, now: datetime | None = None) -> Route:
    """Deterministic: the task's own tier, checked against the budget (outstanding reservations included).
    A task marked step_down may move to a cheaper tier; none ever moves up. No model call picks the model."""
    if not task_enabled(settings, task):
        raise BudgetError(f"AI for \"{task_def(task).label}\" is switched off on the AI settings page. "
                          "Nothing was sent.")
    d, m = spent(settings, now)
    held = sum(r["cost"] for r in _load_reservations(settings, now).values())
    reasons = []
    for tier in _order(settings, task):
        if tier == "premium" and not settings.ai_allow_premium:
            reasons.append("the premium model (Opus) is off (only YTI_AI_ALLOW_PREMIUM=true in .env turns it on)")
            continue
        model = model_for(settings, tier)
        w = worst_case(model, est_in, max_output(settings, task))
        if d + held + w > settings.ai_daily_limit_usd or m + held + w > settings.ai_monthly_limit_usd:
            reasons.append(f"{model} could cost up to ${w:.3f}, more than the budget left")
            continue
        return Route(task, tier, model, w, "; ".join(reasons))
    raise BudgetError("No approved model fits (" + "; ".join(reasons) + f"). Today ${d:.2f} of "
                      f"${settings.ai_daily_limit_usd:.2f}, this month ${m:.2f} of ${settings.ai_monthly_limit_usd:.2f}"
                      + (f", ${held:.2f} held for running requests" if held else "") + ". Nothing was sent.")


def candidates(settings: Settings, task: str) -> list[tuple[str, str]]:
    """(tier, model) the task may use, its own tier first; premium only when allowed."""
    out = []
    for tier in _order(settings, task):
        if tier == "premium" and not settings.ai_allow_premium:
            continue
        try:
            out.append((tier, model_for(settings, tier)))
        except BudgetError:
            continue
    return out


# ---- AI settings page (owner's overrides, data/ai/admin.json) -------------------------------
# What the page may change, and within what. Budgets can only be lowered below the .env values (or restored to
# them): no page, button or code path raises a spending limit. Opus needs the typed approval on the page.
ADMIN_INT_FIELDS = tuple(f"ai_{size}_{kind}_tokens" for size in SIZES for kind in ("input", "output"))


def _admin_file(settings: Settings) -> Path:
    return state_dir(settings) / "admin.json"


def _admin(settings: Settings) -> dict:
    f = _admin_file(settings)
    if not f.exists():
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def admin_values(settings: Settings) -> dict:
    return _admin(settings)


def effective(settings: Settings) -> Settings:
    """The .env settings with the AI settings page's choices applied. Every value is checked again here, so a
    hand-edited admin.json can't pick an unapproved model, raise a budget or pass a token ceiling."""
    a = _admin(settings)
    if not a:
        return settings
    up: dict = {}
    for tier in TIERS:
        m = a.get(f"model_{tier}")
        if m in TIER_MODELS[tier]:
            up[f"ai_model_{tier}"] = m
        e = a.get(f"effort_{tier}")
        if e in EFFORTS:
            up[f"ai_effort_{tier}"] = e
    for name in ADMIN_INT_FIELDS:
        v = a.get(name)
        if isinstance(v, int) and v >= 100:
            kind = "input" if "_input_" in name else "output"
            ceiling = settings.ai_max_input_tokens if kind == "input" else settings.ai_max_output_tokens
            up[name] = min(v, ceiling)
    for k in ("daily", "monthly"):
        v = a.get(f"{k}_limit_usd")
        if isinstance(v, (int, float)) and v >= 0:
            up[f"ai_{k}_limit_usd"] = min(float(v), getattr(settings, f"ai_{k}_limit_usd"))
    # Opus is a ceiling set in .env (YTI_AI_ALLOW_PREMIUM, false by default), like the budgets: the page can
    # switch it off but never on (audit F3, owner rule "Keep Claude Opus disabled").
    if a.get("allow_premium") is False:
        up["ai_allow_premium"] = False
    return settings.model_copy(update=up) if up else settings


def save_admin(settings: Settings, form: dict, now: datetime | None = None) -> list[str]:
    """Check and store the page's form. Returns problems; nothing is stored when there is one.
    `settings` must be the .env settings (get_settings()), not effective(): the ceilings come from .env."""
    now = now or datetime.now(timezone.utc)
    problems: list[str] = []
    out: dict = {}
    for tier in TIERS:
        m = (form.get(f"model_{tier}") or "").strip()
        if m:
            if m not in TIER_MODELS[tier]:
                problems.append(f"{m} isn't an approved {tier} model")
            else:
                out[f"model_{tier}"] = m
        e = (form.get(f"effort_{tier}") or "").strip()
        if e:
            if e not in EFFORTS:
                problems.append(f"effort {e!r} isn't one of {', '.join(EFFORTS)}")
            else:
                out[f"effort_{tier}"] = e
    for name in ADMIN_INT_FIELDS:
        raw = str(form.get(name) or "").strip()
        if not raw:
            continue
        try:
            v = int(raw)
        except ValueError:
            problems.append(f"{name}: {raw!r} isn't a whole number")
            continue
        kind = "input" if "_input_" in name else "output"
        ceiling = settings.ai_max_input_tokens if kind == "input" else settings.ai_max_output_tokens
        if not 100 <= v <= ceiling:
            problems.append(f"{name}: {v} must be between 100 and {ceiling} (YTI_AI_MAX_{kind.upper()}_TOKENS)")
        else:
            out[name] = v
    for k in ("daily", "monthly"):
        raw = str(form.get(f"{k}_limit_usd") or "").strip()
        if not raw:
            continue
        try:
            v = round(float(raw), 2)
        except ValueError:
            problems.append(f"{k} budget: {raw!r} isn't a number")
            continue
        cap = getattr(settings, f"ai_{k}_limit_usd")
        if not 0 <= v <= cap:
            problems.append(f"{k} budget ${v:.2f} must be between $0 and ${cap:.2f}. The page can't raise it above "
                            f"YTI_AI_{k.upper()}_LIMIT_USD in .env")
        else:
            out[f"{k}_limit_usd"] = v
    out["disabled_tasks"] = sorted(t for t in TASKS if form.get(f"task_{t}") != "on")
    prev = _admin(settings)
    if form.get("allow_premium") == "on":
        if not settings.ai_allow_premium:
            problems.append("Claude Opus 5.5 is off in .env (YTI_AI_ALLOW_PREMIUM). This page can't turn it on; "
                            "only a change you make in .env can")
        else:
            out["allow_premium"] = True   # .env allows it; leaving it ticked keeps it on
    else:
        out["allow_premium"] = False
    if problems:
        return problems
    out["saved_at"] = now.isoformat()
    with locked(settings):
        f = _admin_file(settings)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(out, indent=2), encoding="utf-8")
        os.replace(tmp, f)
    return []


def reset_admin(settings: Settings) -> None:
    with locked(settings):
        _admin_file(settings).unlink(missing_ok=True)


# ---- reservations: the worst case is held before a call, released after --------------------
def _hold_seconds(settings: Settings) -> float:
    # every attempt may run to the timeout, plus the waits between retries (at most 10 s each)
    return (settings.ai_timeout_seconds + 10) * (settings.ai_max_retries + 1) + 60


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


def in_flight(settings: Settings, key: str, now: datetime | None = None) -> bool:
    return any(r["key"] == key for r in _load_reservations(settings, now).values())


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
    detail: dict[str, dict[str, dict]] = {"model": {}, "task": {}, "user": {}}
    for r in calls:
        by_model[r.get("model", "?")] = by_model.get(r.get("model", "?"), 0) + 1
    for r in rows:
        for dim in detail:
            d = detail[dim].setdefault(str(r.get(dim) or ("owner" if dim == "user" else "?")),
                                       {"calls": 0, "cache_hits": 0, "input_tokens": 0, "output_tokens": 0,
                                        "cost_usd": 0.0})
            d["cache_hits" if r.get("status") == "cache hit" else "calls"] += 1
            d["input_tokens"] += int(r.get("input_tokens") or 0)
            d["output_tokens"] += int(r.get("output_tokens") or 0)
            d["cost_usd"] = round(d["cost_usd"] + float(r.get("cost_usd") or 0), 6)
    haiku = sum(n for m, n in by_model.items() if "haiku" in m)
    sonnet = sum(n for m, n in by_model.items() if "sonnet" in m)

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
        "calls_by_model": by_model, "by_model": detail["model"], "by_task": detail["task"],
        "by_user": detail["user"],
        # Share of paid calls on Haiku vs Sonnet, measured from the ledger. None until there are calls.
        "haiku_share": round(haiku / (haiku + sonnet), 3) if haiku + sonnet else None,
        "recent": [{k: r.get(k) for k in ("at", "task", "model", "status", "input_tokens", "output_tokens",
                                          "cost_usd")} for r in rows[-10:]][::-1],
        "pricing_version": PRICING_VERSION,
    }
