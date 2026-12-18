"""AI Research Assistant: a creator brief for one topic of one research group, from the dashboard.

Two providers behind one interface:
- "rules": no AI. Fixed templates built from the topic you typed, plus the evidence stored in the
  app. Always available, costs nothing, never leaves this computer.
- "anthropic": the Claude API (official `anthropic` SDK, optional: requirements-ai.txt). Used only
  when every gate below is open; otherwise the page says which gate is closed and uses "rules".

Gates for the Claude API, all checked on every request:
1. YTI_AI_ASSISTANT_ENABLED=true and YTI_AI_PROVIDER=anthropic (off by default);
2. YTI_ANTHROPIC_API_KEY set in .env (read on the server only, never shown or logged);
3. the `anthropic` package installed;
4. not paused from the dashboard;
5. the daily and monthly dollar limits, minus requests already running, leave room for the largest
   possible cost of this request (held as a reservation until the answer comes back);
6. fewer than YTI_AI_MAX_CONCURRENT requests running, and no run of provider errors (the breaker).

Cost control (services/ai_finops.py): routing is fixed per task, no model call picks the model. The brief is
advanced research, so it uses the standard model (Claude Sonnet 5.5) at its configured effort; it never steps
down to Haiku to save money (the rules make the brief when the budget is short). Opus is reachable only through
the premium task after the owner's typed approval on the AI settings page. No server-side fallback model is
asked for. The context is cut to the task's input limit (advanced: YTI_AI_ADVANCED_INPUT_TOKENS). A brief
that passed the checks is kept for YTI_AI_CACHE_HOURS and reused for the same context, model and
prompt version at no cost; the same request already running is waited for, not paid twice.

Data policy: while YTI_AI_SHARE_YOUTUBE_DATA is False (the default), only the owner's own words
go to the API: the topic, the group's name and description, niche labels, audience notes and
markets they typed. Stored YouTube data (titles, channel names, statistics, comments) stays here.
The evidence section of the brief is always filled by the app from its own records, never by the
model, and every item says what kind of evidence it is.

Every brief, from either provider, passes the same checks: all sections present, exactly seven
titles, no promise of views, virality or money, and no title copied from a stored competitor video.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from . import ai_finops as F

PROVIDERS = ("rules", "anthropic")
EVIDENCE_KINDS = ("verified_fact", "observed_evidence", "hypothesis", "suggestion")
EVIDENCE_KIND_LABELS = {
    "verified_fact": "Verified fact (your note with a primary source)",
    "observed_evidence": "Observed evidence (stored YouTube record or what you saw)",
    "hypothesis": "Hypothesis (not proven)",
    "suggestion": "Suggestion (an idea to test)",
}
TITLE_COUNT = 7
# The sections the model writes. "evidence" is added by the app, never by the model.
MODEL_SECTIONS = ("topic_summary", "audience", "problem", "coverage", "angles", "titles", "hooks",
                  "thumbnail_concepts", "limitations", "next_actions")
SECTION_LABELS = {
    "topic_summary": "Topic summary", "audience": "Audience", "problem": "Audience problem or interest",
    "evidence": "Evidence", "coverage": "What already covers it", "angles": "Angles", "titles": "Seven titles",
    "hooks": "Hooks", "thumbnail_concepts": "Thumbnail concepts", "limitations": "Limitations",
    "next_actions": "Next actions",
}
SECTION_ORDER = ("topic_summary", "audience", "problem", "evidence", "coverage", "angles", "titles", "hooks",
                 "thumbnail_concepts", "limitations", "next_actions")

_LIST = {"type": "array", "items": {"type": "string"}}
BRIEF_SCHEMA = {
    "type": "object",
    "properties": {
        "topic_summary": {"type": "string"}, "audience": {"type": "string"}, "problem": {"type": "string"},
        "coverage": {"type": "string"}, "angles": _LIST, "titles": _LIST, "hooks": _LIST,
        "thumbnail_concepts": _LIST, "limitations": _LIST, "next_actions": _LIST,
    },
    "required": list(MODEL_SECTIONS),
    "additionalProperties": False,
}

SYSTEM_PROMPT = """You help one YouTube creator plan a video. You write a creator brief as JSON.

Rules:
- Use only the context you are given. If it is thin, say so in "limitations"; never invent figures,
  search volume, revenue, RPM, demographics, growth or rankings.
