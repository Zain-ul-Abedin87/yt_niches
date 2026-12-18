"""Next-Level Ideas: an evidence pack for each idea, built from a research context, with no paid call.

Every idea has the 16 parts the owner asked for. The parts that rest on stored evidence (topic, niche,
fit, references, gap, angle, outline, research steps, limitations, next action) are filled here from
stored titles, tags, channels and audience questions. The full creative set (seven titles, three hooks,
three thumbnail concepts) is still written by Claude Sonnet on request (`titles`, `hooks`, `thumbnails` stay
empty here). Since 18 Dec 2026 each idea also carries rule-written starting points (`title_ideas`, `hook`,
`thumbnail`, `production`), shaped by the creator's format preference, rotating patterns per idea (audit F8
found one template flat) and labelled on the page as suggestions, never as data.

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

CREATIVE_PENDING = ("Starting points written by fixed rules from the phrase and angle above, not by AI and not "
                    "from data: rewrite them in your own words. Claude Sonnet can write fuller ones on the AI "
                    "Research Assistant page; Claude is off until you turn it on, so nothing is charged now.")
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
    fmt: str = "unknown"          # your own format call on that channel (formats.py); never guessed
    video_id: str = ""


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
    # Faceless-first additions (18 Dec 2026). Facts: related_keywords, overlap, faceless_refs.
    # Suggestions (rules, not data): title_ideas, hook, thumbnail, production.
    related_keywords: list[str] = field(default_factory=list)
    overlap: str = ""
    faceless_refs: int = 0
    title_ideas: list[str] = field(default_factory=list)
    hook: str = ""
    thumbnail: str = ""
    production: list[str] = field(default_factory=list)
    preference: str = "faceless"
    partner: str = ""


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


_PRODUCT = ("review", "best", "budget", "vs", "test", "unboxing", "worth", "cheap", "setup", "gear", "rifle",
            "phone", "watch", "camera", "laptop", "tool", "kit", "scope", "knife", "air", "crossbow")
_STORY = ("history", "story", "why", "how", "truth", "secret", "mistake", "rise", "fall", "banned", "never")


def _partner(ctx: ResearchContext, phrase: str, examples: list[Video]) -> str:
    seen = " ".join(v.title for v in examples)
    for q in ctx.queries:
        if q == phrase or set(text_match.terms(q)) & set(text_match.terms(phrase)):
            continue
        if not text_match.match_band(q, seen):
            return q
    return ""


def _production(pref: str, phrase: str) -> list[str]:
    """How to make it, by the creator's own format preference. A suggestion, not a finding."""
    words = set(phrase.lower().split())
    if pref == "on_camera":
        return ["Talk to camera for the opening and the verdict; cut to close-ups for every detail you mention."]
    if pref == "mixed":
        return ["Open on camera with the question, then switch to voiceover over B-roll and screen captures.",
                "Come back on camera for the verdict only."]
    out = []
    if words & set(_PRODUCT):
        out.append("Product close-ups and hands-only shots (your own footage or licensed), with a voiceover; "
                   "on-screen text for every spec or price you say.")
        out.append("Side-by-side split screen for any comparison; a simple table graphic for the numbers.")
    if words & set(_STORY):
        out.append("Narration over archival or licensed footage, maps and a timeline graphic.")
    out.append("Voiceover with B-roll you have the rights to; no presenter needed. Captions on.")
    out.append("Screen recordings or animated diagrams where a step is easier to show than to film.")
    return out[:3]


