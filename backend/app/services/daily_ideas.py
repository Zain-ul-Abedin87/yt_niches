"""Daily Ideas (Phase 4): a few rules-based video recommendations a day for one creator and one channel.

It reuses the research engine (research_context.build_context) and the Next-Level Ideas blueprints
(idea_blueprint.build_ideas), so every recommendation keeps the evidence gate: vague, off-topic, thin and
overlapping packs are left out with a reason. Inputs, in order: the chosen channel of yours (its uploads are the
comparison), the keywords, topics and sub-niches you watch, and your creator profile's niche and sub-niches.

What it adds on top: a small number per day (default 3), no repeats (not the same or a near-same topic as an idea
shown in the last 14 days, an idea you dismissed, or a video idea you already saved), a stable list for the day
(kept in daily_idea_picks), and a one-line reason why each one was chosen. No paid call is ever made here; the
"Write with Claude" button on a recommendation opens the existing budgeted Next-Level Ideas flow for its input.

Ranking is a plain ordering, never shown as a score: more other channels using the words, more stored reference
videos, viewer questions stored, references you marked faceless (when your format is faceless), and a reference
published in the last 30 days each move an idea up. None of these predicts views.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Channel, DailyIdeaPick, Opportunity, ResearchGroup, Video, WatchItem, utcnow
from . import watchlist as W

DEFAULT_COUNT = 3
MAX_COUNT = 6
REPEAT_DAYS = 14
NEAR_SAME = 82          # rapidfuzz token_set_ratio at or above this = the same idea in other words
MAX_SEEDS = 8
# Short words a title can put inside a topic ("tortilla de patatas", "history of rome"); nothing else is added.
JOINERS = frozenset("de del la el los las of the and a an for to in on di della du des von der al en y e da do".split())
HOOKS = (  # rule-written openers, rotated by rank; suggestions to rewrite, never data
    "Most videos on {p} show the same thing. In the next minute, here's the part they skip.",
    "Everyone covers {p}, but almost nobody answers the question people actually ask. That's what this video does.",
    "Before you spend time on {p}, here are the things other videos leave out.",
)


def _norm(text: str) -> str:
    return W.normalize(text)


def local_day(settings, now: datetime) -> str:
    return (now + timedelta(hours=settings.local_utc_offset_hours)).strftime("%Y-%m-%d")


def near_same(a: str, b: str) -> bool:
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return False
    return a == b or fuzz.token_set_ratio(a, b) >= NEAR_SAME


@dataclass
class Seed:
    raw: str
    why: str


def seeds_for(session: Session, group: ResearchGroup | None, owned: Channel | None, profile: dict) -> list[Seed]:
    out: list[Seed] = []
    seen: set[str] = set()

    def add(raw: str, why: str):
        k = _norm(raw)
        if k and k not in seen and len(out) < MAX_SEEDS:
            seen.add(k)
            out.append(Seed(raw, why))

    if owned is not None:
        add(owned.youtube_channel_id, f"your channel {owned.title}")
    for it in W.items(session, group, include_paused=False):
        if it.kind in ("keyword", "topic", "sub_niche"):
            add(it.label, f"the {W.KIND_LABELS[it.kind].lower()} you watch")
    for s in profile.get("confirmed_sub_niches") or []:
        add(s, "a sub-niche you confirmed")
    for s in profile.get("sub_niches") or []:
        add(s, "a sub-niche in your profile")
    if profile.get("niche"):
        add(profile["niche"], "the niche in your profile")
    if group is not None and len(out) < MAX_SEEDS:
        # Wording other channels in this research group share: lets a new channel (no uploads yet) get ideas
        # from its niche, and gives an established one topics beyond what it already makes.
        from . import keyword_families as KF
        for f in KF.group_topic_families(session, group, limit=6)[:3]:
            if f.observed:   # the shared word itself, so the phrases built around it can become ideas
                add(f.name, f"wording {f.channels} other channels in {group.name} share")
    return out


@dataclass
class Recommendation:
    topic: str
    angle: str
    fit: str
    why_chosen: str
    evidence: list[str]
    titles: list[str]
    hook: str
    thumbnail: str
    keywords: list[str]
    references: list[dict]
    structure: list[str]
    production: list[str]
    overlap: str
    limitations: list[str]
    next_action: str
    source_input: str
    source_why: str
    audience_questions: list[str] = field(default_factory=list)
    hypothesis: str = ""
    partner: str = ""
    pick_id: int | None = None
    status: str = "shown"
    opportunity_id: int | None = None


def _strength(bp, pref: str, now: datetime) -> tuple:
    recent = 0
    for r in bp.references:
        try:
            d = datetime.strptime(r.published, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            recent += int(now - d <= timedelta(days=30))
        except (ValueError, TypeError):
            pass
    n_channels = len({r.channel for r in bp.references if r.channel})
    faceless = bp.faceless_refs if pref == "faceless" else 0
    return (n_channels, faceless, len(bp.audience_interest), recent, len(bp.references))


def _why(bp, pref: str, seed: Seed) -> str:
    n_ch = len({r.channel for r in bp.references if r.channel})
    parts = [f"From {seed.why}"]
    if n_ch:
        parts.append(f"{n_ch} other channel{'s' if n_ch != 1 else ''} in your research use these words")
    if bp.audience_interest:
        parts.append(f"{len(bp.audience_interest)} stored viewer question(s) relate to it")
    if pref == "faceless" and bp.faceless_refs:
        parts.append(f"{bp.faceless_refs} reference channel(s) are ones you marked faceless")
    return "; ".join(parts) + "."


def complete_topic(topic: str, titles: list[str], _depth: int = 0) -> str:
    """Put back leading words the phrase engine cut off ("action rifle scope" -> "Lever action rifle scope") when two
    or more reference titles put the same real word right before the phrase (at most two words). Never adds a number
    or a filler word."""
    from . import text_match
    words = topic.lower().split()
    if not words or len(words) >= 5 or _depth >= 2:
        return topic[:1].upper() + topic[1:]
    stems = [text_match._stem(w) for w in words]
    before = []
    for t in titles:
        tw = text_match._WORD.findall((t or "").lower())
        for i in range(1, len(tw) - len(words) + 1):
            if [text_match._stem(w) for w in tw[i:i + len(words)]] == stems:
                before.append(tw[i - 1])
                break
    if len(before) >= 2 and len(set(before)) == 1:
        w = before[0]
        if len(w) >= 3 and not w.isdigit() and w not in text_match.STOPWORDS:
            return complete_topic(f"{w} {' '.join(words)}", titles, _depth + 1)
    out = " ".join(words) if _depth else topic
    return out[:1].upper() + out[1:]


def natural_wording(topic: str, titles: list[str]) -> str:
    """Show the topic as the reference titles write it when they put a function word inside it ("tortilla patatas"
    -> "Tortilla de patatas", "receta pollo" -> "Receta de pollo"). The most common wording among the titles wins."""
    import re
    from collections import Counter

    from . import text_match
    words = topic.lower().split()
    if len(words) < 2:
        return topic
    found: Counter = Counter()
    for t in titles:
        tw = text_match._WORD.findall((t or "").lower())
        for i in range(len(tw)):
            j, k, out = i, 0, []
            while j < len(tw) and k < len(words):
                if text_match._stem(tw[j]) == text_match._stem(words[k]):
                    out.append(tw[j]); k += 1; j += 1
                elif k > 0 and tw[j] in JOINERS and len(out) < len(words) * 2:
                    out.append(tw[j]); j += 1
                else:
                    break
            if k == len(words) and len(out) > len(words):
                found[" ".join(out)] += 1
                break
    if not found:
        return topic
    best = found.most_common(1)[0][0]
    return best[:1].upper() + best[1:] if re.match(r"\w", best) else topic


def _from_blueprint(bp, seed: Seed, pref: str) -> Recommendation:
    import re
    ref_titles = [r.title for r in bp.references]
    topic = natural_wording(complete_topic(bp.topic, ref_titles), ref_titles)
    old = bp.topic.lower()

    def fix(text: str) -> str:   # use the completed wording in the rule-written lines too
        if topic.lower() == old or not text:
            return text
        return re.sub(r"(?<![\w])" + re.escape(old) + r"(?![\w])",
                      lambda m: topic if m.group(0)[:1].isupper() else topic.lower(), text, flags=re.IGNORECASE)
    return Recommendation(
        topic=topic, angle=fix(bp.angle), fit=bp.fit, why_chosen=_why(bp, pref, seed), evidence=list(bp.evidence),
        titles=[fix(t) for t in bp.title_ideas], hook=fix(bp.hook), thumbnail=fix(bp.thumbnail),
        keywords=list(bp.related_keywords),
        references=[{"title": r.title, "channel": r.channel, "url": r.url, "published": r.published,
                     "collected": r.collected, "fmt": r.fmt, "video_id": r.video_id} for r in bp.references],
        structure=list(bp.structure), production=list(bp.production), overlap=bp.overlap, partner=bp.partner,
        limitations=list(bp.limitations), next_action=bp.next_action, source_input=seed.raw,
        source_why=seed.why, audience_questions=list(bp.audience_interest), hypothesis=bp.audience_hypothesis)


def _blocked_topics(session: Session, group: ResearchGroup | None, gkey: str, ckey: str, day: str,
                    now: datetime) -> list[str]:
    """Topics that must not come back: recent picks (other days), dismissed ones, and saved video ideas."""
    since = (now - timedelta(days=REPEAT_DAYS)).strftime("%Y-%m-%d")
    out = [p.topic for p in session.scalars(select(DailyIdeaPick).where(
        DailyIdeaPick.group_key == gkey, DailyIdeaPick.channel_key == ckey,
        ((DailyIdeaPick.day >= since) & (DailyIdeaPick.day != day)) | (DailyIdeaPick.status == "dismissed")))]
    stmt = select(Opportunity.title)
    stmt = stmt.where(Opportunity.group_id == group.id) if group is not None else stmt.where(Opportunity.group_id.is_(None))
    out += [t for t in session.scalars(stmt) if t]
    return out


def generate(session: Session, settings, *, group: ResearchGroup | None, owned: Channel | None, profile: dict,
             count: int = DEFAULT_COUNT, now: datetime | None = None, rejected_out: list | None = None) -> list[Recommendation]:
    """Fresh candidates, best first, with repeats and near-repeats removed. Does not store anything."""
    from .idea_blueprint import build_ideas
    from .research_context import build_context
    now = now or utcnow()
    pref = profile.get("format") or "faceless"
    gkey, ckey, day = W.group_key(group), str(owned.id) if owned else "", local_day(settings, now)
    blocked = _blocked_topics(session, group, gkey, ckey, day, now)
    cands: list[tuple[tuple, Recommendation]] = []
    for seed in seeds_for(session, group, owned, profile):
        try:
            ctx = build_context(session, seed.raw, scope=group)
        except ValueError:
            continue
        rej: list = []
        for bp in build_ideas(session, ctx, limit=5, pref=profile.get("format") or None,
                              profile=profile, rejected=rej):
            cands.append((_strength(bp, pref, now), _from_blueprint(bp, seed, pref)))
        if rejected_out is not None:
            rejected_out.extend((seed.raw, r) for r in rej)
    cands.sort(key=lambda x: x[0], reverse=True)
    chosen: list[Recommendation] = []
    for _, rec in cands:
        if any(near_same(rec.topic, b) for b in blocked):
            continue
        if any(near_same(rec.topic, c.topic) for c in chosen):
            continue
        chosen.append(rec)
        if len(chosen) >= max(1, min(MAX_COUNT, count)):
            break
    # Each candidate was the first idea of its own research, so all would open with the same title pattern:
    # rewrite the rule-written lines by rank so the day's list doesn't read like one template.
    from .idea_blueprint import _suggestions
    for i, rec in enumerate(chosen):
        n_ch = len({r["channel"] for r in rec.references if r.get("channel")}) or 2
        rec.titles, _, rec.thumbnail = _suggestions(i, rec.topic, rec.partner, n_ch, pref)
        p = rec.topic[:1].lower() + rec.topic[1:]
        rec.hook = HOOKS[i % len(HOOKS)].format(p=p)
    return chosen


def _store(session: Session, recs: list[Recommendation], *, gkey: str, ckey: str, day: str) -> None:
    for i, r in enumerate(recs):
        key = _norm(r.topic)[:200]
        if session.scalar(select(DailyIdeaPick.id).where(DailyIdeaPick.day == day, DailyIdeaPick.group_key == gkey,
                                                         DailyIdeaPick.channel_key == ckey,
                                                         DailyIdeaPick.topic_key == key)):
            continue
        payload = asdict(r)
        payload.pop("pick_id", None)
        payload.pop("status", None)
        payload.pop("opportunity_id", None)
        session.add(DailyIdeaPick(day=day, group_key=gkey, channel_key=ckey, topic_key=key, topic=r.topic[:256],
                                  source_input=r.source_input[:300], rank=i, status="shown",
                                  payload_json=json.dumps(payload)))
    session.flush()


def _load(p: DailyIdeaPick) -> Recommendation:
    d = json.loads(p.payload_json or "{}")
    known = {f for f in Recommendation.__dataclass_fields__}
    rec = Recommendation(**{k: v for k, v in d.items() if k in known})
    rec.pick_id, rec.status, rec.opportunity_id = p.id, p.status, p.opportunity_id
    return rec


def todays(session: Session, settings, *, group: ResearchGroup | None, owned: Channel | None, profile: dict,
           count: int = DEFAULT_COUNT, now: datetime | None = None, regenerate: bool = False) -> list[Recommendation]:
    """Today's list for this group and channel: stored picks when there are any, else freshly made and stored.
    regenerate=True replaces today's shown (not saved, not dismissed) picks with new ones."""
    now = now or utcnow()
    gkey, ckey, day = W.group_key(group), str(owned.id) if owned else "", local_day(settings, now)
    stmt = select(DailyIdeaPick).where(DailyIdeaPick.day == day, DailyIdeaPick.group_key == gkey,
                                       DailyIdeaPick.channel_key == ckey)
    picks = list(session.scalars(stmt.order_by(DailyIdeaPick.rank, DailyIdeaPick.id)))
    if regenerate:
        for p in picks:
            if p.status == "shown":
                p.status = "dismissed"   # replaced today; won't be offered again for REPEAT_DAYS
        session.flush()
        picks = []
    if not any(p.status == "shown" for p in picks) and not any(p.status == "saved" for p in picks):
        fresh = generate(session, settings, group=group, owned=owned, profile=profile, count=count, now=now)
        _store(session, fresh, gkey=gkey, ckey=ckey, day=day)
        picks = list(session.scalars(stmt.order_by(DailyIdeaPick.rank, DailyIdeaPick.id)))
    return [_load(p) for p in picks if p.status != "dismissed"]