- Write exactly seven distinct, original titles and one hook for each title, in the same order.
- Never promise views, subscribers, virality, money or monetization.
- Never reuse a title you know from another channel; write new wording.
- "problem" and "audience" describe what the creator told you; mark anything else as a guess.
- "coverage" says what the context shows about existing coverage, or that it shows nothing.
- Plain, everyday English. No hype words.
"""

# Words of a title that carry no meaning for the copy check.
_STOP = frozenset("a an the and or of to in on for with how what why is are your my i you it this that".split())


class AssistantError(ValueError):
    """A problem the owner can fix: shown on the page in plain words."""


@dataclass
class Status:
    provider_setting: str
    enabled_setting: bool
    key_present: bool
    sdk_installed: bool
    paused: bool
    share_youtube_data: bool
    model: str
    spent_today_usd: float
    spent_month_usd: float
    daily_limit_usd: float
    monthly_limit_usd: float
    closed_gates: list[str] = field(default_factory=list)
    # The gates that also close the brief cache: AI switched off, provider not anthropic, or paused. A used-up
    # budget, a missing key or an open breaker stop new calls only; a stored answer costs nothing to reuse.
    cache_gates: list[str] = field(default_factory=list)
    route_note: str = ""
    usage: dict = field(default_factory=dict)
    budget_alerts: list = field(default_factory=list)

    @property
    def claude_ready(self) -> bool:
        return not self.closed_gates

    @property
    def cache_ready(self) -> bool:
        return not self.cache_gates

    @property
    def active_provider(self) -> str:
        return "anthropic" if self.claude_ready else "rules"


@dataclass
class BriefResult:
    brief: dict
    provider: str                 # who wrote it: "anthropic" or "rules"
    model: str | None = None
    note: str = ""                # why "rules" was used, or what went wrong, in plain words
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    warnings: list[str] = field(default_factory=list)
    cached: bool = False
    tier: str = ""
    route_note: str = ""
    cache_key: str = ""
    trimmed: list[str] = field(default_factory=list)


# ---- state: usage ledger and pause switch (files, not the database) -------------------------
state_dir = F.state_dir
usage_rows = F.usage_rows
record_usage = F.record_usage
spent = F.spent


def _pause_file(settings: Settings) -> Path:
    return state_dir(settings) / "paused"


def is_paused(settings: Settings) -> bool:
    return _pause_file(settings).exists()


def set_paused(settings: Settings, paused: bool) -> None:
    f = _pause_file(settings)
    if paused:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
    elif f.exists():
        f.unlink()


def sdk_installed() -> bool:
    import importlib.util
    return importlib.util.find_spec("anthropic") is not None


def status(settings: Settings, now: datetime | None = None) -> Status:
    settings = F.effective(settings)
    d, m = spent(settings, now)
    st = Status(provider_setting=settings.ai_provider, enabled_setting=settings.ai_assistant_enabled,
                key_present=bool(settings.anthropic_api_key.strip()), sdk_installed=sdk_installed(),
                paused=is_paused(settings), share_youtube_data=settings.ai_share_youtube_data,
                model=F.model_for(settings, F.task_tier(settings, "brief")), spent_today_usd=d, spent_month_usd=m,
                daily_limit_usd=settings.ai_daily_limit_usd, monthly_limit_usd=settings.ai_monthly_limit_usd)
    gates = []
    if not settings.ai_assistant_enabled:
        gates.append("The AI assistant is off (YTI_AI_ASSISTANT_ENABLED is not true in .env).")
    if not F.task_enabled(settings, "brief"):
        gates.append("AI briefs are switched off on the AI settings page.")
    if settings.ai_provider != "anthropic":
        gates.append("The provider is set to rules (YTI_AI_PROVIDER is not anthropic).")
    if st.paused:
        gates.append("Paused from this page.")
    # A stored answer needs only these three: no key, package or budget is used to reuse it.
    st.cache_gates = list(gates)
    if not st.key_present:
        gates.append("No Anthropic API key in .env (YTI_ANTHROPIC_API_KEY).")
    if not st.sdk_installed:
        gates.append("The anthropic package isn't installed (pip install -r requirements-ai.txt).")
    if d >= settings.ai_daily_limit_usd:
        gates.append(f"Today's limit of ${settings.ai_daily_limit_usd:.2f} is used up.")
    if m >= settings.ai_monthly_limit_usd:
        gates.append(f"This month's limit of ${settings.ai_monthly_limit_usd:.2f} is used up.")
    until = F.breaker_until(settings, now)
    if until is not None:
        gates.append(f"Stopped after {settings.ai_breaker_errors} provider errors in a row; it opens again at "
                     f"{until.strftime('%H:%M')} UTC.")
    st.closed_gates = gates
    st.usage = F.usage_summary(settings, now)
    st.budget_alerts = F.budget_alerts(settings, now)
    return st


# ---- context -------------------------------------------------------------------------------
def build_context(session: Session, settings: Settings, group_ref, topic_ref, *, audience_note: str = "",
                  preferences: str = "") -> tuple[dict, dict]:
    """(context sent to a provider, local research brief). The local brief never leaves the app
    unless ai_share_youtube_data is on; then only titles and raw figures of its videos go too."""
    from . import groups as G
    from .research_brief import BriefError, build_research_brief

    try:
        local = build_research_brief(session, group_ref, topic_ref, questions_enabled=False,
                                     share_question_text=False)
    except BriefError as exc:
        raise AssistantError(str(exc)) from exc
    grp = G.get_group(session, group_ref)
    owned = G.owned_channels(session, grp)
    from ..models import ChannelProfile, Niche, ResearchTopic
    topic = session.get(ResearchTopic, local["topic"]["id"])
    niche = session.get(Niche, topic.niche_id) if topic is not None and topic.niche_id else None
    profiles = [session.get(ChannelProfile, c.id) for c in owned]
    audience_typed = [p.target_audience for p in profiles if p is not None and p.target_audience]
    markets = sorted({m.strip() for c in owned for m in (c.target_markets or "").split(",") if m.strip()})
    local["observed_phrases"] = _observed_phrases(session, local["topic"]["title"], grp)
    ctx = {
        "research_group": {"name": grp.name, "description": grp.description or ""},
        "topic": {"title": local["topic"]["title"], "description": local["topic"]["description"] or ""},
        "niche": niche.name if niche is not None else "",
        "sub_niches": sorted({c.candidate_subniche for c in owned if c.candidate_subniche}),
        "audience_notes_from_owner": audience_typed + ([audience_note] if audience_note.strip() else []),
        "audience_problems_from_owner": [p["problem"] for p in local["audience_problems"]],
        "markets": markets,
        "owner_preferences": preferences.strip(),
        "evidence_summary": {k: v for k, v in local["evidence_inventory"].items()}
        if isinstance(local.get("evidence_inventory"), dict) else {},
        "youtube_data_shared": bool(settings.ai_share_youtube_data),
    }
    if settings.ai_share_youtube_data:
        ctx["stored_videos"] = [{"title": v.get("title"), "channel": v.get("channel_title"),
                                 "collected_at": v.get("collected_at")} for v in local["videos"][:20]]
    return ctx, local


def evidence_items(local: dict) -> list[dict]:
    """The evidence section, built here from stored records. Each item names its kind."""
    out = []
    for s in local.get("searches", [])[:5]:
        out.append({"kind": "observed_evidence", "ref": s["id"],
                    "text": f"Saved search {s['query']!r}" + ("" if s.get("collected_at") else " (not run yet)"),
                    "source_url": s.get("source_url"), "date": s.get("collected_at")})
    for v in local.get("videos", [])[:5]:
        out.append({"kind": "observed_evidence", "ref": v.get("id"),
                    "text": f"Stored video from a search: {v.get('title') or v.get('youtube_video_id')}",
                    "source_url": v.get("url") or v.get("source_url"), "date": v.get("collected_at")})
    for c in local.get("competitors", [])[:5]:
        out.append({"kind": "observed_evidence", "ref": c.get("id"),
                    "text": f"Channel tracked in this group: {c.get('title') or c.get('youtube_channel_id')}",
                    "source_url": c.get("source_url"), "date": c.get("collected_at")})
    for n in local.get("owner_notes", []):
        kind = {"fact": "verified_fact", "observation": "observed_evidence", "hypothesis": "hypothesis",
                "recommendation": "suggestion", "question": "hypothesis"}.get(n.get("kind"), "observed_evidence")
        if kind == "verified_fact" and not n.get("source_url"):
            kind = "observed_evidence"  # a fact needs a primary source
        out.append({"kind": kind, "ref": n["id"], "text": n["text"], "source_url": n.get("source_url"),
                    "date": n.get("collected_at")})
    for a in local.get("audience_problems", []):
        out.append({"kind": "observed_evidence" if a.get("source_url") else "hypothesis", "ref": a["id"],
                    "text": f"Audience problem you recorded: {a['problem']} (word check: {a.get('coverage')}; "
                            "a word match is not proof the topic is covered or wanted)",
                    "source_url": a.get("source_url"), "date": a.get("collected_at")})
    return out


# ---- rules provider ------------------------------------------------------------------------
def _observed_phrases(session: Session, seed: str, grp) -> list[dict]:
    """Wording other channels in this group really use (2+ channels, from stored titles and tags), via the
    keyword suggestions engine. Read only, no quota, no AI. Phrases the owner marked not relevant stay out."""
    from . import keyword_suggestions as K
    try:
        res = K.suggest(session, seed, scope=grp)
    except Exception:  # noqa: BLE001  a title helper must never break the brief
        return []
    order = {"content_topic": 0, "observed_title": 1, "observed_tag": 2}
    rows = [s for s in res.observed if s.channels >= 2 and s.feedback != "not_relevant"]
    rows.sort(key=lambda s: (order.get(s.source, 9), -s.channels, -s.videos))
    return [{"phrase": s.phrase, "source": s.source, "channels": s.channels, "basis": s.basis} for s in rows[:12]]


def _sentence(text: str, limit: int = 70) -> str:
    text = " ".join((text or "").split()).strip().rstrip(".!")
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(",;:")
    return text[:1].upper() + text[1:] if text else ""


_PHRASE_FORMS = ("{p}: what I'd check first", "{p}, explained step by step", "{p}: the honest basics",
                 "What to know about {p}", "{p}: what I found")
_PHRASE_HOOKS = ("Here's the first thing I'd check about {p}.", "Let's go through {p} one step at a time.",
                 "If {p} is new to you, start here.", "This is what I'd want to know about {p} before starting.",
                 "I looked into {p}. Here's what I found.")


def evidence_titles(ctx: dict, local: dict, stored_titles: list[str] | None = None) -> list[tuple[str, str, str]]:
    """(title, hook, evidence note) built from stored evidence first, fixed templates only to fill the rest.
    Order: audience problems you recorded that your uploads don't cover yet, saved searches where other
    channels have videos and your uploads don't, wording 2+ other channels use, then templates (marked)."""
    t = ctx["topic"]["title"].strip()
    stored_titles = stored_titles or []
    out: list[tuple[str, str, str]] = []
    keys: set[frozenset] = set()

    def add(title: str, hook: str, note: str) -> None:
        if len(out) >= TITLE_COUNT:
            return
        k = frozenset(_norm_words(title))
        if not k or k in keys or copied_titles([title], stored_titles):
            return
        keys.add(k)
        out.append((title, hook, note))

    probs = sorted(local.get("audience_problems", []),
                   key=lambda a: bool(a.get("your_uploads_with_these_words")))
    for a in probs:
        p = _sentence(a.get("problem", ""))
        if not p:
            continue
        covered = "your uploads already use these words" if a.get("your_uploads_with_these_words") else \
            "none of your uploads in this group use these words yet"
        src = " (source linked)" if a.get("source_url") else " (no source link yet, so a hypothesis)"
        title = f"{p}? What I'd check first" if not p.endswith("?") else f"{p} What I'd check first"
        add(title, f"If this sounds like you: {p.rstrip('?').lower()}. Here's where I'd start.",
            f"{a['id']}: audience problem you recorded{src}; {covered}.")
    for g in local.get("content_gaps", []):
        if not g.get("gap"):
            continue
        q = _sentence(g.get("query", ""), 50)
        if q:
            add(f"{q}: what I found", f"I looked into {q.lower()}. Here's what I found.",
                f"{g['id']}: saved search {g.get('query')!r} stored other channels' videos; none of your uploads "
                "in this group match it.")
    for i, ph in enumerate(local.get("observed_phrases", [])):
        p = _sentence(ph.get("phrase", ""), 50)
        if not p:
            continue
        form = _PHRASE_FORMS[i % len(_PHRASE_FORMS)]
        add(form.format(p=p), _PHRASE_HOOKS[i % len(_PHRASE_HOOKS)].format(p=p.lower()),
            f"Wording other channels use: {ph.get('basis') or ph.get('phrase')}")
    templates = [(f"{t}: what to check first", f"Here is the first thing to check about {t}, and why it matters."),
                 (f"{t} explained step by step", f"Let's go through {t} one step at a time."),
                 (f"The {t} mistakes I'd avoid", f"These are the {t} mistakes that cost the most time."),
                 (f"{t} for beginners: the honest basics", f"If you're new to {t}, start with these basics."),
                 (f"Is {t} worth it? What I found", f"I looked at what {t} really involves. Here's what I found."),
                 (f"{t}: three things nobody told me", f"Three parts of {t} that guides usually skip."),
                 (f"Before you try {t}, watch this", f"Before you spend time or money on {t}, know this."),
                 (f"{t}: the questions I'd ask first", f"These are the questions I'd ask before starting {t}."),
                 (f"What I'd want to know about {t}", f"Here's what I'd want to know about {t}.")]
    for title, hook in templates:
        add(title, hook, "Template: no stored evidence behind this one. Rewrite it in your own voice.")
    return out


