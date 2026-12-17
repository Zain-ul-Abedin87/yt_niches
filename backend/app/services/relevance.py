"""Is a discovered channel on topic for the search that found it?

Deterministic, zero AI. YouTube's search.list matches a query anywhere (title, description, tags,
captions), so a broad search like "survival" also returns news, economics, wildlife and music
uploads. A search hit alone is therefore not evidence that a channel belongs to the owner's niche.

A hit counts as on topic when the video's own title or tags, or the channel's title or
description, contain enough of the search's words, and (when the research group has owned
channels with stored uploads) the video's YouTube category is one those owned channels publish in.
Both inputs are raw fields YouTube returned; nothing is scored, ranked or predicted.

A channel whose every hit fails gets the system label 'likely_off_topic' with the reasons. It is
a review hint the owner can overrule, never a deletion. A hit that names a toy, blaster or game the
owner's own uploads never mention fails. A hit whose text is too short to judge is 'unsure': no label
is added or removed for it, and the owner decides.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (Channel, ChannelGroupLink, ChannelLabel, DiscoveryHit, DiscoveryQuery, Video)

OFF_TOPIC_LABEL = "likely_off_topic"

# YouTube's own video category names (videoCategories.list, region US). Used only to explain a reason.
CATEGORY_NAMES = {
    "1": "Film & Animation", "2": "Autos & Vehicles", "10": "Music", "15": "Pets & Animals", "17": "Sports",
    "19": "Travel & Events", "20": "Gaming", "22": "People & Blogs", "23": "Comedy", "24": "Entertainment",
    "25": "News & Politics", "26": "Howto & Style", "27": "Education", "28": "Science & Technology",
    "29": "Nonprofits & Activism",
}

# Words that say nothing about a topic, so they never decide relevance on their own.
STOPWORDS = {
    "the", "and", "for", "with", "you", "your", "are", "how", "what", "why", "who", "best", "top", "new",
    "video", "videos", "vs", "versus", "from", "this", "that", "into", "about", "most", "all", "any",
    "more", "less", "can", "get", "use", "using", "review", "reviews", "guide", "tips", "2024", "2025",
    "2026", "2027", "2028", "ever", "today", "now", "free", "cheap", "worth", "buy", "buying", "should",
}

# Letters and digits are separate words, so "GLOCK17" and "glock 17" both give "glock".
_WORD = re.compile(r"[a-z]+(?:'[a-z]+)?|[0-9]+")

# Categories where a bare name match is weak evidence (a rapper called Glock, a game skin, a sketch),
# unless the group's own channels publish there. Such a hit needs words shared with the owner's uploads.
STRICT_CATEGORIES = {"10", "20", "23"}  # Music, Gaming, Comedy

# Common and click-bait words that say nothing about a niche even when they recur in the owner's own
# titles. Taken from his real run: "insane", "latest", "forever", "ultimate" let rap and gaming
# uploads through. Niche words (gun, pistol, carry, gear, survival, battery ...) are deliberately absent.
GENERIC = set("""
part day one two three four five ten first last time way life world people full real out will just like
make made making know need needs when where which they them their his her our was were has have had not
but only than then here there very really every never always still back over under after before year
month week things thing stuff big small good bad great amazing watch channel subscribe shorts short
official episode live absolute absolutely actually advanced affordable alternative analysis anyone
anything everyone everything nobody nothing someone something better best worse worst insane crazy
extreme ultimate powerful power latest next future high low ranked ranking rank list need forever going
want work works working store deal deals product products enthusiast enthusiasts interesting trick tricks
discussion education explained explain surprise surprising same compared comparison compare budget money
price prices pricing dollar dollars home consumer discount owned owner owners commercial shopping black
friday these those built mak american america americans classic market system legal truth secret secrets
hidden shocking warning stop must finally huge massive biggest most inside look looks first quick easy
simple fast change changed changes starting start end ending update updated news brand brands company
companies dont don't aren't isn't can't won't answer avoid off john guy guys man men woman women kid kids
family friend friends love lol wow omg vlog podcast show music song songs mix game games gaming play
player players team win wins lose lost pro pros tier skin skins meta
""".split())


# Words that mark an imitation of the niche rather than the niche itself: toys, foam blasters, games.
# A hit that uses one of them only counts when the owner's own uploads in the group use it too (so an
# airgun or toy channel owner is never filtered out by this list). From his real run: "Jack toy gun"
# ("Special police weapon toy set unboxing") passed on gun words alone.
IMITATION = set("""
toy nerf blaster orbeez gel lego roblox minecraft fortnite gta bgmi pubg freefire csgo cs2 valorant
warzone cod rust skin
""".split())

# Below this many topic words (besides the search words) the hit's own text is too short to judge.
# From his real run: "Glock Brasil vs USA." (People & Blogs) had nothing but the brand name, so the
# category and shared-word checks had nothing to work with. Too little text is not evidence of being
# off topic, so such a channel is marked 'unsure' and gets no automatic label.
MIN_TEXT_WORDS = 4


def _words(text: str | None) -> list[str]:
    return _WORD.findall((text or "").lower())


def _stem(w: str) -> str:
    """Tiny plural fold so 'rifle' matches 'rifles', 'guns' matches 'gun', 'prices' matches 'price'."""
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith("ves"):
        return w[:-3] + "f"
    if len(w) > 4 and w.endswith(("ches", "shes", "sses", "xes", "zes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def query_terms(query_text: str) -> list[str]:
    out: list[str] = []
    for w in _words(query_text):
        if len(w) >= 3 and w not in STOPWORDS:
            s = _stem(w)
            if s not in out:
                out.append(s)
    return out


def needed_matches(n_terms: int) -> int:
    """1 term -> 1, 2 -> 2, 3 -> 2, 4 -> 2, 5 -> 3. Up to two words all must match (one word of
    "survival knife" alone matches wildlife and news); from three words on, at least half."""
    if n_terms <= 2:
        return max(1, n_terms)
    return math.ceil(n_terms / 2)


@dataclass
class HitCheck:
    query_text: str
    video_id: str
    video_title: str
    terms: list[str]
    matched: list[str]
    category_id: str | None
    category_ok: bool | None  # None: no group category evidence to compare with
    on_topic: bool
    reasons: list[str] = field(default_factory=list)
    shared: list[str] = field(default_factory=list)  # words also found in the owner's own uploads
    unsure: bool = False  # too little text to judge; never labelled automatically


def check_hit(query_text: str, video_title: str | None, tags_json: str | None, category_id: str | None,
              channel_title: str | None, channel_description: str | None,
              group_categories: set[str] | None, group_vocab: set[str] | None = None) -> HitCheck:
    terms = query_terms(query_text)
    try:
        tags = " ".join(json.loads(tags_json)) if tags_json else ""
    except (ValueError, TypeError):
        tags = ""
    have = {_stem(w) for w in _words(" ".join([video_title or "", tags, channel_title or "",
                                               channel_description or ""]))}
    # Topic words in the hit's own text (the channel's name excluded: a person's name says nothing).
    text_words = {_stem(w) for w in _words(" ".join([video_title or "", tags, channel_description or ""]))
                  if len(w) >= 3 and not w.isdigit() and w not in STOPWORDS and w not in GENERIC}
    text_words -= set(terms)
    imitation = sorted(w for w in have if w in IMITATION and not (group_vocab and w in group_vocab))
    matched = [t for t in terms if t in have]
    words_ok = not terms or len(matched) >= needed_matches(len(terms))
    cat_ok: bool | None = None
    if group_categories and category_id:
        cat_ok = category_id in group_categories
    shared: list[str] = sorted((have & group_vocab) - set(terms)) if group_vocab else []
    vocab_ok: bool | None = (len(shared) >= 2) if group_vocab else None
    strict = category_id in STRICT_CATEGORIES and cat_ok is not True
    full = len(terms) >= 2 and len(matched) == len(terms)
    reasons = []
    if not words_ok:
        reasons.append(f"title, tags and channel text contain {len(matched)} of the search words "
                       f"{terms} (needs {needed_matches(len(terms))})")
    if strict:
        # Music, Gaming or Comedy outside the group's own categories: only shared niche words count.
        support = vocab_ok is True or (vocab_ok is None and cat_ok is None)
    elif cat_ok is False:
        # A category the owner doesn't publish in: words shared with the owner's own uploads, or a full
        # match of a multi-word search, still show the topic (gun channels often file under Autos or
        # Entertainment). A one-word search ("survival") matches too much to stand alone.
        support = vocab_ok is True or full
    else:
        support = True
    if not support:
        cat_name = CATEGORY_NAMES.get(category_id, category_id)
        if strict:
            reasons.append(f"YouTube category {cat_name} rarely fits this group")
        elif cat_ok is False:
            names = ", ".join(sorted(CATEGORY_NAMES.get(c, c) for c in group_categories or ()))
            reasons.append(f"YouTube category {cat_name} is not one your own channels in this group "
                           f"publish in ({names})")
        if vocab_ok is False:
            reasons.append(f"shares {len(shared)} word(s) with your own uploads in this group"
                           + (f" ({', '.join(shared)})" if shared else "") + " (needs 2)")
    if imitation:
        reasons.append(f"mentions {', '.join(imitation)}, which your own uploads in this group never use")
    on_topic = words_ok and support and not imitation
    # Too little text: the search words match, nothing points away from the niche (no imitation word,
    # not Music/Gaming/Comedy), but the only failed checks are ones that need more text to pass.
    unsure = (not on_topic and words_ok and not imitation and not strict and group_vocab is not None
              and not shared and len(text_words) < MIN_TEXT_WORDS)
    if unsure:
        reasons.append(f"only {len(text_words)} other topic word(s) in the title, tags and channel "
                       f"description, too little to judge (needs {MIN_TEXT_WORDS}); please review it yourself")
    return HitCheck(query_text, "", video_title or "", terms, matched, category_id, cat_ok, on_topic, reasons,
                    shared, unsure)


def group_categories(session: Session) -> dict[int, set[str]]:
    """Per research group: the YouTube categories of uploads stored for the owner's own channels in it."""
    owned = session.execute(select(ChannelGroupLink.group_id, ChannelGroupLink.channel_id)
                            .join(Channel, Channel.id == ChannelGroupLink.channel_id)
                            .where(Channel.is_owned.is_(True))).all()
    by_ch: dict[int, set[int]] = defaultdict(set)
    for gid, cid in owned:
        by_ch[cid].add(gid)
    out: dict[int, Counter] = defaultdict(Counter)
    if by_ch:
        for cid, cat in session.execute(select(Video.channel_id, Video.category_id)
                                        .where(Video.channel_id.in_(list(by_ch)), Video.category_id.is_not(None))):
            for gid in by_ch[cid]:
                out[gid][cat] += 1
    # Keep categories that cover at least 5% of the group's own uploads, so one odd upload doesn't widen it.
    res = {}
    for gid, cnt in out.items():
        total = sum(cnt.values())
        res[gid] = {c for c, n in cnt.items() if n / total >= 0.05}
    return res


