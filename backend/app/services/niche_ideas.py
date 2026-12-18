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

from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from ..models import Channel, Video
from . import keyword_suggestions as KS
from .niche_radar import Category, _norm
from .niche_tables import VideoRow, _niche_hits, _shown_channels, niche_videos

# The same classifications as the Creative References page (ui.REFERENCE_GROUPS); a test keeps them equal.
REFERENCE_CLASSES = ("creative_reference", "thumbnail_reference", "inspiration")
MAX_SEEDS = 8
MAX_OBSERVED = 24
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
            return ("No search for this seed has been run, so there is nothing stored to compare."
                    if self.searched else "This seed isn't saved as a search yet.")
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

    @property
    def researched(self) -> bool:
        return any(o.run for o in self.opportunities)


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
    for seed in seeds:
        res = KS.suggest(session, seed, scope=group)
        out.seeds_used.append(seed)
        for note in res.notes:
            if note not in out.notes:
                out.notes.append(note)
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
    items = list(merged.values())
    out.observed = sorted((i for i in items if i.s.observed),
                          key=lambda i: (-len(i.seeds), -i.s.videos, -i.s.channels, i.s.phrase))[:MAX_OBSERVED]
    out.generated = sorted((i for i in items if not i.s.observed),
                           key=lambda i: (-len(i.seeds), i.s.phrase))[:MAX_GENERATED]
    out.hidden_keywords = len(hidden - set(merged))


def _opportunities(session: Session, out: NicheIdeas, pairs: list[tuple[str, str]], group) -> None:
    from .niche_radar import _queries_for
    from .topics import own_uploads_matching, own_uploads_related
    queries = {_norm(q.query_text): q for q in _queries_for(session, out.cat, group)}
    _, hits = _niche_hits(session, out.cat, group)
    shown = _shown_channels(session, hits)
    by_query: dict[int, tuple[set[str], set[str]]] = {}
    for h in hits:
        if h.youtube_channel_id not in shown:
            continue
        vids, chans = by_query.setdefault(h.query_id, (set(), set()))
        vids.add(h.youtube_video_id)
        chans.add(h.youtube_channel_id)
    for seed, sub in pairs[:MAX_OPPORTUNITIES]:
        q = queries.get(_norm(seed))
        vids, chans = by_query.get(q.id, (set(), set())) if q is not None else (set(), set())
        o = Opportunity(seed, sub, q is not None, bool(q is not None and q.last_run_at is not None),
                        len(vids), len(chans), compared=group is not None)
        if o.run and group is not None:
            o.own_uploads = own_uploads_matching(session, seed, limit=3, group=group, require_group=True)
            if not o.own_uploads:
                o.similar_uploads = own_uploads_related(session, seed, group=group, require_group=True, limit=3)
        out.opportunities.append(o)


def _references(session: Session, out: NicheIdeas, group) -> None:
    _, hits = _niche_hits(session, out.cat, group)
    shown = _shown_channels(session, hits)
    out.references = sorted((c for c in shown.values() if c.classification in REFERENCE_CLASSES),
                            key=lambda c: (c.title or "").casefold())
    rows = niche_videos(session, out.cat, group, window="all", sort="views")
    out.packaging = [r for r in rows if r.views is not None][:MAX_PACKAGING]


def niche_ideas(session: Session, cat: Category, group=None) -> NicheIdeas:
    out = NicheIdeas(cat)
    pairs = _seed_pairs(cat)
    _keywords(session, out, [s for s, _ in pairs][:MAX_SEEDS], group)
    _opportunities(session, out, pairs, group)
    _references(session, out, group)
    if len(pairs) > MAX_SEEDS:
        out.notes.append(f"Keywords come from the first {MAX_SEEDS} of {len(pairs)} seeds, to keep the page quick.")
    return out