def rules_brief(ctx: dict, local: dict, stored_titles: list[str] | None = None) -> dict:
    t = ctx["topic"]["title"].strip()
    aud = "; ".join(ctx["audience_notes_from_owner"]) or "Not written yet. Add who it is for on My Channels."
    probs = ctx["audience_problems_from_owner"]
    inv = ctx.get("evidence_summary") or {}
    have = ", ".join(f"{k}: {v}" for k, v in inv.items()) if inv else "no evidence summary"
    made = evidence_titles(ctx, local, stored_titles)
    titles = [x[0] for x in made]
    hooks = [x[1] for x in made]
    based = sum(1 for x in made if not x[2].startswith("Template"))
    return {
        "topic_summary": f"{t}. {ctx['topic']['description']}".strip(),
        "audience": aud,
        "problem": "; ".join(probs) if probs else "No audience problem recorded for this topic yet (a hypothesis "
                   "until you add one with a source).",
        "coverage": f"Stored evidence for this topic: {have}. Coverage is a word match on stored records only.",
        "angles": [f"Practical walkthrough of {t}", f"Common mistakes with {t}", f"Honest first look at {t}"],
        "titles": titles, "hooks": hooks, "title_evidence": [x[2] for x in made],
        "thumbnail_concepts": [f"One clear object for {t} with a 2-3 word label",
                               "Before and after split, no fake reactions",
                               "Close-up of the key detail with a simple arrow"],
        "limitations": ["Made by rules, not by AI. Rewrite the titles and hooks in your own voice.",
                        f"{based} of {len(titles)} titles come from stored evidence (named under each title); "
                        "the rest are fixed templates.",
                        "No search volume, growth or score: none is available or calculated."]
        + list(local.get("limitations", []))[:3],
        "next_actions": list(local.get("next_research_steps", []))[:5]
        or ["Run the saved searches for this topic, then open the brief again."],
    }


