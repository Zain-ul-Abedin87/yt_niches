"""Next-Level Ideas: an evidence pack for each idea, built from a research context, with no paid call.

Every idea has the 16 parts the owner asked for. The parts that rest on stored evidence (topic, niche,
fit, references, gap, angle, outline, research steps, limitations, next action) are filled here from
stored titles, tags, channels and audience questions. The three creative parts (seven titles, three
hooks, three thumbnail concepts) are left for Claude Sonnet: writing them from a template gave flat,
repeated titles (audit finding F8), so the page says plainly that they are written on request and that
Claude is off until the owner turns it on.

Nothing here scores, predicts or labels a video as viral; counts are counts of stored items. The
audience hypothesis is marked as a hypothesis. Nothing is written to the database.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Channel, Video
from . import text_match
from .audience import questions_for_videos
from .research_context import ResearchContext

CREATIVE_PENDING = ("Written by Claude Sonnet when you ask for it on the AI Research Assistant page. "
                    "Claude is off until you turn it on, so nothing is written or charged now.")
BASE_LIMITS = (
    "Counts are videos and channels stored in this app, not YouTube search volume or demand.",
    "No match in your uploads doesn't prove you never covered this; a title can use other words.",
    "Stored data may be up to 30 days old; check the reference videos on YouTube before you film.",
)


@dataclass
class Reference:
    title: str
    channel: str
    url: str
    published: str
    collected: str


@dataclass
class IdeaBlueprint:
    topic: str                                   # 1
    niche: str                                   # 2 (niche)
    subniche: str                                # 2 (sub-niche)
    fit: str                                     # 3
    audience_hypothesis: str                     # 4
    audience_interest: list[str]                 # 5 (stored questions, word for word)
    evidence: list[str]                          # 6
    references: list[Reference]                  # 7
    gap: str                                     # 8
    angle: str                                   # 9
    titles: list[str] = field(default_factory=list)          # 10 (Claude only)
    hooks: list[str] = field(default_factory=list)           # 11 (Claude only)
    thumbnails: list[str] = field(default_factory=list)      # 12 (Claude only)
    structure: list[str] = field(default_factory=list)       # 13
    research_needed: list[str] = field(default_factory=list) # 14
    limitations: list[str] = field(default_factory=list)     # 15
    next_action: str = ""                                    # 16
    creative_note: str = CREATIVE_PENDING
    source: str = ""                                         # opportunity | phrase


def _url(v: Video) -> str:
    return f"https://www.youtube.com/watch?v={v.youtube_video_id}"


def _day(d) -> str:
    return d.strftime("%Y-%m-%d") if d else "unknown"


def _angle(ctx: ResearchContext, phrase: str, examples: list[Video]) -> str:
    """Pair the shared phrase with a recurring phrase of the seed that the reference titles don't use."""
    seen = " ".join(v.title for v in examples)
    for q in ctx.queries:
        if q == phrase or set(text_match.terms(q)) & set(text_match.terms(phrase)):
            continue
        if not text_match.match_band(q, seen):
            return (f"Join \"{phrase}\" with \"{q}\", which your input keeps returning to and none of the "
                    f"reference titles mention.")
    return (f"The reference titles already cover \"{phrase}\" head on; choose a side they skip, such as a "
            "test you run yourself or a mistake you made.")


def _structure(phrase: str, examples: list[Video]) -> list[str]:
    out = [f"Open on the question viewers have about {phrase}, in one line."]
    if examples:
        out.append("Say in a sentence what the reference videos already show, so yours adds something new.")
    out += ["Show your own angle with what you tested, measured or own.",
            "Answer the stored audience questions, if any, by name of the question.",
            "Close with the one thing to try next, and link a related upload of yours."]
    return out