def _owned_by_group(session: Session) -> dict[int, set[int]]:
    rows = session.execute(select(ChannelGroupLink.group_id, ChannelGroupLink.channel_id)
                           .join(Channel, Channel.id == ChannelGroupLink.channel_id)
                           .where(Channel.is_owned.is_(True))).all()
    by_ch: dict[int, set[int]] = defaultdict(set)
    for gid, cid in rows:
        by_ch[cid].add(gid)
    return by_ch


def group_vocab_counts(session: Session) -> dict[int, Counter]:
    """Per research group: words that recur in the titles and tags of the owner's own stored uploads,
    with how many of those uploads use each word.

    A word counts when it appears in at least 2 different uploads (1 when the group has fewer than 5),
    is 3+ letters, and is not a filler, generic or click-bait word. Raw text YouTube returned."""
    by_ch = _owned_by_group(session)
    docs: dict[int, list[set[str]]] = defaultdict(list)
    if by_ch:
        for cid, title, tags_json in session.execute(
                select(Video.channel_id, Video.title, Video.tags).where(Video.channel_id.in_(list(by_ch)))):
            try:
                tags = " ".join(json.loads(tags_json)) if tags_json else ""
            except (ValueError, TypeError):
                tags = ""
            words = {_stem(w) for w in _words(f"{title or ''} {tags}")
                     if len(w) >= 3 and not w.isdigit() and w not in STOPWORDS and w not in GENERIC}
            words = {w for w in words if w not in GENERIC and w not in STOPWORDS}
            for gid in by_ch[cid]:
                docs[gid].append(words)
    out: dict[int, Counter] = {}
    for gid, sets in docs.items():
        need = 2 if len(sets) >= 5 else 1
        cnt = Counter(w for ws in sets for w in ws)
        out[gid] = Counter({w: n for w, n in cnt.items() if n >= need})
    return out