# ---- checks --------------------------------------------------------------------------------
def _norm_words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in _STOP]


def copied_titles(titles: list[str], stored_titles: list[str]) -> list[str]:
    """Titles equal to, or nearly the same words as, a stored video title (80%+ word overlap)."""
    stored = [set(_norm_words(s)) for s in stored_titles if s]
    bad = []
    for t in titles:
        w = set(_norm_words(t))
        if not w:
            continue
        for s in stored:
            if s and len(w & s) / len(w | s) >= 0.8:
                bad.append(t)
                break
    return bad


def check_brief(brief: dict, stored_titles: list[str]) -> list[str]:
    """Problems that make a brief unusable. Empty list = fine."""
    from .research_workflow import promises
    problems = []
    for k in MODEL_SECTIONS:
        v = brief.get(k)
        if v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, list) and not v):
            problems.append(f"missing section: {SECTION_LABELS[k]}")
    titles = [str(x).strip() for x in brief.get("titles") or []]
    if len(titles) != TITLE_COUNT:
        problems.append(f"needs exactly {TITLE_COUNT} titles, got {len(titles)}")
    if len({x.lower() for x in titles}) != len(titles):
        problems.append("two titles are the same")
    if len(brief.get("hooks") or []) != len(titles):
        problems.append("needs one hook per title")
    text = "\n".join(str(v) if isinstance(v, str) else "\n".join(map(str, v))
                     for k, v in brief.items() if k in MODEL_SECTIONS and v)
    for p in promises(text):
        problems.append(f"makes a promise research can't back: {p!r}")
    for t in copied_titles(titles, stored_titles):
        problems.append(f"title copies a stored video title: {t!r}")
    return problems


