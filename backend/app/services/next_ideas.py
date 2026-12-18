"""AI Next-Level Ideas: Claude Sonnet writes the creative layer of the rule-built idea packs.

The packs (idea_blueprint.build_ideas) hold the facts: topic, niche, sub-niche, why it fits, stored evidence,
reference videos, viewer questions, related phrases and overlap with the creator's uploads. Claude gets those
facts (reference video titles only when the owner shares YouTube data with the AI) plus the creator's profile
and format, and returns for each idea:

  3-5 titles, a hook, a thumbnail concept, a structure, a production approach for the creator's format,
  the viewer it is for, why it could work (citing only evidence ids it was given), how it differs from the
  references, phrases to test (suggestions, never volumes), limitations and one next action.

Together with the facts that is the 14-part idea the owner asked for. The page keeps facts and AI text apart.
Every answer is checked: titles copied from stored videos, made-up evidence ids, video links or ids, promises
of views or money, and invented numbers make the idea fail; a failed answer is never shown or stored.
Budget, cache, ledger and routing are those of the AI Research Assistant (ai_assistant.claude_brief).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from ..config import Settings
from . import ai_assistant as AI
from . import ai_finops as F
from . import creator_profile as CP
from . import formats as FMT

TASK = "ideas"
MAX_IDEAS = 3
PROMPT_VERSION = "ideas-v1"

_S = {"type": "string"}
_L = {"type": "array", "items": {"type": "string"}}
IDEA_SCHEMA = {
    "type": "object",
    "properties": {
        "ideas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "idea_id": _S, "titles": _L, "hook": _S, "thumbnail_concept": _S, "structure": _L,
                    "production": _L, "viewer": _S, "why_it_could_work": _S, "evidence_ids": _L,
                    "difference_from_references": _S, "phrases_to_test": _L, "limitations": _L,
                    "next_action": _S,
                },
                "required": ["idea_id", "titles", "hook", "thumbnail_concept", "structure", "production",
                             "viewer", "why_it_could_work", "evidence_ids", "difference_from_references",
                             "phrases_to_test", "limitations", "next_action"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["ideas"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """You help one YouTube creator turn researched topics into video ideas. You answer as JSON.

You get the creator's profile (their own words), their format, and for each idea the facts this app stored:
topic, niche, why it fits, evidence lines and reference videos, each with an id such as I1-E2 or I1-R1.

For every idea in the input, in the same order and with the same idea_id, write:
- titles: 3 to 5 distinct, original titles. Never reuse or lightly edit a reference title.
- hook: the first one or two spoken lines.
- thumbnail_concept: one concrete image and at most four words of text.
- structure: 4 to 7 short beats.
- production: 3 to 5 steps that suit the creator's format. For "faceless", no presenter on camera
  (voice-over, b-roll, screen, graphics, footage they may legally use).
- viewer: who it is for, from the profile and facts; say "guess:" first if it is your assumption.
- why_it_could_work: one or two sentences tied to the evidence; cite ids in evidence_ids.
- evidence_ids: only ids that appear in the input. Never invent one.
- difference_from_references: how this video would differ from the references.
- phrases_to_test: 3 to 6 search phrases to check by hand. They are suggestions; give no numbers for them.
- limitations: what the facts can't show (thin evidence, old data, unknown demand).
- next_action: one concrete next step.

Rules:
- Use only the input. Never invent statistics, view counts, search volume, CPC, RPM, revenue, growth,
  dates, channel names, video links or video ids.
- Never promise views, subscribers, virality, money or monetization.
- If the facts are thin, say so in limitations instead of filling the gap.
- Plain, everyday English unless the profile names another language; then write titles, hook and
  thumbnail text in that language and everything else in English.
