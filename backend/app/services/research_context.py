"""Start research from one input.

The owner (or a new creator) types one thing: a channel URL or @handle, a video URL, a video title,
a keyword, a niche description or a plain request ("find ideas for budget phone reviews"). This
module turns it into a research context that every page can use:

* what the input is, and the channel or video it points to when that is already stored;
* the words and phrases that describe it (from the input itself and, for a stored channel or
  video, from its own stored titles, tags and description);
* niche and sub-niche *suggestions*, each labelled with where it came from (what the user typed,
  a label the user set, YouTube's own metadata, or a suggestion from shared wording), which the
  user confirms; nothing here classifies a channel on its own;
* stored channels and videos whose wording matches, owned channels kept apart from the others and
  research groups kept separate;
* phrases other stored videos use (counts of stored videos and channels, never search volume);
* topics other channels cover where none of the owner's uploads use those words (a lead to check,
  not proof of a gap);
* the live lookups that would add more, each with its quota cost. Nothing here calls the API.

Everything is computed at query time from stored data with the lexical backend (services/semantic.py):
nothing is saved, no embeddings, no scores. The order of lists is a sort for display only.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..collectors.youtube_url import RefKind, UnsupportedUrlError, parse_youtube_reference
from ..models import Channel, ChannelGroupLink, ChannelLabel, DiscoveryEvent, DiscoveryQuery, ResearchGroup, Video
from . import text_match
from .semantic import get_backend

MAX_INPUT = 300
VIDEO_SCAN = 6000          # newest stored videos compared per request
CHANNEL_SCAN = 3000
TITLES_PER_CHANNEL = 25

# Leading words of a plain request; dropped before matching ("find me channels about X" -> "X").
_REQUEST_LEAD = re.compile(
    r"^\s*(please\s+)?(can you\s+|could you\s+)?(help me\s+)?(find|show|give|suggest|get|research|look for|"
    r"search for|i want|i need|ideas? for|what are|what is|which)\b(\s+me)?(\s+(some|the|a|an|good|best|new))?"
    r"(\s+(youtube\s+)?(channels?|videos?|ideas?|topics?|keywords?|niches?))?(\s+(about|on|for|in|like|of))?\s*",
    re.IGNORECASE)
_DESCRIPTION_HINT = re.compile(r"\b(my channel|channel about|niche|i make|i upload|we make|content about)\b",
                               re.IGNORECASE)

_DESCRIPTION_LEAD = re.compile(
    r"^\s*(my|our)\s+(youtube\s+)?channel\s+(is\s+)?(about|on|covers|is)\s+|^\s*(i|we)\s+(make|upload|post)\s+"
    r"(videos?\s+)?(about|on)?\s*", re.IGNORECASE)

KIND_LABELS = {
    "channel": "Channel link or @handle",
    "video": "Video link",
    "keyword": "Keyword",
    "title": "Video title",
    "description": "Niche description",
    "request": "Request",
}

# Live lookups the page can offer. Costs are the YouTube Data API's published unit costs.
LOOKUP_COSTS = {
    "channel": ("Look up this channel on YouTube (channels.list)", 1),
    "video": ("Look up this video and its channel (videos.list + channels.list)", 2),
    "custom_url": ("Try this /c/ name as a handle (channels.list)", 1),
    # 1 unit from the separate search allowance (100 searches a day), as the quota tracker counts it.
    "search": ("Search YouTube for this phrase (search.list)", 1),
}


@dataclass
class ResearchInput:
    raw: str
    kind: str
    ref_kind: str | None = None
    ref_value: str | None = None
    text: str = ""            # the words used for matching

    @property
    def label(self) -> str:
        return KIND_LABELS[self.kind]


def classify_input(raw: str) -> ResearchInput:
    """What kind of input this is. Never calls the API."""
    text = (raw or "").strip()[:MAX_INPUT]
    if not text:
        raise ValueError("Type a channel link, video link, title, keyword or niche.")
    looks_like_ref = text.startswith("@") or "youtu" in text.lower() or text.startswith("UC")
    if looks_like_ref:
        try:
            ref = parse_youtube_reference(text)
        except UnsupportedUrlError:
            ref = None
        if ref is not None:
            if ref.kind is RefKind.VIDEO_ID:
                return ResearchInput(text, "video", ref.kind.value, ref.value, "")
            return ResearchInput(text, "channel", ref.kind.value, ref.value, "")
    m = _REQUEST_LEAD.match(text)
    if m and m.end() > 0 and m.group(4):
        rest = text[m.end():].strip(" ?.!") or text
        return ResearchInput(text, "request", text=rest)
    if _DESCRIPTION_HINT.search(text):
        return ResearchInput(text, "description", text=_DESCRIPTION_LEAD.sub("", text).strip(" .") or text)
    n = len(text.split())
    if n <= 4:
        return ResearchInput(text, "keyword", text=text)
    if n <= 16:
        return ResearchInput(text, "title", text=text)
    return ResearchInput(text, "description", text=text)


@dataclass
class NicheSuggestion:
    name: str
    source: str        # user_provided | user_label | youtube_metadata | shared_wording
    detail: str
    group_id: int | None = None
    group_slug: str | None = None

    @property
    def source_label(self) -> str:
        return {"user_provided": "You typed this", "user_label": "A label you set",
                "youtube_metadata": "From YouTube's own data",
                "shared_wording": "Suggestion from shared wording"}[self.source]


@dataclass
class PhraseRow:
    phrase: str
    videos: int
    channels: int
    own_uploads: int


@dataclass
class ChannelRow:
    channel: Channel
    band: str
    hits: tuple[str, ...]
    groups: list[str]
    off_topic: bool
    role: str | None = None   # your own feedback: its role in the group you're viewing (competitor, reference ...)


@dataclass
class VideoRow:
    video: Video
    band: str
    hits: tuple[str, ...]
    owned: bool


@dataclass
class OpportunityRow:
    phrase: str
    other_videos: int
    other_channels: int
    examples: list[Video]
    related_own: list[tuple[Video, str]]

    @property
    def status(self) -> str:
        return "similar wording in your uploads" if self.related_own else "no match found in your uploads"


@dataclass
class Lookup:
    action: str
    units: int
    target: str


@dataclass
class ResearchContext:
    input: ResearchInput
    seed_channel: Channel | None = None
    seed_video: Video | None = None
    role: str = "research"               # owned | reference | research
    seed_text: str = ""
    terms: list[str] = field(default_factory=list)
    query: str = ""
    queries: list[str] = field(default_factory=list)   # what results are matched against
    group: ResearchGroup | None = None   # the group the results are kept inside
    group_source: str = ""               # why that group
    niches: list[NicheSuggestion] = field(default_factory=list)
    subniches: list[str] = field(default_factory=list)
    own_channels: list[ChannelRow] = field(default_factory=list)
    channels: list[ChannelRow] = field(default_factory=list)
    videos: list[VideoRow] = field(default_factory=list)
    phrases: list[PhraseRow] = field(default_factory=list)
    saved_searches: list[DiscoveryQuery] = field(default_factory=list)
    opportunities: list[OpportunityRow] = field(default_factory=list)
    lookups: list[Lookup] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    backend: str = "lexical"
    allowed_channel_ids: set[int] = field(default_factory=set)   # channels inside the group boundary
    unclaimed_left_out: int = 0   # channels in no group, left out of group research for a loose match
    owned_ids: set[int] = field(default_factory=set)
    # Channels you marked "not relevant": left out of channels, videos, phrases, Video Lab and ideas,
    # listed here (only those that match the input) so you can undo it.
    hidden_not_relevant: list[ChannelRow] = field(default_factory=list)
    phrase_examples: dict[str, list[Video]] = field(default_factory=dict)   # up to 3 stored videos per phrase

    @property
    def found_anything(self) -> bool:
        return bool(self.channels or self.videos or self.own_channels)


# --------------------------------------------------------------------------- helpers

def _tags(tags_json: str | None) -> str:
    try:
        return " ".join(json.loads(tags_json)) if tags_json else ""
    except (ValueError, TypeError):
        return ""


def _find_stored_channel(session: Session, inp: ResearchInput) -> Channel | None:
    v = inp.ref_value or ""
    if inp.ref_kind == RefKind.CHANNEL_ID.value:
        return session.scalar(select(Channel).where(Channel.youtube_channel_id == v))
    if inp.ref_kind in (RefKind.HANDLE.value, RefKind.CUSTOM_URL.value, RefKind.LEGACY_USERNAME.value):
        h = v.lstrip("@").lower()
        return session.scalar(select(Channel).where(or_(
            func.lower(Channel.handle) == "@" + h, func.lower(Channel.handle) == h)))
    return None


def _groups_of(session: Session, channel_ids) -> dict[int, list[int]]:
    out: dict[int, list[int]] = defaultdict(list)
    ids = list(channel_ids)
    if ids:
        for cid, gid in session.execute(select(ChannelGroupLink.channel_id, ChannelGroupLink.group_id)
                                        .where(ChannelGroupLink.channel_id.in_(ids))):
            out[cid].append(gid)
        # A channel with no group link yet belongs to the groups whose searches found it, so a channel
        # discovered by a technology search never shows up in firearms research (and the other way round).
        unlinked = [c for c in ids if c not in out]
        if unlinked:
            for cid, gid in session.execute(select(DiscoveryEvent.channel_id, DiscoveryEvent.group_id)
                                            .where(DiscoveryEvent.channel_id.in_(unlinked),
                                                   DiscoveryEvent.group_id.is_not(None)).distinct()):
                out[cid].append(gid)
    return out


# Title segment breaks: a phrase never runs across ":", "|", " - ", brackets, "!", "?" or a hashtag, so
# "Survival Skills: SMART idea" gives "survival skills" and "smart idea", never "skills smart idea".
_SEGMENT = re.compile(r"#\S+|[:|!?()\[\]{}\u2013\u2014\u2022\u00b7/\\\"\u201c\u201d]|\s[-\u2010-\u2015]\s|,\s|\.\s")


def _phrases(title: str) -> set[str]:
    """1- to 3-word phrases of meaningful words, in title order, inside one title segment."""
    out = set()
    for seg in _SEGMENT.split(title or ""):
        ws = text_match.terms(seg)
        for n in (1, 2, 3):
            for i in range(len(ws) - n + 1):
                chunk = ws[i:i + n]
                if n == 1 and (len(chunk[0]) < 4 or chunk[0].isdigit()):
                    continue
                out.add(" ".join(chunk))
    return out


def _inside(short: list[str], long: list[str]) -> bool:
    n = len(short)
    return any(long[i:i + n] == short for i in range(len(long) - n + 1))


def drop_subsumed(rows, query_terms=frozenset()):
    """W-06: drop a phrase that is only a cut-down copy of a longer stored phrase with exactly the same evidence
    ("pcp air" when "pcp air rifle" has the same videos and channels). Shorter phrases with MORE evidence stay:
    they are a real, broader keyword, not a fragment."""
    out = []
    for r in rows:
        words = r.phrase.split()
        # a longer phrase that only adds the words you typed ("smartwatch batteries tested" for "smartwatch")
        # does not make "batteries tested" a fragment: it is the keyword the input leads to.
        if any(len(q.phrase.split()) > len(words) and (q.videos, q.channels) == (r.videos, r.channels)
               and _inside(words, q.phrase.split())
               and not set(q.phrase.split()) - set(words) <= set(query_terms) for q in rows):
            continue
        out.append(r)
    return out


def _seed_from_channel(session: Session, ch: Channel) -> str:
    titles = session.execute(select(Video.title, Video.tags).where(Video.channel_id == ch.id)
                             .order_by(Video.published_at.desc()).limit(50)).all()
    parts = [ch.title or "", (ch.description or "")[:600]]
    parts += [f"{t} {_tags(tg)}" for t, tg in titles]
    return "\n".join(parts)


def _seed_phrases(text: str, limit: int = 10) -> list[str]:
    """Two- and three-word phrases that recur in the seed's lines (a channel's own titles)."""
    counts: Counter = Counter()
    for ln in (x for x in text.splitlines() if x.strip()):
        counts.update(p for p in _phrases(ln) if len(p.split()) >= 2)
    picked: list[str] = []
    for p, n in counts.most_common(60):
        if n < 2:
            break
        if any(p in q or q in p for q in picked):
            continue
        picked.append(p)
        if len(picked) >= limit:
            break
    return picked


def _top_terms(text: str, limit: int = 8) -> list[str]:
    """Words that recur in the seed text (or all its words when it is short)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    counts: Counter = Counter()
    for ln in lines:
        counts.update(w for w in text_match.terms(ln) if not w.isdigit() and len(w) >= 3)
    need = 2 if len(lines) >= 6 else 1
    return [w for w, n in counts.most_common(40) if n >= need][:limit]