def _stored_titles(session: Session) -> list[str]:
    from ..models import Video
    return [t for t in session.scalars(select(Video.title)) if t]


# ---- Claude API provider -------------------------------------------------------------------
def make_client(settings: Settings):
    """The SDK retries nothing by itself (max_retries=0): claude_brief retries only what Anthropic turned down
    before running, so a retry can never be a second billed attempt."""
    import anthropic
    return anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=settings.ai_timeout_seconds,
                               max_retries=0)


def _user_message(ctx: dict) -> str:
    return ("Write the creator brief for this context. It is everything you get.\n\n"
            + json.dumps(ctx, ensure_ascii=False, indent=2))


PROMPT_VERSION = "brief-v1"
SCHEMA_HASH = hashlib.sha256(json.dumps(BRIEF_SCHEMA, sort_keys=True).encode("utf-8")).hexdigest()[:12]
_REQUEST_OVERHEAD = 300  # tokens for message framing and the output format, added to the estimate


@dataclass(frozen=True)
class Spec:
    """What one AI task sends: its instructions, output schema, prompt version and user message."""
    system: str
    schema: dict
    version: str
    message: object  # ctx -> str

    @property
    def schema_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.schema, sort_keys=True).encode("utf-8")).hexdigest()[:12]


# Other tasks register here (services/next_ideas.py adds "ideas"). Unlisted tasks are briefs, read from the
# module's current values each time so a changed PROMPT_VERSION makes old answers unreachable.
SPECS: dict[str, Spec] = {}


def spec_for(task: str) -> Spec:
    return SPECS.get(task) or Spec(SYSTEM_PROMPT, BRIEF_SCHEMA, PROMPT_VERSION, _user_message)


def est_input_tokens(ctx: dict, task: str = "brief") -> int:
    sp = spec_for(task)
    return F.est_tokens(sp.system + sp.message(ctx) + json.dumps(sp.schema)) + _REQUEST_OVERHEAD