def get_pick(session: Session, pick_id: int, group: ResearchGroup | None) -> DailyIdeaPick:
    p = session.get(DailyIdeaPick, pick_id)
    if p is None or p.group_key != W.group_key(group):
        raise W.WatchError("That recommendation isn't in this research group.")
    return p


def dismiss(session: Session, pick: DailyIdeaPick) -> None:
    pick.status = "dismissed"


def save_as_idea(session: Session, pick: DailyIdeaPick, group: ResearchGroup | None) -> Opportunity:
    """Keep a recommendation as a video idea (Video ideas page), with its reference videos as evidence. Same checks
    as every other saved idea (intelligence.create_opportunity). Saving twice returns the first one."""
    from . import intelligence as I
    if pick.opportunity_id:
        o = session.get(Opportunity, pick.opportunity_id)
        if o is not None:
            return o
    rec = _load(pick)
    refs = [{"kind": "video", "ref": r["video_id"]} for r in rec.references if r.get("video_id")]
    if not refs:
        raise W.WatchError("This recommendation has no stored reference video, so it can't be saved as evidence.")
    o = I.create_opportunity(
        session, title=rec.topic, group=group.slug if group else None, evidence=refs,
        content_angle=rec.angle, content_gap=rec.overlap, hypothesis=rec.hypothesis or None,
        recommendation=rec.next_action, evidence_limitations=" ".join(rec.limitations) or None,
        competitor_coverage=rec.evidence[0] if rec.evidence else None, created_by="user")
    pick.status, pick.opportunity_id = "saved", o.id
    return o
