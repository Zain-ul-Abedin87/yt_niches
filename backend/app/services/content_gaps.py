"""Content gap intelligence (Phase 4): what other channels in your research cover, what your uploads already
cover, and what you saved but haven't made. Built on keyword_families (topic families of a group), the video
ideas you saved (opportunities) and your own stored uploads. Stored rows only; no API or AI call.

Words used on purpose: a topic with no matching upload of yours is "not covered by your stored uploads", never
"proven demand". Matching is on words in stored titles and descriptions, so an upload that covers a topic in other
words is missed (stated on the page). Recommendations are written by rules in plain words and never copy a
competitor title; competitor titles are shown only as references.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Channel, Opportunity, ResearchGroup, Video
from . import keyword_families as KF
from . import text_match
from .daily_ideas import near_same

LIMITATIONS = (
    "Matching uses words in stored titles and descriptions; an upload that covers a topic in other words is missed.",
    "A topic your uploads don't cover is a research lead, not proof that viewers want it. This app has no search "
    "volume, demand, CTR or revenue figures.",
    "Only channels inside this research group are compared, and stored YouTube data is deleted after 30 days.",
)
OPEN_STATUSES = ("proposed", "researching", "approved")


@dataclass
class GapRow:
    family: KF.Family
    status: str                    # none | partly | covered
    recommendation: str
    saved_idea: Opportunity | None = None


@dataclass
class SeriesRow:
    phrase: str
    own_videos: list[Video]
    follow_ups: list[str]


@dataclass
class GapReport:
    group: ResearchGroup | None
    owned: list[Channel]
    uncovered: list[GapRow] = field(default_factory=list)
    partly: list[GapRow] = field(default_factory=list)
    covered: list[GapRow] = field(default_factory=list)
    unpublished: list[Opportunity] = field(default_factory=list)
    series: list[SeriesRow] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    limitations: tuple[str, ...] = LIMITATIONS


def _recommend(f: KF.Family, status: str, fmt: str) -> str:
    phrase = (f.observed[0].phrase if f.observed else f.name)
    style = {"faceless": "a faceless explainer (voice-over, B-roll and on-screen text)",
             "on_camera": "an on-camera breakdown"}.get(fmt, "your usual format")
    if status == "none":
        return (f"Research lead: {f.channels} other channels use \u201c{phrase}\u201d and none of your stored uploads "
                f"do. Watch the references, find what they leave out, and plan {style} with your own angle.")
    if status == "partly":
        return ("You have touched this once. Consider a follow-up that goes deeper on the part the references "
                "cover and you don't.")
    return "Already covered by several of your uploads; a new video here risks overlapping with them."


def _series(own: list[Video]) -> list[SeriesRow]:
    """Phrases two or more of your own uploads share: a running series, with follow-up angles written by rules."""
    by: dict[tuple, list[Video]] = {}
    for v in own:
        for ph in KF._phrases_of(v.title):
            by.setdefault(ph, []).append(v)
    out, used = [], set()
    for ph, vs in sorted(by.items(), key=lambda kv: (-len(kv[1]), -len(kv[0]), kv[0])):
        if len(vs) < 2 or any(set(ph) <= u for u in used):
            continue
        used.add(frozenset(ph))
        shown = " ".join(KF._display(w, [v.title for v in vs]) for w in ph)
        if KF.is_junk(shown):
            continue
        out.append(SeriesRow(shown, vs[:5], [f"{shown}: the mistakes people make", f"{shown}: questions viewers ask",
                                             f"{shown} compared: what changed since your last video"]))
        if len(out) >= 6:
            break
    return out


def report(session: Session, group: ResearchGroup | None, *, owned_channel: Channel | None = None,
           fmt: str = "faceless") -> GapReport:
    from . import groups as G
    owned = [owned_channel] if owned_channel is not None else G.owned_channels(session, group)
    rep = GapReport(group=group, owned=owned)
    fams = KF.group_topic_families(session, group)
    if owned_channel is not None:
        own = list(session.scalars(select(Video).where(Video.channel_id == owned_channel.id)
                                   .order_by(Video.published_at.desc()).limit(KF.SCAN_TITLES)))
        for f in fams:
            f.own_matches = KF._own_matching(own, [text_match._stem(f.name.lower())])[:5]
    else:
        own = KF._own_titles(session, group)
    stmt = select(Opportunity).where(Opportunity.status.in_(OPEN_STATUSES), Opportunity.published_video_id.is_(None))
    stmt = stmt.where(Opportunity.group_id == group.id) if group is not None else stmt.where(Opportunity.group_id.is_(None))
    rep.unpublished = list(session.scalars(stmt.order_by(Opportunity.updated_at.desc())))
    all_ideas = list(session.scalars(select(Opportunity).where(
        Opportunity.group_id == group.id if group is not None else Opportunity.group_id.is_(None))))
    for f in fams:
        st = f.coverage
        saved = next((o for o in all_ideas if any(near_same(o.title, p.phrase) for p in f.observed)), None)
        row = GapRow(f, st, _recommend(f, st, fmt), saved)
        {"none": rep.uncovered, "partly": rep.partly, "covered": rep.covered}[st].append(row)
    rep.series = _series(own)
    if not owned:
        rep.notes.append("No channel of yours is in this research group, so nothing can be compared with your "
                         "uploads. Add your channel on My channels.")
    elif not own:
        rep.notes.append("No upload of your channel is stored yet (a new channel, or not collected). Every topic "
                         "will read as not covered until uploads are collected.")
    if not fams:
        rep.notes.append("Too little stored evidence: no wording is shared by two or more other channels in this "
                         "group yet. A saved search would add channels; it uses quota only when you run it.")
    return rep