def count_input_tokens(client, settings: Settings, ctx: dict, model: str, task: str = "brief") -> int | None:
    """Anthropic's own count of the system prompt and message (free endpoint, its own rate limit), plus the
    estimated output-format overhead, which count_tokens isn't given. None when switched off or it fails."""
    if not settings.ai_count_tokens:
        return None
    counter = getattr(getattr(client, "messages", None), "count_tokens", None)
    if counter is None:
        return None
    try:
        sp = spec_for(task)
        r = counter(model=model, system=sp.system, messages=[{"role": "user", "content": sp.message(ctx)}])
        n = int(getattr(r, "input_tokens", 0) or 0)
    except Exception:  # noqa: BLE001 - counting is optional; the estimate stands in
        return None
    if n <= 0:
        return None
    return n + F.est_tokens(json.dumps(spec_for(task).schema)) + _REQUEST_OVERHEAD


# Lists cut first when the context is too big, in this order; each step drops the last half.
_TRIM_ORDER = ("stored_videos", "audience_problems_from_owner", "audience_notes_from_owner", "sub_niches",
               "markets")
_TEXT_LIMITS = {"owner_preferences": 1000}


def fit_context(settings: Settings, ctx: dict, task: str = "brief") -> list[str]:
    """Cut ctx in place until its estimate fits the task's input limit. Returns what was cut, in plain words.
    The topic and group are never cut; if they alone don't fit, AssistantError. The estimate runs high on
    purpose (3 characters a token); claude_brief then checks Anthropic's own count before sending."""
    def size():
        return est_input_tokens(ctx, task)
    limit = F.input_limit(settings, task)
    cut = []
    for k, n in _TEXT_LIMITS.items():
        if len(ctx.get(k) or "") > n:
            ctx[k] = ctx[k][:n]
            cut.append(f"{k} shortened to {n} characters")
    for key in _TRIM_ORDER:
        while size() > limit and ctx.get(key):
            before = len(ctx[key])
            ctx[key] = ctx[key][: before // 2]
            cut.append(f"{key}: {before} to {len(ctx[key])}")
    if size() > limit:
        raise AssistantError(f"The topic and group text alone are about {size()} tokens, more "
                             f"than the input limit of {limit} for this task. Shorten them. Nothing was sent.")
    return cut


def max_cost_estimate(settings: Settings, ctx: dict, model: str | None = None, task: str = "brief") -> float:
    model = model or F.model_for(settings, F.task_tier(settings, task))
    return F.worst_case(model, est_input_tokens(ctx, task), F.max_output(settings, task))


def brief_cache_key(settings: Settings, model: str, tier: str, ctx: dict, task: str = "brief") -> str:
    """Everything that changes the answer is in the key: prompt and schema version, model, effort, output limit,
    the data-sharing permission and the whole context (research group, topic, every word sent). Changing any
    of them makes old answers unreachable; they expire on their own after YTI_AI_CACHE_HOURS."""
    sp = spec_for(task)
    return F.cache_key(prompt=sp.version, schema=sp.schema_hash, model=model, tier=tier, task=task,
                       effort=F.effort_for(settings, tier), max_out=F.max_output(settings, task),
                       share_youtube_data=bool(settings.ai_share_youtube_data), ctx=ctx)


def _error_text(exc: Exception) -> str:
    try:
        import anthropic
    except ImportError:  # pragma: no cover - only reached with a fake client
        anthropic = None
    if anthropic is not None:
        if isinstance(exc, anthropic.AuthenticationError):
            return "The API key was refused. Check YTI_ANTHROPIC_API_KEY in .env."
        if isinstance(exc, anthropic.PermissionDeniedError):
            return "The API key isn't allowed to use this model."
        if isinstance(exc, anthropic.RateLimitError):
            return "Too many requests right now. Try again in a minute."
        if isinstance(exc, anthropic.APITimeoutError):
            return "The request took too long and was stopped."
        if isinstance(exc, anthropic.APIConnectionError):
            return "Couldn't reach the Anthropic API. Check the internet connection."
        if isinstance(exc, anthropic.APIStatusError):
            return f"The Anthropic API returned an error (HTTP {exc.status_code})."
    if isinstance(exc, TimeoutError):
        return "The request took too long and was stopped."
    return f"Unexpected error from the AI provider ({type(exc).__name__})."


def _call_claude(client, settings: Settings, ctx: dict, model: str, task: str = "brief",
                 tier: str = "standard"):
    kw = dict(
        model=model,
        max_tokens=F.max_output(settings, task),
        system=spec_for(task).system,
        output_config={"effort": F.effort_for(settings, tier),
                       "format": {"type": "json_schema", "schema": spec_for(task).schema}},
        messages=[{"role": "user", "content": spec_for(task).message(ctx)}],
    )
    # No `fallbacks`: a server-side fallback would retry a declined request on another, more expensive model
    # (the owner prohibited automatic expensive fallbacks). A refusal is recorded and the rules make the brief.
    return client.beta.messages.create(**kw)


sleep = time.sleep  # tests replace it


def _wait_for_cache(settings: Settings, key: str, now: datetime) -> dict | None:
    """Wait while another request makes the same answer. The answer is stored before that request lets go,
    so once nothing is in flight the cache is read one last time."""
    deadline = time.monotonic() + settings.ai_timeout_seconds
    while time.monotonic() < deadline:
        hit = F.cache_get(settings, key)
        if hit is not None:
            return hit
        if not F.in_flight(settings, key, now):
            return F.cache_get(settings, key)
        sleep(0.5)
    return None


def _cache_hit(settings: Settings, hit: dict, model: str, tier: str, key: str, ctx: dict, now: datetime,
               note: str, task: str = "brief") -> BriefResult:
    F.record_usage(settings, {"at": now.isoformat(), "provider": "anthropic", "task": task, "tier": tier,
                              "user": "owner",
                              "model": model, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0,
                              "status": "cache hit", "pricing_version": F.PRICING_VERSION,
                              "youtube_data_shared": ctx["youtube_data_shared"]})
    return BriefResult(brief=hit["brief"], provider="anthropic", model=hit.get("model", model), cached=True,
                       tier=tier, cache_key=key, route_note=note,
                       note=f"Reused the AI brief made {hit['at'][:16].replace('T', ' ')} UTC for the same "
                            "context (no new cost).")


def find_cached(settings: Settings, ctx: dict, now: datetime | None = None,
                task: str = "brief", check=None) -> BriefResult | None:
    """A stored answer for this exact request from any model the task may use, looked up before the budget is
    checked: reusing an answer costs nothing, so a used-up budget doesn't hide it. A stored answer that fails
    today's checks (say a title now matches a video saved since) is skipped, not reused."""
    now = now or datetime.now(timezone.utc)
    for tier, model in F.candidates(settings, task):
        key = brief_cache_key(settings, model, tier, ctx, task)
        hit = F.cache_get(settings, key, now)
        if hit is not None and not (check and check(hit["brief"])):
            return _cache_hit(settings, hit, model, tier, key, ctx, now, "", task)
    return None


def claude_brief(settings: Settings, ctx: dict, client=None, now: datetime | None = None,
                 task: str = "brief", check=None) -> BriefResult:
    """One brief from Claude. Order: stored answer first (free), then the client, a real token count, the
    route, the worst-case hold, the call with retries only for refusals that weren't billed, the checks, the
    stored answer, and only then the hold is let go with the cost written down. `check(brief)` returns a list
    of problems; a brief with problems is neither returned nor stored."""
    now = now or datetime.now(timezone.utc)
    hit = find_cached(settings, ctx, now, task, check)
    if hit is not None:
        return hit
    if client is None:
        try:
            client = make_client(settings)
        except Exception as exc:  # noqa: BLE001 - nothing is held yet, so nothing to release
            raise AssistantError("The Anthropic client couldn't start "
                                 f"({type(exc).__name__}). Nothing was sent.") from exc
    est_in = est_input_tokens(ctx, task)
    tokens = est_in
    counted = count_input_tokens(client, settings, ctx, F.model_for(settings, F.task_tier(settings, task)), task)
    if counted is not None:
        tokens = counted
    limit = F.input_limit(settings, task)
    if tokens > limit:
        raise AssistantError(f"The context is {tokens} tokens"
                             + (" (counted by Anthropic)" if counted is not None else " (estimated)")
                             + f", over the input limit of {limit} for this task. Nothing was sent.")
    try:
        rt = F.route(settings, task, tokens, now)
    except F.BudgetError as exc:
        raise AssistantError(str(exc)) from exc
    key = brief_cache_key(settings, rt.model, rt.tier, ctx, task)
    try:
        rid = F.reserve(settings, key, rt.worst_usd, now)
    except F.InFlight:
        hit = _wait_for_cache(settings, key, now)
        if hit is not None:
            return _cache_hit(settings, hit, rt.model, rt.tier, key, ctx, now, rt.reason, task)
        raise AssistantError("The same brief was being made in another window and didn't finish in time. "
                             "Nothing was sent.") from None
    except F.BudgetError as exc:
        raise AssistantError(str(exc)) from exc
    started = time.monotonic()
    row = {"at": now.isoformat(), "provider": "anthropic", "task": task, "tier": rt.tier, "model": rt.model,
           "effort": F.effort_for(settings, rt.tier), "max_output_tokens": F.max_output(settings, task),
           "user": "owner",
           "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0,
           "cost_usd": 0.0, "cost_basis": "", "reserved_usd": rt.worst_usd, "status": "",
           "input_tokens_sent": tokens, "input_counted": counted is not None, "attempts": 0,
           "pricing_version": F.PRICING_VERSION, "youtube_data_shared": ctx["youtube_data_shared"]}
    try:
        resp = None
        for attempt in range(settings.ai_max_retries + 1):
            row["attempts"] = attempt + 1
            try:
                resp = _call_claude(client, settings, ctx, rt.model, task, rt.tier)
                break
            except Exception as exc:  # noqa: BLE001 - every provider error becomes a plain message
                kind = F.error_kind(exc)
                if kind == "retry" and attempt < settings.ai_max_retries:
                    sleep(min(2 ** attempt, 10))
                    continue
                row["seconds"] = round(time.monotonic() - started, 1)
                if kind == "ambiguous":
                    # It may have run: charge the most it could have cost, so the limits stay safe.
                    row["status"] = f"error: {type(exc).__name__} (cost unknown)"
                    row["cost_usd"] = rt.worst_usd
                    row["cost_basis"] = "worst case: the request may have run (check the Anthropic Console)"
                else:
                    row["status"] = f"error: {type(exc).__name__}"
                    row["cost_basis"] = "not billed: refused before it ran"
                raise AssistantError(_error_text(exc)) from exc
        usage = getattr(resp, "usage", None)

        def n(attr):
            return int(getattr(usage, attr, 0) or 0)
        tin, tout = n("input_tokens"), n("output_tokens")
        cread, cwrite = n("cache_read_input_tokens"), n("cache_creation_input_tokens")
        served = getattr(resp, "model", None) or rt.model
        c, basis = F.usage_cost(usage, rt.model, served)
        row.update(input_tokens=tin, output_tokens=tout, cache_read_tokens=cread, cache_write_tokens=cwrite,
                   cost_usd=c, cost_basis=basis, seconds=round(time.monotonic() - started, 1), served_by=served)
        stop = getattr(resp, "stop_reason", None)
        if stop == "refusal":
            row["status"] = "refused"
            raise AssistantError("The model declined this request. The brief below was made by the rules instead.")
        if stop == "max_tokens":
            row["status"] = "cut off"
            raise AssistantError(f"The answer was cut off by the output limit of {F.max_output(settings, task)} "
                                 "tokens (thinking counts toward it). You can raise the advanced output limit on "
                                 "the AI settings page, up to YTI_AI_MAX_OUTPUT_TOKENS.")
        text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
        try:
            brief = json.loads(text)
        except ValueError as exc:
            row["status"] = "bad json"
            raise AssistantError("The answer wasn't valid JSON.") from exc
        if not isinstance(brief, dict):
            row["status"] = "bad json"
            raise AssistantError("The answer wasn't a JSON object.")
        problems = check(brief) if check else []
        if problems:
            row["status"] = "failed checks"
            raise AssistantError("The AI brief failed the checks (" + "; ".join(problems[:3])
                                 + "), so the rules made this one.")
        row["status"] = "ok"
        # Stored before the hold is let go, so a request waiting on this one finds it (single flight).
        F.cache_put(settings, key, {"brief": brief, "model": served}, now)
        return BriefResult(brief=brief, provider="anthropic", model=served, input_tokens=tin, output_tokens=tout,
                           cost_usd=row["cost_usd"], tier=rt.tier, route_note=rt.reason, cache_key=key)
    finally:
        F.release(settings, rid, row)


# ---- entry point ---------------------------------------------------------------------------
def generate_brief(session: Session, settings: Settings, group_ref, topic_ref, *, audience_note: str = "",
                   preferences: str = "", use_ai: bool = True, client=None,
                   now: datetime | None = None) -> BriefResult:
    settings = F.effective(settings)
    ctx, local = build_context(session, settings, group_ref, topic_ref, audience_note=audience_note,
                               preferences=preferences)
    stored = _stored_titles(session)
    st = status(settings, now)
    result = None
    note = ""
    trimmed: list[str] = []
    if use_ai and st.claude_ready:
        try:
            trimmed = fit_context(settings, ctx)
            result = claude_brief(settings, ctx, client=client, now=now,
                                  check=lambda b: check_brief(b, stored))
        except AssistantError as exc:
            note = str(exc)
    elif use_ai and st.cache_ready:
        # New calls are closed (budget, key, breaker) but a stored answer for the same request is free.
        try:
            trimmed = fit_context(settings, ctx)
            result = find_cached(settings, ctx, now, check=lambda b: check_brief(b, stored))
        except AssistantError:
            result = None
        if result is None:
            note = "Made by the rules, not AI: " + " ".join(st.closed_gates)
    elif use_ai:
        note = "Made by the rules, not AI: " + " ".join(st.closed_gates)
    if result is None:
        result = BriefResult(brief=rules_brief(ctx, local, stored), provider="rules", note=note)
        problems = check_brief(result.brief, stored)
        result.warnings.extend(problems)  # templates never promise; a copy hit is shown, not hidden
    result.trimmed = trimmed if result.provider == "anthropic" else []
    result.brief = dict(result.brief)
    result.brief["evidence"] = evidence_items(local)
    result.brief["context_sent"] = ctx if result.provider == "anthropic" else None
    return result
