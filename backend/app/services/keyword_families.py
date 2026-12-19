"""Keyword and topic families (Phase 4), from stored titles and the existing keyword engine. Local only.

Two views:

* families_for_seed: the Keyword Research suggestions for one input (keyword_suggestions.suggest, which keeps
  observed and generated apart and applies the junk and relevance filters), grouped into families by the new word
  each phrase adds. Each family lists its observed phrases, its generated long-tail phrases, supporting stored
  videos and whether your uploads already use the words.
* group_topic_families: the 2- and 3-word phrases that two or more other channels in a research group use in
  stored titles, grouped by the word they share. These are the "topic families" of a niche; families made of
  several phrases are offered as related sub-niches. Multilingual: words are split and stemmed with the same
  rules as the rest of the app (text_match.terms), which drops Spanish, Portuguese, French, Italian, German and
  romanized Hindi/Urdu function words.

No embeddings are computed or stored, nothing is sent anywhere, and no number is search volume, competition, CPC
or demand: counts are stored videos and channels. A family the creator confirms is saved as a keyword list (their
own record, kept beyond 30 days because it holds their words only).
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Channel, KeywordList, KeywordListItem, ResearchGroup, Video
from . import text_match
from .keyword_suggestions import GENERIC, is_junk, key_of

SEGMENT = re.compile(r"\s[|\-–—:]\s|[|()\[\]!?]")
SCAN_TITLES = 3000
MIN_CHANNELS = 2
MAX_FAMILIES = 24


@dataclass
class FamilyPhrase:
    phrase: str
    observed: bool
    videos: int = 0
    channels: int = 0
    basis: str = ""


@dataclass
class Family:
    name: str                       # the shared word (display form)
    phrases: list[FamilyPhrase] = field(default_factory=list)
    example_videos: list[Video] = field(default_factory=list)
    channels: int = 0
    videos: int = 0
    own_matches: list[Video] = field(default_factory=list)

    @property
    def observed(self) -> list[FamilyPhrase]:
        return [p for p in self.phrases if p.observed]

    @property
    def generated(self) -> list[FamilyPhrase]:
        return [p for p in self.phrases if not p.observed]

    @property
    def coverage(self) -> str:
        if not self.own_matches:
            return "none"
        return "covered" if len(self.own_matches) >= 2 else "partly"

    @property
    def coverage_text(self) -> str:
        n = len(self.own_matches)
        if n == 0:
            return "No stored upload of yours uses these words"
        return f"{n} stored upload{'s' if n != 1 else ''} of yours use these words"


def _display(stem: str, titles: list[str]) -> str:
    for t in titles:
        for w in text_match._WORD.findall((t or "").lower()):
            if text_match._stem(w) == stem:
                return w
    return stem


def _own_titles(session: Session, group: ResearchGroup | None) -> list[Video]:
    from . import groups as G
    owned = Channel.is_owned.is_(True) if group is None else G.in_group(group, ("owned",))
    return list(session.scalars(select(Video).join(Channel, Video.channel_id == Channel.id).where(owned)
                                .order_by(Video.published_at.desc()).limit(SCAN_TITLES)))


def _own_matching(own: list[Video], words: list[str]) -> list[Video]:
    out = []
    for v in own:
        ts = set(text_match.terms(f"{v.title or ''} {v.description or ''}"))
        if all(any(text_match.near_word(w, t) for t in ts) for w in words):
            out.append(v)
    return out


# ----------------------------------------------------------------------------- one input
def families_for_seed(session: Session, seed: str, group: ResearchGroup | None) -> tuple[list[Family], list[str]]:
    from .keyword_suggestions import suggest
    ks = suggest(session, seed, scope=group)
    seed_terms = set(text_match.terms(seed))
    own = _own_titles(session, ks.group or group)
    fams: dict[str, Family] = {}
    for s in [*ks.observed, *ks.generated]:
        extra = [t for t in text_match.terms(s.phrase) if t not in seed_terms and not t.isdigit()
                 and t not in GENERIC]
        head = extra[-1] if extra else (text_match.terms(s.phrase) or [key_of(s.phrase)])[-1]
        fam = fams.get(head)
        if fam is None:
            fam = fams[head] = Family(name=_display(head, [s.phrase] + [v.title for v in s.examples]))
        fam.phrases.append(FamilyPhrase(s.phrase, s.observed, s.videos, s.channels, s.basis))
        for v in s.examples:
            if len(fam.example_videos) < 3 and v not in fam.example_videos:
                fam.example_videos.append(v)
        fam.channels = max(fam.channels, s.channels)
        fam.videos += s.videos if s.observed else 0
    out = sorted(fams.values(), key=lambda f: (-len(f.observed), -f.channels, f.name))
    for f in out:
        f.own_matches = _own_matching(own, text_match.terms(f.name) + list(seed_terms))[:5]
    return out[:MAX_FAMILIES], list(ks.notes)


# ----------------------------------------------------------------------------- a whole research group
def _phrases_of(title: str) -> set[tuple[str, ...]]:
    out = set()
    for seg in SEGMENT.split(title or ""):
        ws = text_match.terms(seg)
        for n in (2, 3):
            for i in range(len(ws) - n + 1):
                chunk = tuple(ws[i:i + n])
                if any(w.isdigit() for w in (chunk[0], chunk[-1])):
                    continue
                if all(w in GENERIC for w in chunk):
                    continue
                out.add(chunk)
    return out


def group_topic_families(session: Session, group: ResearchGroup | None, *, limit: int = MAX_FAMILIES,
                         min_channels: int = MIN_CHANNELS) -> list[Family]:
    """Topic families other channels in the group share in stored titles, with your coverage of each."""
    from ..api import group_scope as GS
    if group is not None:
        ids = GS.channel_ids(session, group)
    else:
        ids = set(session.scalars(select(Channel.id)))
    owned_ids = set(session.scalars(select(Channel.id).where(Channel.is_owned.is_(True))))
    others = ids - owned_ids
    if not others:
        return []
    rows = session.scalars(select(Video).where(Video.channel_id.in_(others))
                           .order_by(Video.published_at.desc()).limit(SCAN_TITLES)).all()
    chans: dict[tuple, set[int]] = defaultdict(set)
    vids: dict[tuple, list[Video]] = defaultdict(list)
    for v in rows:
        for ph in _phrases_of(v.title):
            chans[ph].add(v.channel_id)
            if len(vids[ph]) < 3:
                vids[ph].append(v)
    shared = {ph: c for ph, c in chans.items() if len(c) >= min_channels}
    # drop a 2-word phrase that only ever appears inside one 3-word phrase with the same channels
    for ph in [p for p in shared if len(p) == 2]:
        if any(len(q) == 3 and (q[:2] == ph or q[1:] == ph) and shared[q] == shared[ph] for q in shared):
            shared.pop(ph, None)
    word_count = Counter(w for ph in shared for w in set(ph) if w not in GENERIC and not w.isdigit())
    fams: dict[str, Family] = {}
    for ph, c in sorted(shared.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        cand = [w for w in ph if w not in GENERIC and not w.isdigit()]
        if not cand:
            continue
        head = max(cand, key=lambda w: (word_count[w], -cand.index(w)))
        titles = [v.title for v in vids[ph]]
        shown = " ".join(_display(w, titles) for w in ph)
        if is_junk(shown):
            continue
        fam = fams.get(head)
        if fam is None:
            fam = fams[head] = Family(name=_display(head, titles))
        fam.phrases.append(FamilyPhrase(shown, True, len(vids[ph]), len(c),
                                        f"{len(c)} other channels use these words in stored titles."))
        fam.channels = max(fam.channels, len(c))
        fam.videos += len(vids[ph])
        for v in vids[ph]:
            if len(fam.example_videos) < 3 and v not in fam.example_videos:
                fam.example_videos.append(v)
    own = _own_titles(session, group)
    out = sorted(fams.values(), key=lambda f: (-f.channels, -len(f.phrases), f.name))[:limit]
    for f in out:
        f.own_matches = _own_matching(own, [text_match._stem(f.name.lower())])[:5]
        f.phrases = f.phrases[:8]
    return out


def related_sub_niches(families: list[Family]) -> list[Family]:
    """Families with two or more shared phrases: candidates for a sub-niche, for the creator to confirm."""
    return [f for f in families if len(f.observed) >= 2]


# ----------------------------------------------------------------------------- confirming
def confirm_family(session: Session, group: ResearchGroup | None, name: str, phrases: list[str],
                   generated: set[str] | None = None) -> KeywordList:
    """Save a family the creator ticked as a keyword list (their own record). Returns the list."""
    name = " ".join((name or "").split())[:60]
    phrases = [" ".join(p.split())[:256] for p in phrases if p and p.strip()]
    if not name or not phrases:
        raise ValueError("Tick at least one phrase and give the family a name.")
    generated = generated or set()
    list_name = (f"{group.slug}: " if group else "") + f"family {name}"
    kl = session.scalar(select(KeywordList).where(KeywordList.name == list_name[:128]))
    if kl is None:
        kl = KeywordList(name=list_name[:128], group_id=group.id if group else None,
                         note="Topic family you confirmed on Keyword families (Phase 4).")
        session.add(kl)
        session.flush()
    have = {key_of(i.phrase) for i in kl.items}
    for p in phrases:
        if key_of(p) in have:
            continue
        have.add(key_of(p))
        kl.items.append(KeywordListItem(phrase=p, kind="variation" if p in generated else
                                    ("long_tail" if len(p.split()) >= 3 else "related"), cluster=name,
                                    source="Generated by a rule" if p in generated else "Observed in stored titles"))
    session.flush()
    return kl