def build_ideas(session: Session, ctx: ResearchContext, *, limit: int = 5) -> list[IdeaBlueprint]:
    """Ideas from the context's content opportunities, or from its shared phrases when no channel of
    the owner's is part of the context. Returns [] when the context found nothing to build on."""
    sources: list[tuple[str, int, int, list[Video], list, str]] = []
    for o in ctx.opportunities:
        sources.append((o.phrase, o.other_videos, o.other_channels, o.examples, o.related_own, "opportunity"))
    if not sources:
        for p in ctx.phrases:
            if len(p.phrase.split()) < 2:
                continue
            sources.append((p.phrase, p.videos, p.channels, ctx.phrase_examples.get(p.phrase, []), [], "phrase"))
    if not sources:
        return []
    niche = ctx.niches[0].name if ctx.niches else "Not confirmed yet"
    niche_src = ctx.niches[0].source_label if ctx.niches else ""
    owned_titles = [c.channel.title for c in ctx.own_channels]
    if ctx.role == "owned" and ctx.seed_channel is not None:
        owned_titles.insert(0, ctx.seed_channel.title)
    ch_titles = {c.id: c.title for c in session.scalars(
        select(Channel).where(Channel.id.in_({v.channel_id for s in sources for v in s[3]} or {-1})))}

    ideas: list[IdeaBlueprint] = []
    for phrase, n_videos, n_channels, examples, related, kind in sources[:limit]:
        refs = [Reference(v.title, ch_titles.get(v.channel_id, ""), _url(v), _day(v.published_at),
                          _day(v.last_updated_at))
                for v in examples]
        qs = []
        for vq in questions_for_videos(session, [v.youtube_video_id for v in examples]):
            qs += [q.text for q in vq.questions]
        relevant = [q for q in qs if text_match.match_band(phrase, q)] or qs
        evidence = [f"{n_videos} stored videos from {n_channels} other channels use the words \"{phrase}\"."]
        if relevant:
            evidence.append(f"{len(relevant)} stored viewer question(s) on those videos, shown word for word.")
        if kind == "opportunity":
            gap = ("Similar wording in your uploads: " + "; ".join(f"\"{v.title}\" ({b})" for v, b in related[:3])
                   + ". Check whether it already covers this.") if related else \
                  "No match found in your uploads for these words (see limitations)."
        else:
            gap = ("Not compared with your uploads: none of your stored channels is part of this research. "
                   "Add your channel to see what you already cover.")
        if owned_titles:
            fit = (f"Your channel {owned_titles[0]} sits in this group, and {n_channels} other channels "
                   f"there use these words.")
        else:
            fit = f"It matches what you typed (\"{ctx.input.text or ctx.input.raw}\")."
        ch_names = sorted({r.channel for r in refs if r.channel})
        hypothesis = ("Hypothesis, not measured: people who watch " + ", ".join(ch_names[:3])
                      if ch_names else f"Hypothesis, not measured: people searching for {phrase}")
        research = ["Watch the reference videos and note what each one leaves out."]
        if not relevant:
            research.append("Collect viewer comments on the reference videos (1 quota unit per page, only "
                            "when you press it) to see what people ask.")
        research.append("Check YouTube search for the topic yourself before filming; this app has no "
                        "search-volume data.")
        limits = list(BASE_LIMITS)
        if niche_src == "Suggestion from shared wording":
            limits.append("The niche is a suggestion from shared wording; confirm or change it.")
        if len(examples) < 2:
            limits.append("Only one stored reference video; the evidence is thin.")
        nxt = ("Pick a working title on the AI Research Assistant page, or write your own."
               if kind == "opportunity" else "Add your channel, then reopen this research to compare.")
        ideas.append(IdeaBlueprint(
            topic=phrase[:1].upper() + phrase[1:], niche=niche, subniche=phrase, fit=fit,
            audience_hypothesis=hypothesis, audience_interest=relevant[:5], evidence=evidence,
            references=refs, gap=gap, angle=_angle(ctx, phrase, examples),
            structure=_structure(phrase, examples), research_needed=research, limitations=limits,
            next_action=nxt, source=kind))
    return ideas
