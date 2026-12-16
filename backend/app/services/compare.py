"""Raw side-by-side comparison of 2 to 5 channels the owner picks.

Each column is one channel, in the order the owner picked them. It shows the channel's
own public fields, its raw public figures from one stored observation (with the time it
was collected), and its most recent stored uploads with their raw figures.

Nothing is computed between channels or between dates: no differences, ratios,
averages, per-day figures, upload frequency, counts of stored rows, rankings or scores
(Developer Policies III.E.4.h; docs/POLICY_COMPLIANCE.md row 47). Columns are never
re-ordered by any figure.

"As of" picks, for every channel and video, the newest observation collected on or before
the end of that UTC day, so the columns show values from (about) the same date. It's a
choice of which stored raw value to show, not a calculation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Channel, ChannelSnapshot, Video, VideoSnapshot

MIN_CHANNELS, MAX_CHANNELS = 2, 5
MAX_UPLOADS = 25


class CompareError(ValueError):
    pass


@dataclass
class UploadRow:
    video: Video
    snapshot: VideoSnapshot | None


@dataclass
class ChannelColumn:
    channel: Channel
    snapshot: ChannelSnapshot | None
    uploads: list[UploadRow] = field(default_factory=list)


def parse_ids(raw: list[str] | str | None) -> list[int]:
    """'3,7' or ['3', '7'] -> [3, 7], keeping the owner's order and dropping repeats."""
    if raw is None:
        return []
    parts = raw.split(",") if isinstance(raw, str) else [p for r in raw for p in str(r).split(",")]
    out: list[int] = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if not p.isdigit():
            raise CompareError(f"{p!r} is not a channel number")
        if int(p) not in out:
            out.append(int(p))
    return out


def _cutoff(as_of: date | None) -> datetime | None:
    if as_of is None:
        return None
    return datetime.combine(as_of + timedelta(days=1), time.min, tzinfo=timezone.utc)


def _newest(session: Session, model, column, value, cutoff: datetime | None):
    stmt = select(model).where(column == value)
    if cutoff is not None:
        stmt = stmt.where(model.collected_at < cutoff)
    return session.scalar(stmt.order_by(model.collected_at.desc()).limit(1))


def compare_channels(session: Session, channel_ids: list[int], uploads: int = 10,
                     as_of: date | None = None) -> list[ChannelColumn]:
    if not MIN_CHANNELS <= len(channel_ids) <= MAX_CHANNELS:
        raise CompareError(f"Pick {MIN_CHANNELS} to {MAX_CHANNELS} channels to compare.")
    uploads = max(0, min(MAX_UPLOADS, uploads))
    cutoff = _cutoff(as_of)
    cols: list[ChannelColumn] = []
    for cid in channel_ids:
        ch = session.get(Channel, cid)
        if ch is None:
            raise CompareError(f"Channel {cid} not found.")
        col = ChannelColumn(channel=ch, snapshot=_newest(session, ChannelSnapshot, ChannelSnapshot.channel_id,
                                                         ch.id, cutoff))
        if uploads:
            stmt = select(Video).where(Video.channel_id == ch.id)
            if cutoff is not None:
                stmt = stmt.where(Video.published_at < cutoff)
            for v in session.scalars(stmt.order_by(Video.published_at.desc()).limit(uploads)):
                col.uploads.append(UploadRow(v, _newest(session, VideoSnapshot, VideoSnapshot.video_id, v.id, cutoff)))
        cols.append(col)
    require_same_research(session, [c.channel for c in cols])
    return cols


def require_same_research(session: Session, channels) -> None:
    """Refuse a side-by-side of channels the owner put in different research groups with no group in
    common: unrelated niches are never compared. Enforced here, in the service, so the dashboard, the CLI,
    the API and any later caller get the same rule. Channels in no group yet don't block a comparison."""
    from . import groups as G
    links = G.links_of(session, [c.id for c in channels])
    sets = {c.id: {l.group_id for l in links.get(c.id, [])} for c in channels}
    grouped = [c for c in channels if sets[c.id]]
    if len(grouped) >= 2 and not set.intersection(*(sets[c.id] for c in grouped)):
        names = {g.id: g.name for g in G.list_groups(session)}
        detail = "; ".join(f"{c.title}: {', '.join(sorted(names[i] for i in sets[c.id]))}" for c in grouped)
        raise CompareError("These channels are in different research groups, so they aren't compared. "
                           f"Pick channels from one group. ({detail})")


def comparable_channels(session: Session) -> list[Channel]:
    """Everything that can be picked: owned channels first, then the rest by classification and title.
    Ignored channels are left out."""
    return list(session.scalars(select(Channel).where(Channel.tracking_status != "ignored")
                                .order_by(Channel.is_owned.desc(), Channel.classification, Channel.title)))