def _suggestions(i: int, phrase: str, partner: str, n_channels: int, pref: str) -> tuple[list[str], str, str]:
    """Rule-written starting points. Patterns rotate per idea so five ideas don't share one shape."""
    P = phrase[:1].upper() + phrase[1:]
    pt = partner or "what nobody tests"
    pools = [
        [f"{P}: {pt.capitalize()} Explained", f"I Checked {n_channels} Channels on {P}. Here's What They Skip",
         f"{P} Without the Hype"],
        [f"The {P} Question Nobody Answers", f"{P} vs {pt.capitalize()}: The Honest Comparison",
         f"Before You Pick a {P}, Watch This"],
        [f"{P}: 5 Things the Reviews Leave Out", f"What {P} Gets Wrong About {pt.capitalize()}",
         f"{P}, Tested the Boring Way"],
    ]
    titles = pools[i % len(pools)]
    hook = (f"Most videos on {phrase} show the same thing. In the next minute, here's the part they skip"
            + (f": {partner}." if partner else "."))
    if pref in ("faceless", "all"):
        thumb = (f"No face: the subject of '{phrase}' large on a plain background, 2-3 words of text "
                 f"({(partner or 'the catch').upper()[:24]}), one arrow or circle on the detail that matters.")
    else:
        thumb = f"Your reaction next to the subject of '{phrase}', 2-3 words of text, one clear focal point."
    return titles, hook, thumb


def _related_keywords(ctx: ResearchContext, phrase: str) -> list[str]:
    mine = set(text_match.terms(phrase))
    out = []
    for p in ctx.phrases:
        if p.phrase != phrase and set(text_match.terms(p.phrase)) & mine and p.phrase not in out:
            out.append(p.phrase)
    for q in ctx.queries:
        if q != phrase and q not in out and set(text_match.terms(q)) & mine:
            out.append(q)
    return out[:6]


def build_ideas(session: Session, ctx: ResearchContext, *, limit: int = 5,
                pref: str | None = None) -> list[IdeaBlueprint]:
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
    from . import formats as F
    pref = pref or F.preference(session)
    fmts = F.formats_of(session, {v.channel_id for s in sources for v in s[3]})

    ideas: list[IdeaBlueprint] = []
    for idx, (phrase, n_videos, n_channels, examples, related, kind) in enumerate(sources[:limit]):
        refs = [Reference(v.title, ch_titles.get(v.channel_id, ""), _url(v), _day(v.published_at),
                          _day(v.last_updated_at), F.format_of(fmts.get(v.channel_id)), v.youtube_video_id)
                for v in examples]
        if pref == "faceless":  # your confirmed faceless channels first; the others stay
            refs.sort(key=lambda r: r.fmt != "faceless")
        faceless_refs = len({r.channel for r in refs if r.fmt == "faceless"})
        qs = []
        for vq in questions_for_videos(session, [v.youtube_video_id for v in examples]):
            qs += [q.text for q in vq.questions]
        relevant = [q for q in qs if text_match.match_band(phrase, q)] or qs
        evidence = [f"{n_videos} stored videos from {n_channels} other channels use the words \"{phrase}\"."]
        if relevant:
            evidence.append(f"{len(relevant)} stored viewer question(s) on those videos, shown word for word.")
        if faceless_refs:
            evidence.append(f"{faceless_refs} of the reference channels below are ones you marked faceless.")
        elif pref == "faceless" and refs:
            evidence.append("None of the reference channels is marked faceless yet (formats are your own calls).")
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
        if refs:
            nxt = (f"Watch the {len(refs)} reference video{'s' if len(refs) != 1 else ''}, rewrite one title in "
                   "your own words, then save this as a video idea (button below) so it is kept with its evidence.")
        else:
            nxt = "Run or add a saved search for these words first; there is no stored reference video yet."
        if kind != "opportunity":
            nxt += " Add your channel to compare against your own uploads."
        partner = _partner(ctx, phrase, examples)
        titles, hook, thumb = _suggestions(idx, phrase, partner, n_channels, pref)
        ideas.append(IdeaBlueprint(
            topic=phrase[:1].upper() + phrase[1:], niche=niche, subniche=phrase, fit=fit,
            audience_hypothesis=hypothesis, audience_interest=relevant[:5], evidence=evidence,
            references=refs, gap=gap, angle=_angle(ctx, phrase, examples),
            structure=_structure(phrase, examples), research_needed=research, limitations=limits,
            next_action=nxt, source=kind, related_keywords=_related_keywords(ctx, phrase), overlap=gap,
            faceless_refs=faceless_refs, title_ideas=titles, hook=hook, thumbnail=thumb,
            production=_production(pref, phrase), preference=pref, partner=partner))
    return ideas
