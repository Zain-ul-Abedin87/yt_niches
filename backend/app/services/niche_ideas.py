"""Keywords, content opportunities and creative references for one niche (Stage 2 spec §14-16, Milestone F).

Everything here reuses services that already exist and reads stored rows only:
- keywords: keyword_suggestions.suggest() for each of the category's seeds, merged. Each phrase keeps its
  evidence label: "observed" (words seen in stored titles or tags, with the videos and channels behind them)
  or "generated" (a pattern built from the seed, with no evidence of demand). No search volume, difficulty,
  CPC or RPM is shown, because the YouTube Data API doesn't give them.
- content opportunities: for each seed, how many videos the niche's searches found and whether any of your
  own uploads in the chosen research group use its words (topics.own_uploads_matching / own_uploads_related).
  "No match found" never claims a topic is uncovered or trending; it says what was compared.
- creative references: channels you marked as a creative / thumbnail reference or inspiration that the
  niche's searches found, plus the stored videos with the most lifetime views YouTube reported, as titles
  and thumbnails to study. These are not called viral, outliers or trending.
Nothing calls YouTube, an AI model or anything else outside this computer.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Channel, DiscoveryHit, Video
from . import keyword_suggestions as KS
from .niche_radar import Category, _norm, map_query
from .niche_tables import VideoRow, _niche_hits, _shown_channels, niche_videos

# The same classifications as the Creative References page (ui.REFERENCE_GROUPS); a test keeps them equal.
REFERENCE_CLASSES = ("creative_reference", "thumbnail_reference", "inspiration")
MAX_SEEDS = 8
MAX_OBSERVED = 24
MAX_NICHE_OBSERVED = 16
MAX_GENERATED = 10
MAX_OPPORTUNITIES = 24
MAX_PACKAGING = 6

EVIDENCE_TEXT = {
    "observed": "Observed: these words appear in stored video titles or tags.",
    "generated": "Generated: a pattern built from the seed. No evidence that anyone searches for it.",
    "own": "Your own uploads: compared by their stored titles and descriptions.",
    "raw": "Raw YouTube value: as YouTube reported it on the date shown. Not an estimate.",
}


@dataclass
class NicheKeyword:
    s: KS.Suggestion
    seeds: list[str] = field(default_factory=list)


@dataclass
class Opportunity:
    seed: str
    sub_niche: str
    searched: bool              # a saved search for this seed exists
    run: bool                   # ... and it has been run at least once
    niche_videos: int           # distinct videos its search found (channels shown only)
    niche_channels: int
    own_uploads: list[Video] = field(default_factory=list)
    similar_uploads: list[tuple[Video, str]] = field(default_factory=list)
    compared: bool = False      # False when no research group is chosen
    via: list[tuple[str, str]] = field(default_factory=list)   # (search text, "exact" | "related")

    @property
    def status(self) -> str:
        if not self.run:
            return "not_researched"
        if not self.compared:
            return "not_compared"
        if self.own_uploads:
            return "covered"
        if self.similar_uploads:
            return "similar"
        return "no_match"

    @property
    def reason(self) -> str:
        st = self.status
        if st == "not_researched":
            return ("No search with this seed's words has been run, so there is nothing stored to compare."
                    if self.searched else "This seed isn't saved as a search yet, and no saved search uses all of its words.")
        if st == "not_compared":
            return "Choose a research group at the top to compare this with your own uploads."
        if st == "covered":
            return f"{len(self.own_uploads)} of your uploads contain every word of this seed."
        if st == "similar":
            return (f"None of your uploads has every word, but {len(self.similar_uploads)} use similar wording. "
                    "Check them before treating this as open.")
        return ("No match found in your stored uploads. This doesn't prove the topic is uncovered: an upload "
                "may use other words.")


OPPORTUNITY_TEXT = {"covered": "your uploads cover it", "similar": "similar wording in your uploads",
                    "no_match": "no match in your uploads", "not_compared": "not compared",
                    "not_researched": "not researched yet"}


@dataclass
class NicheIdeas:
    cat: Category
    observed: list[NicheKeyword] = field(default_factory=list)
    generated: list[NicheKeyword] = field(default_factory=list)
    hidden_keywords: int = 0
    seeds_used: list[str] = field(default_factory=list)
    opportunities: list[Opportunity] = field(default_factory=list)
    references: list[Channel] = field(default_factory=list)
    packaging: list[VideoRow] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    searches: list = field(default_factory=list)       # niche_radar.QueryMapping for every linked search
    evidence_videos: int = 0                            # distinct videos the niche's searches found (shown)
    evidence_channels: int = 0

    @property
    def researched(self) -> bool:
        """True when any saved search of this niche (exact seed, related or linked) has run: the same
        searches the niche page, channel table, Video Lab and Keep up to date page count."""
        return any(m.query.last_run_at is not None for m in self.searches)

    @property
    def searches_run(self) -> int:
        return sum(1 for m in self.searches if m.query.last_run_at is not None)


def _seed_pairs(cat: Category) -> list[tuple[str, str]]:
    """(seed, sub-niche name or "") in category order, each seed once."""
    out, seen = [], set()
    for s in cat.seeds:
        if _norm(s) not in seen:
            seen.add(_norm(s))
            out.append((s, ""))
    for sn in cat.sub_niches:
        for s in sn.seeds:
            if _norm(s) not in seen:
                seen.add(_norm(s))
                out.append((s, sn.name))
    return out


def _keywords(session: Session, out: NicheIdeas, seeds: list[str], group) -> None:
    merged: dict[str, NicheKeyword] = {}
    hidden: set[str] = set()
    empty_seeds: list[str] = []
    seed_notes: list[str] = []
    for seed in seeds:
        res = KS.suggest(session, seed, scope=group)
        out.seeds_used.append(seed)
        if res.empty:
            empty_seeds.append(seed)
        for note in res.notes:
            if note not in seed_notes:
                seed_notes.append(note)
        hidden |= {KS.key_of(h.phrase) for h in res.hidden}
        for s in res.observed + res.generated:
            k = KS.key_of(s.phrase)
            have = merged.get(k)
            if have is None:
                merged[k] = NicheKeyword(s, [seed])
                continue
            have.seeds.append(seed)
            # keep the version with the most evidence; observed always beats generated
            if (s.observed, s.videos, s.channels) > (have.s.observed, have.s.videos, have.s.channels):
                have.s = s
    # A seed without evidence says so for that seed only. Its "too little evidence" note used to sit at the top
    # of the page, above the observed keywords the other seeds found.
    if any(k.s.observed for k in merged.values()):
        if empty_seeds:
            out.notes.append("No other shared wording stored yet for these seeds (a seed's own words are never suggested back to it): " + ", ".join(f'"{x}"' for x in empty_seeds)
                             + ". The keywords below come from the other seeds.")
        seed_notes = [n for n in seed_notes if not n.startswith(("Too little stored evidence", "Nothing stored matches"))]
    for note in seed_notes:
        if note not in out.notes:
            out.notes.append(note)
    items = list(merged.values())
    out.observed = sorted((i for i in items if i.s.observed),
                          key=lambda i: (-len(i.seeds), -i.s.videos, -i.s.channels, i.s.phrase))[:MAX_OBSERVED]
    out.generated = sorted((i for i in items if not i.s.observed),
                           key=lambda i: (-len(i.seeds), i.s.phrase))[:MAX_GENERATED]
    out.hidden_keywords = len(hidden - set(merged))


def _opportunities(session: Session, out: NicheIdeas, pairs: list[tuple[str, str]], group, queries, hits,
                   shown) -> None:
    from .niche_radar import queries_for_seed
    from .topics import own_uploads_matching, own_uploads_related
    by_query: dict[int, tuple[set[str], set[str]]] = {}
    for h in hits:
        if h.youtube_channel_id not in shown:
            continue
        vids, chans = by_query.setdefault(h.query_id, (set(), set()))
        vids.add(h.youtube_video_id)
        chans.add(h.youtube_channel_id)
    for seed, sub in pairs[:MAX_OPPORTUNITIES]:
        mine = queries_for_seed(queries, seed)
        vids, chans = set(), set()
        for q, _ in mine:
            v, c = by_query.get(q.id, (set(), set()))
            vids |= v
            chans |= c
        o = Opportunity(seed, sub, bool(mine), any(q.last_run_at is not None for q, _ in mine),
                        len(vids), len(chans), compared=group is not None,
                        via=[(q.query_text, rel) for q, rel in mine])
        if o.run and group is not None:
            o.own_uploads = own_uploads_matching(session, seed, limit=3, group=group, require_group=True)
            if not o.own_uploads:
                o.similar_uploads = own_uploads_related(session, seed, group=group, require_group=True, limit=3)
        out.opportunities.append(o)


def _niche_keywords(session: Session, out: NicheIdeas, hits, shown, group) -> None:
    """Observed phrases from the videos this niche's own searches found (shown channels only): 2- and
    3-word phrases that the titles or tags of two or more different channels use. Built from stored text
    only, so they show what these channels write, not how often anyone searches for it."""
    import json as _json

    from .research_context import _phrases
    from .text_match import terms
    seen: dict[str, DiscoveryHit] = {}
    for h in hits:
        if h.youtube_channel_id in shown and h.youtube_video_id not in seen:
            seen[h.youtube_video_id] = h
    out.evidence_videos = len(seen)
    out.evidence_channels = len({h.youtube_channel_id for h in seen.values()})
    if not seen:
        return
    stored = {v.youtube_video_id: v for v in session.scalars(
        select(Video).where(Video.youtube_video_id.in_(list(seen))))}
    title_chans: dict[str, set[str]] = defaultdict(set)
    title_vids: dict[str, list[str]] = defaultdict(list)
    tag_chans: dict[str, set[str]] = defaultdict(set)
    tag_shown: dict[str, str] = {}
    titles: dict[str, list[str]] = defaultdict(list)
    for vid, h in seen.items():
        v = stored.get(vid)
        title = (v.title if v is not None and v.title else h.video_title) or ""
        ch = h.youtube_channel_id
        for p in _phrases(title):
            if len(p.split()) < 2:
                continue
            title_chans[p].add(ch)
            title_vids[p].append(vid)
            if len(titles[p]) < 3:
                titles[p].append(title)
        try:
            tags = _json.loads(v.tags) if v is not None and v.tags else []
        except ValueError:
            tags = []
        for t in tags if isinstance(tags, list) else []:
            t = " ".join(str(t).split())
            k = KS.key_of(t)
            if not k or len(t) > 60 or len(terms(t)) < 2:
                continue
            tag_chans[k].add(ch)
            tag_shown.setdefault(k, t.lower())
    feedback = KS.feedback_for(session, group)
    have = {KS.key_of(k.s.phrase) for k in out.observed}
    cands: list[KS.Suggestion] = []
    for p, chans in title_chans.items():
        if len(chans) < 2:
            continue
        phrase = KS.display_form(p, titles[p])
        if KS.is_generic(phrase):
            continue
        n_v = len(set(title_vids[p]))
        cands.append(KS.Suggestion(
            phrase, "observed_title", "long_tail" if len(phrase.split()) >= 3 else "related", n_v, len(chans),
            basis=f"Used in {n_v} titles from {len(chans)} channels that this niche's searches found."))
    for k, chans in tag_chans.items():
        if len(chans) < 2 or KS.is_generic(tag_shown[k]):
            continue
        cands.append(KS.Suggestion(
            tag_shown[k], "observed_tag", "long_tail" if len(tag_shown[k].split()) >= 3 else "related", 0,
            len(chans), basis=f"Tagged by {len(chans)} channels that this niche's searches found."))
    cands.sort(key=lambda c: (-c.channels, -c.videos, -len(c.phrase.split()), c.phrase))
    added = 0
    for c in cands:
        k = KS.key_of(c.phrase)
        if k in have:
            continue
        # a shorter phrase inside a longer one with the same channels adds nothing
        if any(set(k.split()) < set(KS.key_of(o.s.phrase).split()) and o.s.channels >= c.channels
               for o in out.observed):
            continue
        have.add(k)
        c.feedback = feedback.get(k)
        if c.feedback == "not_relevant":
            out.hidden_keywords += 1
            continue
        out.observed.append(NicheKeyword(c, ["this niche's searches"]))
        added += 1
        if added >= MAX_NICHE_OBSERVED:
            break


def _references(session: Session, out: NicheIdeas, group, shown) -> None:
    out.references = sorted((c for c in shown.values() if c.classification in REFERENCE_CLASSES),
                            key=lambda c: (c.title or "").casefold())
    rows = niche_videos(session, out.cat, group, window="all", sort="views")
    out.packaging = [r for r in rows if r.views is not None][:MAX_PACKAGING]


def niche_ideas(session: Session, cat: Category, group=None) -> NicheIdeas:
    """Every section reads the same saved searches as the niche page, channel table, Video Lab and Keep up
    to date page (niche_radar._queries_for: linked to this niche or saved under one of its seeds, inside
    the chosen research group), so the pages can't disagree about whether the niche was researched."""
    out = NicheIdeas(cat)
    pairs = _seed_pairs(cat)
    queries, hits = _niche_hits(session, cat, group)
    out.searches = sorted((map_query(cat, q) for q in queries),
                          key=lambda m: (m.query.last_run_at is None, m.query.query_text.lower(), m.query.id))
    shown = _shown_channels(session, hits)
    _keywords(session, out, [s for s, _ in pairs][:MAX_SEEDS], group)
    _niche_keywords(session, out, hits, shown, group)
    _opportunities(session, out, pairs, group, queries, hits, shown)
    _references(session, out, group, shown)
    if len(pairs) > MAX_SEEDS:
        out.notes.append(f"Keywords come from the first {MAX_SEEDS} of {len(pairs)} seeds, to keep the page quick.")
    if out.researched and not (out.observed or out.generated):
        out.notes.append(
            f"This niche's searches found {out.evidence_videos} video{'s' if out.evidence_videos != 1 else ''} from "
            f"{out.evidence_channels} channel{'s' if out.evidence_channels != 1 else ''}, but no phrase is used by two "
            "or more of those channels yet, so no observed keyword is shown. Nothing is made up to fill the list.")
    return out