"""


def _message(ctx: dict) -> str:
    return ("Write the ideas for this input. It is everything you get.\n\n"
            + json.dumps(ctx, ensure_ascii=False, indent=2))


AI.SPECS[TASK] = AI.Spec(SYSTEM_PROMPT, IDEA_SCHEMA, PROMPT_VERSION, _message)


@dataclass
class IdeasResult:
    ideas: dict[str, dict] = field(default_factory=dict)   # idea_id -> AI part
    ctx: dict = field(default_factory=dict)
    provider: str = "rules"
    model: str = ""
    cached: bool = False
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    note: str = ""
    trimmed: list[str] = field(default_factory=list)


def build_context(settings: Settings, blueprints, profile: dict, fmt: str) -> dict:
    """What Claude gets. Reference video titles go only when the owner shares YouTube data with the AI."""
    share = bool(settings.ai_share_youtube_data)
    ideas = []
    for n, b in enumerate(blueprints[:MAX_IDEAS], start=1):
        iid = f"I{n}"
        ev = [{"id": f"{iid}-E{k}", "text": e} for k, e in enumerate(b.evidence[:6], start=1)]
        if share:
            ev += [{"id": f"{iid}-R{k}", "reference_video_title": r.title, "channel": r.channel,
                    "channel_format": r.fmt, "published": r.published}
                   for k, r in enumerate(b.references[:5], start=1)]
        ideas.append({
            "idea_id": iid, "topic": b.topic, "niche": b.niche, "sub_niche": b.subniche, "why_it_fits": b.fit,
            "evidence": ev,
            "viewer_questions_word_for_word": b.audience_interest[:5],
            "related_phrases_stored": b.related_keywords[:8],
            "overlap_with_creator_uploads": b.overlap,
            "faceless_reference_channels": b.faceless_refs,
        })
    return {
        "creator_profile": CP.for_ai(profile),
        "format": FMT.PREFERENCE_LABELS.get(fmt, fmt),
        "ideas": ideas,
        "youtube_data_shared": share,
    }


# Links and video ids: a URL, youtu.be, watch?v= or /shorts/. (The word "YouTube" alone is fine.)
_URL_RE = re.compile(r"https?://|www\.|youtu\.be|watch\?v=|/shorts/", re.I)
_PROMISE_RE = re.compile(r"\b(guarantee[ds]?|go(es)? viral|million views|get rich|make money|monetiz)", re.I)
_NUMBER_CLAIM_RE = re.compile(r"\b\d[\d,.]*\s*(k|m)?\s*(views|subscribers|subs|searches|searches/month|cpc|rpm|"
                              r"per month|monthly searches|%\s*ctr)\b|\$\s?\d", re.I)


def _texts(idea: dict) -> list[str]:
    out = []
    for v in idea.values():
        out.extend(v if isinstance(v, list) else [v])
    return [str(t) for t in out]


def check(answer: dict, ctx: dict, stored_titles: list[str]) -> list[str]:
    """Problems with an answer. Any problem means the whole answer is refused (never shown, never cached)."""
    problems = []
    want = [i["idea_id"] for i in ctx["ideas"]]
    got = answer.get("ideas") if isinstance(answer, dict) else None
    if not isinstance(got, list) or [i.get("idea_id") for i in got] != want:
        return ["the answer doesn't cover the ideas it was given, in order"]
    known = {e["id"] for i in ctx["ideas"] for e in i["evidence"]}
    ref_titles = [e.get("reference_video_title", "") for i in ctx["ideas"] for e in i["evidence"]]
    for idea in got:
        iid = idea["idea_id"]
        if not 3 <= len(idea.get("titles") or []) <= 5:
            problems.append(f"{iid}: needs 3 to 5 titles")
        bad = [e for e in idea.get("evidence_ids") or [] if e not in known]
        if bad:
            problems.append(f"{iid}: evidence ids not in the input ({', '.join(bad[:3])})")
        copied = AI.copied_titles(idea.get("titles") or [], stored_titles + [t for t in ref_titles if t])
        if copied:
            problems.append(f"{iid}: title too close to a stored video ({copied[0]})")
        for t in _texts(idea):
            if _URL_RE.search(t):
                problems.append(f"{iid}: contains a link")
                break
            if _PROMISE_RE.search(t):
                problems.append(f"{iid}: promises views or money")
                break
            if _NUMBER_CLAIM_RE.search(t):
                problems.append(f"{iid}: states a figure the input doesn't have")
                break
    return problems


def generate(session: Session, settings: Settings, blueprints, *, group_slug: str | None, tester: bool = False,
             client=None, now: datetime | None = None, profile: dict | None = None) -> IdeasResult:
    """Claude's creative layer for the first MAX_IDEAS packs, or a plain explanation when it can't run.
    The rule-written suggestions stay on the page either way."""
    settings = F.effective(settings)
    profile = profile if profile is not None else CP.get(session, group_slug, tester=tester)
    fmt = profile.get("format") or FMT.preference(session)
    res = IdeasResult()
    if not blueprints:
        res.note = "There is no idea to write for: the research found nothing to build on."
        return res
    if tester:
        res.note = "AI is switched off in test copies."
        return res
    ctx = build_context(settings, blueprints, profile, fmt)
    res.ctx = ctx
    st = AI.status(settings, now)
    if not (st.claude_ready or st.cache_ready):
        res.note = "Claude isn't available: " + "; ".join(st.closed_gates or st.cache_gates) + "."
        return res
    stored = AI._stored_titles(session)
    try:
        res.trimmed = AI.fit_context(settings, ctx, TASK)
        r = AI.claude_brief(settings, ctx, client=client, now=now, task=TASK,
                            check=lambda a: check(a, ctx, stored))
    except AI.AssistantError as exc:
        res.note = str(exc).replace("AI brief", "AI answer").replace("the rules made this one",
                                                                       "only the rule-written suggestions are shown")
        return res
    res.ideas = {i["idea_id"]: i for i in r.brief.get("ideas", [])}
    res.provider, res.model, res.cached = r.provider, r.model, r.cached
    res.cost_usd, res.input_tokens, res.output_tokens = r.cost_usd, r.input_tokens, r.output_tokens
    res.note = r.note or ""
    return res


# ---- Saving a complete AI idea --------------------------------------------------------------------------
SAVED_VERSION = 1


def peek(settings: Settings, ctx: dict, stored_titles: list[str], now: datetime | None = None) -> dict | None:
    """The stored (cached) answer for exactly this context, read without calling Claude and without a ledger
    row: saving an idea the creator already paid for costs nothing. Answers that fail today's checks are
    not returned."""
    settings = F.effective(settings)
    for tier, model in F.candidates(settings, TASK):
        hit = F.cache_get(settings, AI.brief_cache_key(settings, model, tier, ctx, TASK), now)
        if hit is not None and not check(hit["brief"], ctx, stored_titles):
            return {"brief": hit["brief"], "model": hit.get("model", model), "at": hit.get("at", "")}
    return None


def creative_record(blueprint, ai_idea: dict, *, model: str, generated_at: str, q: str, group: str | None,
                    profile: dict, now: datetime | None = None) -> dict:
    """Everything a creator needs to reopen the idea later with no new request. YouTube data is kept as
    video ids only (titles are looked up from the stored videos when the idea is shown, and disappear with
    them under the retention rules); the creative text is the creator's own to keep."""
    now = now or datetime.now(timezone.utc)
    return {
        "version": SAVED_VERSION,
        "topic": blueprint.topic, "niche": blueprint.niche, "sub_niche": blueprint.subniche,
        "angle_rules": blueprint.angle,
        "titles": list(ai_idea.get("titles") or []), "hook": ai_idea.get("hook", ""),
        "thumbnail_concept": ai_idea.get("thumbnail_concept", ""),
        "structure": list(ai_idea.get("structure") or []), "production": list(ai_idea.get("production") or []),
        "viewer": ai_idea.get("viewer", ""), "why_it_could_work": ai_idea.get("why_it_could_work", ""),
        "difference_from_references": ai_idea.get("difference_from_references", ""),
        "keyword_suggestions": list(ai_idea.get("phrases_to_test") or []),
        "evidence": list(blueprint.evidence), "evidence_ids_cited": list(ai_idea.get("evidence_ids") or []),
        "reference_video_ids": [r.video_id for r in blueprint.references if r.video_id],
        "limitations": list(ai_idea.get("limitations") or []) + list(blueprint.limitations),
        "next_action": ai_idea.get("next_action", ""),
        "provenance": {"source": "AI suggestion (Claude), checked by the app before it was shown",
                       "provider": "anthropic", "model": model, "prompt_version": PROMPT_VERSION,
                       "generated_at": generated_at, "saved_at": now.isoformat(timespec="seconds"),
                       "research_input": q[:300], "research_group": group or "",
                       "profile_scope": profile.get("scope", "group"), "format": profile.get("format", "")},
    }