def group_vocab(session: Session) -> dict[int, set[str]]:
    return {gid: set(cnt) for gid, cnt in group_vocab_counts(session).items()}


@dataclass
class ChannelVerdict:
    channel: Channel
    hits: list[HitCheck]

    @property
    def off_topic(self) -> bool:
        return bool(self.hits) and not any(h.on_topic or h.unsure for h in self.hits)

    @property
    def unsure(self) -> bool:
        """No hit passes, but at least one hit had too little text to judge."""
        return bool(self.hits) and not any(h.on_topic for h in self.hits) and any(h.unsure for h in self.hits)

    def reason_text(self) -> str:
        h = self.hits[0]
        return (f'Search "{h.query_text}" found "{h.video_title[:80]}": ' + "; ".join(h.reasons))[:500]


def assess_channels(session: Session, channel_ids: list[int] | None = None) -> list[ChannelVerdict]:
    """Check every stored hit of the given non-owned channels (default: all discovered/reviewed ones)."""
    q = select(Channel).where(Channel.is_owned.is_(False))
    if channel_ids is not None:
        q = q.where(Channel.id.in_(channel_ids))
    else:
        q = q.where(Channel.tracking_status.in_(("discovered", "reviewed")))
    chans = {c.youtube_channel_id: c for c in session.scalars(q)}
    if not chans:
        return []
    gcats = group_categories(session)
    gvocab = group_vocab(session)
    rows = session.execute(
        select(DiscoveryHit, DiscoveryQuery.query_text, DiscoveryQuery.group_id)
        .join(DiscoveryQuery, DiscoveryQuery.id == DiscoveryHit.query_id)
        .where(DiscoveryHit.youtube_channel_id.in_(list(chans)))).all()
    vids = {v.youtube_video_id: v for v in session.scalars(
        select(Video).where(Video.youtube_video_id.in_({h.youtube_video_id for h, _, _ in rows})))}
    per: dict[str, list[HitCheck]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()
    for hit, qtext, gid in rows:
        key = (hit.youtube_video_id, qtext)
        if key in seen:
            continue
        seen.add(key)
        ch = chans[hit.youtube_channel_id]
        v = vids.get(hit.youtube_video_id)
        hc = check_hit(qtext, v.title if v else hit.video_title, v.tags if v else None,
                       v.category_id if v else None, ch.title, ch.description, gcats.get(gid) if gid else None,
                       gvocab.get(gid) if gid else None)
        hc.video_id = hit.youtube_video_id
        per[hit.youtube_channel_id].append(hc)
    return [ChannelVerdict(chans[cid], per.get(cid, [])) for cid in chans]


def label_off_topic(session: Session, verdicts: list[ChannelVerdict]) -> int:
    """Add the system label to off-topic verdicts that don't have it yet, and take it off channels that
    now pass. Never touches a channel the owner already labelled not_relevant or reviewed by hand."""
    from .groups import log_event
    have = defaultdict(set)
    ids = [v.channel.id for v in verdicts]
    for lab in session.scalars(select(ChannelLabel).where(ChannelLabel.channel_id.in_(ids))):
        have[lab.channel_id].add(lab.label)
    changed = 0
    for v in verdicts:
        labs = have[v.channel.id]
        if v.unsure:
            continue  # too little text: leave any label as it is; the owner decides
        if v.off_topic and OFF_TOPIC_LABEL not in labs:
            session.add(ChannelLabel(channel_id=v.channel.id, label=OFF_TOPIC_LABEL, set_by="system",
                                     reason=v.reason_text()))
            log_event(session, v.channel, "label", None, OFF_TOPIC_LABEL, reason=v.reason_text(), by="system")
            changed += 1
        elif not v.off_topic and OFF_TOPIC_LABEL in labs:
            for lab in session.scalars(select(ChannelLabel).where(ChannelLabel.channel_id == v.channel.id,
                                                                   ChannelLabel.label == OFF_TOPIC_LABEL)):
                session.delete(lab)
            changed += 1
    session.commit()
    return changed