# --------------------------------------------------------------------------- build

def _rank(backend, ctx: ResearchContext, docs, limit: int):
    if len(ctx.queries) == 1:
        return backend.rank(ctx.queries[0], docs, limit=limit)
    return backend.rank_any(ctx.queries, docs, limit=limit)


def build_context(session: Session, raw: str, *, scope: ResearchGroup | None = None,
                  limit: int = 15) -> ResearchContext:
    """Everything the research pages need for one input, from stored data only."""
    from . import groups as G
    from .relevance import CATEGORY_NAMES, group_vocab_counts
    from .topics import own_uploads_matching, own_uploads_related

    backend = get_backend()
    inp = classify_input(raw)
    ctx = ResearchContext(input=inp, backend=backend.name)
    all_groups = {g.id: g for g in G.list_groups(session)}

    # 1. What the input points to, when it is already stored.
    if inp.kind == "channel":
        ch = _find_stored_channel(session, inp)
        if ch is None:
            key = "custom_url" if inp.ref_kind == RefKind.CUSTOM_URL.value else "channel"
            action, units = LOOKUP_COSTS[key]
            ctx.lookups.append(Lookup(action, units, inp.raw))
            ctx.notes.append("This channel isn't stored yet, so there is nothing to compare. "
                             "Looking it up uses YouTube quota and runs only when you press the button.")
            return ctx
        ctx.seed_channel = ch
        ctx.seed_text = _seed_from_channel(session, ch)
        if not session.scalar(select(Video.id).where(Video.channel_id == ch.id).limit(1)):
            ctx.notes.append(f"No uploads of {ch.title} are stored yet (a new channel, or one not collected), so this "
                             "research uses its name and description only. Open the channel page to collect its "
                             "uploads; the cost is shown first.")
    elif inp.kind == "video":
        v = session.scalar(select(Video).where(Video.youtube_video_id == inp.ref_value))
        if v is None:
            action, units = LOOKUP_COSTS["video"]
            ctx.lookups.append(Lookup(action, units, inp.raw))
            ctx.notes.append("This video isn't stored yet. Looking it up uses YouTube quota and runs only "
                             "when you press the button.")
            return ctx
        ctx.seed_video = v
        ctx.seed_channel = v.channel
        ctx.seed_text = f"{v.title}\n{_tags(v.tags)}"
    else:
        ctx.seed_text = inp.text

    # 2. Words that describe it. A short typed input is used as typed; a stored channel's own
    #    titles give its recurring words.
    if inp.kind in ("keyword", "title", "description", "request"):
        ctx.terms = text_match.terms(inp.text)[:10]
    else:
        ctx.terms = _top_terms(ctx.seed_text)
        if inp.kind == "channel" and ctx.seed_channel is not None:
            # The channel's own name is a brand, not a topic: keep a name word only when its uploads use it too.
            name = set(text_match.terms(ctx.seed_channel.title))
            uploads = {w for ln in ctx.seed_text.splitlines()[2:] for w in text_match.terms(ln)}
            topical = [w for w in ctx.terms if w not in name or w in uploads]
            ctx.terms = topical or ctx.terms
    ctx.query = " ".join(ctx.terms[:6])
    if inp.kind in ("channel", "video"):
        # A channel covers several topics: match each recurring phrase and its most frequent words.
        ctx.queries = _seed_phrases(ctx.seed_text) + ctx.terms[:4]
        if inp.kind == "video":
            ctx.queries = [inp.text or ctx.seed_video.title] + ctx.queries
    else:
        ctx.queries = [ctx.query]
    if not ctx.terms:
        ctx.notes.append("The input has no words to match on (only common words or numbers).")
        return ctx

    # 3. Which research group the results stay inside.
    seed = ctx.seed_channel
    if seed is not None:
        if seed.is_owned:
            ctx.role = "owned"
        elif (seed.classification and seed.classification != "unclassified") or session.scalar(
                select(ChannelGroupLink.id).where(ChannelGroupLink.channel_id == seed.id,
                                                  ChannelGroupLink.role.in_(("competitor", "reference")))):
            ctx.role = "reference"
    seed_groups = _groups_of(session, [seed.id])[seed.id] if seed is not None else []
    if scope is not None:
        ctx.group, ctx.group_source = scope, "the group you are viewing"
    elif len(seed_groups) == 1:
        ctx.group, ctx.group_source = all_groups.get(seed_groups[0]), "the group this channel is linked to"

    # 4. Niche suggestions, each with its source.
    if inp.kind in ("keyword", "description", "request"):
        ctx.niches.append(NicheSuggestion(inp.text, "user_provided", "Used as typed."))
    if seed is not None:
        for label in (seed.niche_label, seed.candidate_niche):
            if label:
                ctx.niches.append(NicheSuggestion(label, "user_label", f"Set on {seed.title}."))
    cats = Counter()
    if seed is not None:
        cats.update(c for (c,) in session.execute(select(Video.category_id).where(Video.channel_id == seed.id))
                    if c)
    if cats:
        cid, n = cats.most_common(1)[0]
        ctx.niches.append(NicheSuggestion(CATEGORY_NAMES.get(cid, cid), "youtube_metadata",
                                          f"YouTube category on {n} of this channel's stored uploads."))
    tset = set(ctx.terms)
    for gid, vocab in group_vocab_counts(session).items():
        shared = sorted((w for w in vocab if w in tset), key=lambda w: -vocab[w])
        # W-08: one shared word with ANOTHER group than the one you are researching in ("gadget" on a
        # Technology input) is not enough to suggest that group's niche.
        if ctx.group is not None and gid != ctx.group.id and len(shared) < 2:
            continue
        if shared and gid in all_groups:
            g = all_groups[gid]
            ctx.niches.append(NicheSuggestion(
                g.name, "shared_wording",
                f"Your own {g.name} uploads use {len(shared)} of these words ({', '.join(shared[:5])}). "
                "Confirm before treating it as this niche.", group_id=gid, group_slug=g.slug))

    # 5. Matching stored channels (owned kept apart).
    other_group_ids = ({gid for gid in all_groups if gid != ctx.group.id} if ctx.group is not None else set())
    # Every stored channel except ones you ignored. is_enabled only means "collect it every day": channels
    # your saved searches found are stored with it off, and they are most of what research has to work with.
    chans = session.scalars(select(Channel).where(Channel.tracking_status != "ignored")
                            .order_by(Channel.id.desc()).limit(CHANNEL_SCAN)).all()
    chan_groups = _groups_of(session, [c.id for c in chans])
    titles_by_ch: dict[int, list[str]] = defaultdict(list)
    for cid, t in session.execute(select(Video.channel_id, Video.title)
                                  .where(Video.channel_id.in_([c.id for c in chans]))
                                  .order_by(Video.published_at.desc())):
        if len(titles_by_ch[cid]) < TITLES_PER_CHANNEL:
            titles_by_ch[cid].append(t or "")
    off = set(session.scalars(select(ChannelLabel.channel_id).where(ChannelLabel.label == "likely_off_topic")))
    # Your own feedback (user-provided, never a classification of ours): "not relevant" takes a channel out
    # of every result below; a role in the group you are viewing is shown on its row.
    not_relevant = set(session.scalars(select(ChannelLabel.channel_id).where(ChannelLabel.label == "not_relevant")))
    roles = ({cid: role for cid, role in session.execute(
        select(ChannelGroupLink.channel_id, ChannelGroupLink.role).where(ChannelGroupLink.group_id == ctx.group.id))}
        if ctx.group is not None else {})
    docs, hidden_docs = [], []
    for c in chans:
        if seed is not None and c.id == seed.id:
            continue
        gids = chan_groups.get(c.id, [])
        if ctx.group is not None and gids and not (ctx.group.id in gids) and set(gids) <= other_group_ids:
            continue  # belongs only to another research group: keep groups separate
        doc = (c, f"{c.title}\n{(c.description or '')[:400]}\n" + "\n".join(titles_by_ch[c.id]))
        (hidden_docs if c.id in not_relevant and not c.is_owned else docs).append(doc)
    # Inside a research group, a channel no group has claimed (found by a search filed under no group) counts
    # only when it matches the input closely (more than one shared word). Without this, a group-less travel
    # search leaked "budget travel" ideas into Technology research for "budget phone" (Phase 2 live test).
    if ctx.group is not None:
        loose = [d for d in docs if not chan_groups.get(d[0].id) and not d[0].is_owned]
        if loose:
            ranked = _rank(backend, ctx, loose, len(loose))
            close = {m.key.id for m in ranked if m.band == "close"}
            dropped = sum(1 for m in ranked if m.band != "close")   # matched, but loosely
            docs = [d for d in docs if chan_groups.get(d[0].id) or d[0].is_owned or d[0].id in close]
            if dropped:
                ctx.unclaimed_left_out = dropped
                ctx.notes.append(f"{dropped} stored channel{'s' if dropped != 1 else ''} that no research group has "
                                 f"claimed share only a word with this input, so {'they are' if dropped != 1 else 'it is'} "
                                 f"left out of {ctx.group.name}. Switch to All research to see "
                                 f"{'them' if dropped != 1 else 'it'}.")

    def _row(m) -> ChannelRow:
        c = m.key
        return ChannelRow(c, m.band, m.hits, [all_groups[g].name for g in chan_groups.get(c.id, []) if g in all_groups],
                          c.id in off, roles.get(c.id))

    for m in _rank(backend, ctx, docs, 200):
        (ctx.own_channels if m.key.is_owned else ctx.channels).append(_row(m))
    ctx.hidden_not_relevant = [_row(m) for m in _rank(backend, ctx, hidden_docs, 50)]
    ctx.channels.sort(key=lambda r: (r.off_topic, r.band != "close", -len(r.hits)))
    ctx.channels = ctx.channels[:limit]
    ctx.own_channels = ctx.own_channels[:limit]

    # 6. Matching stored videos.
    allowed = {c.id for c, _ in docs} | ({seed.id} if seed is not None else set())
    ctx.allowed_channel_ids = allowed
    vrows = session.execute(select(Video).order_by(Video.published_at.desc()).limit(VIDEO_SCAN)).scalars().all()
    vdocs = [(v, f"{v.title} {_tags(v.tags)}") for v in vrows
             if v.channel_id in allowed and (ctx.seed_video is None or v.id != ctx.seed_video.id)]
    vmatches = _rank(backend, ctx, vdocs, 400)
    owned_ids = {c.id for c in chans if c.is_owned}
    ctx.owned_ids = owned_ids
    ctx.videos = [VideoRow(m.key, m.band, m.hits, m.key.channel_id in owned_ids) for m in vmatches[:limit * 2]]

    # 7. Phrases other stored videos use, and sub-niche suggestions from them.
    ph_videos: Counter = Counter()
    ph_channels: dict[str, set[int]] = defaultdict(set)
    ph_own: Counter = Counter()
    ph_examples: dict[str, list[Video]] = defaultdict(list)
    for m in vmatches:
        v = m.key
        for p in _phrases(v.title or ""):
            if v.channel_id in owned_ids:
                ph_own[p] += 1
                continue
            ph_videos[p] += 1
            ph_channels[p].add(v.channel_id)
            if len(ph_examples[p]) < 3:
                ph_examples[p].append(v)
    query_set = set(ctx.terms)
    rows = [PhraseRow(p, n, len(ph_channels[p]), ph_own[p]) for p, n in ph_videos.items()
            if len(ph_channels[p]) >= 2 and not set(p.split()) <= query_set | {""}]
    rows.sort(key=lambda r: (-r.channels, -r.videos, -len(r.phrase.split())))
    rows = drop_subsumed(rows, query_set)
    # Phrases are matched on word stems; show them in a real title's wording ("accessories", not "accessori").
    from .keyword_suggestions import display_form, is_generic
    shown = {r.phrase: display_form(r.phrase, [v.title or "" for v in ph_examples[r.phrase]]) for r in rows[:limit * 2]}
    ph_examples = {shown.get(p, p): v for p, v in ph_examples.items()}
    rows = [PhraseRow(shown.get(r.phrase, r.phrase), r.videos, r.channels, r.own_uploads) for r in rows
            if not is_generic(shown.get(r.phrase, r.phrase))]
    ctx.phrases = rows[:limit]
    ctx.phrase_examples = {r.phrase: list(ph_examples[r.phrase]) for r in rows[:limit * 2]}
    from .idea_blueprint import vague_reason   # lazy: idea_blueprint imports this module
    ctx.subniches = [r.phrase for r in rows if len(r.phrase.split()) >= 2 and not vague_reason(r.phrase)][:6]

    # 8. Saved searches that already cover this wording.
    qs = session.scalars(select(DiscoveryQuery)).all()
    # Inside a group: that group's searches, plus searches filed under no group only when they match closely
    # (same rule as unclaimed channels above), so "budget travel tips" doesn't show up for "budget phone".
    ctx.saved_searches = [q for q in qs if (band := text_match.match_band(ctx.query, q.query_text))
                          and (ctx.group is None or q.group_id == ctx.group.id
                               or (q.group_id is None and band == "close"))][:10]

    # 9. Content opportunities: phrases two or more other channels use where the owner's uploads in
    #    this group don't use those words. Only meaningful when one of the owner's channels is the
    #    input or matches it: comparing a cooking idea with firearms uploads would say nothing.
    has_own = ctx.role == "owned" or bool(ctx.own_channels)
    if has_own:
        for r in rows[:limit * 2]:
            if len(r.phrase.split()) < 2 or r.own_uploads:
                continue
            exact = own_uploads_matching(session, r.phrase, group=ctx.group, require_group=ctx.group is not None)
            if exact:
                continue
            related = own_uploads_related(session, r.phrase, group=ctx.group, require_group=ctx.group is not None,
                                          limit=3)
            ctx.opportunities.append(OpportunityRow(r.phrase, r.videos, r.channels, ph_examples[r.phrase], related))
            if len(ctx.opportunities) >= 8:
                break
    else:
        ctx.notes.append("None of your stored channels uses these words, so the page can't compare topics "
                         "with your uploads. Add your channel in this niche to see content opportunities.")

    # 10. What a live search would add (never run here).
    if ctx.phrases or ctx.query:
        action, units = LOOKUP_COSTS["search"]
        if inp.kind in ("keyword", "title") and inp.text.strip():
            # What the person typed is what they want searched, not a phrase other channels happen to share.
            target = " ".join(inp.text.split())[:100]
        else:
            multi = [r.phrase for r in ctx.phrases if len(r.phrase.split()) >= 2]
            target = multi[0] if multi else (ctx.query or ctx.phrases[0].phrase)
        ctx.lookups.append(Lookup(action, units, target))
    if not ctx.found_anything:
        ctx.notes.append("Nothing stored matches these words yet. A saved search would find channels; "
                         "it uses YouTube quota and runs only when you start it.")
    return ctx
