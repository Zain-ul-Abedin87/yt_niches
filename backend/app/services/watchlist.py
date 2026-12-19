"""Watchlists (Phase 4): the niches, sub-niches, competitor channels, keywords, research topics and saved searches a
creator keeps an eye on.

A watch item holds the creator's own words and our own dates only. It points at what the app already has:
a stored channel (collection.py collects it) or a saved search (discovery.py runs it). A niche points at the
saved searches the niche page already maps to it (niche_radar). Nothing here calls YouTube; running is
watch_scheduler.py's job, and only on a press with a quota allowance or with scheduled watching switched on.

Status shown for each item: last successful collection, next scheduled collection, new results the last run
stored, failures, what evidence is stored, the most a run can cost in quota units, and how fresh it is.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    WATCH_KINDS, WATCH_SCHEDULES, Channel, DiscoveryHit, DiscoveryQuery, ResearchGroup, Video, WatchItem, utcnow,
)

KIND_LABELS = {
    "channel": "Competitor channel",
    "keyword": "Keyword",
    "topic": "Research topic",
    "niche": "Niche",
    "sub_niche": "Sub-niche",
    "saved_search": "Saved search",
}
SCHEDULE_EVERY = {"daily": timedelta(days=1), "weekly": timedelta(days=7)}
# Units one run of a channel watch can use: channels.list (1, batched), one playlistItems page (1) and one
# videos.list call (1) for its recent uploads. An upper bound for the default 50 recent uploads.
CHANNEL_RUN_UNITS = 3
MAX_FAILURES = 3          # after this many failed runs in a row, scheduled watching pauses the item
STALE_AFTER = timedelta(days=7)
AGEING_AFTER = timedelta(days=1)
MAX_LABEL = 120
MAX_ITEMS_PER_GROUP = 200


class WatchError(ValueError):
    pass


def _aware(ts: datetime | None) -> datetime | None:
    if ts is None:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def normalize(text: str) -> str:
    """Key for duplicate checks: lower case, single spaces, no surrounding punctuation."""
    t = " ".join((text or "").lower().split())
    return re.sub(r"^[\W_]+|[\W_]+$", "", t)[:200]


def group_key(group: ResearchGroup | None) -> str:
    return group.slug if group is not None else ""


# ----------------------------------------------------------------------------- adding and changing
def _find_channel(session: Session, ref: str) -> Channel | None:
    ref = (ref or "").strip()
    if not ref:
        return None
    if ref.isdigit():
        return session.get(Channel, int(ref))
    handle = ref.rsplit("/", 1)[-1].lstrip("@").lower()
    if ref.startswith("UC") and len(ref) >= 20:
        return session.scalar(select(Channel).where(Channel.youtube_channel_id == ref))
    return session.scalar(select(Channel).where(func.lower(Channel.handle).in_([handle, "@" + handle])))


def add_item(session: Session, *, kind: str, value: str, group: ResearchGroup | None,
             owned_channel: Channel | None = None, schedule: str = "manual", niche: str | None = None,
             note: str | None = None, create_search: bool = True) -> WatchItem:
    """Add one watch item. Refuses an empty value, an unknown kind or schedule, a channel that is not stored,
    your own channel as a competitor, and a duplicate of an item already in this research group (WatchError)."""
    from . import niche_radar as NR
    from .discovery import InvalidQuery, add_query

    if kind not in WATCH_KINDS:
        raise WatchError(f"Choose what to watch: {', '.join(WATCH_KINDS)}.")
    if schedule not in WATCH_SCHEDULES:
        raise WatchError(f"Schedule must be one of: {', '.join(WATCH_SCHEDULES)}.")
    value = " ".join((value or "").split())
    if not value:
        raise WatchError("Type what to watch first.")
    gkey = group_key(group)
    if session.scalar(select(func.count(WatchItem.id)).where(WatchItem.group_key == gkey)) >= MAX_ITEMS_PER_GROUP:
        raise WatchError(f"This research group already watches {MAX_ITEMS_PER_GROUP} things; remove some first.")
    item = WatchItem(group_id=group.id if group else None, group_key=gkey, kind=kind, schedule=schedule,
                     owned_channel_id=owned_channel.id if owned_channel else None,
                     note=(note or "").strip()[:500] or None, paused=False, consecutive_failures=0)
    if kind == "channel":
        ch = _find_channel(session, value)
        if ch is None:
            raise WatchError("That channel isn't stored yet. Look it up on Research first (it costs quota and "
                             "runs only when you press it), then follow it here.")
        if ch.is_owned:
            raise WatchError(f"{ch.title} is your own channel. Follow competitor channels here; your own "
                             "uploads are compared automatically.")
        item.channel_id, item.target_key, item.label = ch.id, ch.youtube_channel_id, ch.title[:MAX_LABEL]
    elif kind == "saved_search":
        q = session.get(DiscoveryQuery, int(value)) if value.isdigit() else session.scalar(
            select(DiscoveryQuery).where(func.lower(DiscoveryQuery.query_text) == value.lower()))
        if q is None:
            raise WatchError("No saved search with that number or wording.")
        item.query_id, item.target_key, item.label = q.id, f"q{q.id}", q.query_text[:MAX_LABEL]
    elif kind == "niche":
        cat = NR.get_category(session, value) or NR.get_category(session, NR.slugify(value))
        if cat is None:
            raise WatchError("No niche with that name in Explore Niches. Add it there first, or watch a keyword.")
        item.niche_slug, item.target_key, item.label = cat.slug, cat.slug, cat.name[:MAX_LABEL]
    else:   # keyword, topic, sub_niche: the creator's own words, backed by a saved search that runs nothing now
        key = normalize(value)
        if len(key) < 2:
            raise WatchError("That is too short to watch.")
        item.target_key, item.label = key, value[:MAX_LABEL]
        if niche:
            item.niche_slug = NR.slugify(niche)[:96]
        if create_search:
            try:
                q, _ = add_query(session, value, niche=niche or None, schedule="manual",
                                 group=group.slug if group else None)
            except InvalidQuery as exc:
                raise WatchError(str(exc)) from exc
            item.query_id = q.id
    dup = session.scalar(select(WatchItem).where(WatchItem.group_key == gkey, WatchItem.kind == kind,
                                                 WatchItem.target_key == item.target_key))
    if dup is not None:
        raise WatchError(f"You already watch {KIND_LABELS[kind].lower()} \u201c{dup.label}\u201d in this research group.")
    session.add(item)
    session.flush()
    return item


def get_item(session: Session, item_id: int, group: ResearchGroup | None) -> WatchItem:
    """The item, only when it belongs to this research group (or 'no group' when none is chosen)."""
    it = session.get(WatchItem, item_id)
    if it is None or it.group_key != group_key(group):
        raise WatchError("That watch item isn't in this research group.")
    return it


def set_paused(item: WatchItem, paused: bool) -> None:
    item.paused = paused
    if not paused:
        item.consecutive_failures = 0


def set_schedule(item: WatchItem, schedule: str) -> None:
    if schedule not in WATCH_SCHEDULES:
        raise WatchError(f"Schedule must be one of: {', '.join(WATCH_SCHEDULES)}.")
    item.schedule = schedule


def remove(session: Session, item: WatchItem) -> None:
    session.delete(item)


def items(session: Session, group: ResearchGroup | None, *, include_paused: bool = True) -> list[WatchItem]:
    stmt = select(WatchItem).where(WatchItem.group_key == group_key(group))
    if not include_paused:
        stmt = stmt.where(WatchItem.paused.is_(False))
    return list(session.scalars(stmt.order_by(WatchItem.kind, WatchItem.label)))


# ----------------------------------------------------------------------------- what an item covers
def queries_of(session: Session, item: WatchItem) -> list[DiscoveryQuery]:
    """The saved searches a watch item runs: its own, or for a niche the searches its niche page maps to it."""
    if item.kind == "channel":
        return []
    if item.kind == "niche":
        from . import niche_radar as NR
        cat = NR.get_category(session, item.niche_slug or "")
        if cat is None:
            return []
        group = session.get(ResearchGroup, item.group_id) if item.group_id else None
        return [q for q in NR._queries_for(session, cat, group) if q.enabled and q.created_by == "user"]
    q = session.get(DiscoveryQuery, item.query_id) if item.query_id else None
    return [q] if q is not None else []


def next_due(item: WatchItem) -> datetime | None:
    """When scheduled watching would next run it: None when manual or paused."""
    if item.paused or item.schedule not in SCHEDULE_EVERY:
        return None
    last = _aware(item.last_success_at) or _aware(item.last_attempt_at)
    return (last + SCHEDULE_EVERY[item.schedule]) if last else _aware(item.created_at)


def is_due(item: WatchItem, now: datetime) -> bool:
    nxt = next_due(item)
    return nxt is not None and now >= nxt


def freshness(item: WatchItem, now: datetime) -> tuple[str, str]:
    """(key, words): fresh (under a day), ageing (under a week), stale, or never collected."""
    last = _aware(item.last_success_at)
    if last is None:
        return "never", "Never collected"
    age = now - last
    if age < AGEING_AFTER:
        return "fresh", "Fresh (under a day old)"
    if age < STALE_AFTER:
        return "ageing", f"{age.days} day{'s' if age.days != 1 else ''} old"
    return "stale", f"Stale: {age.days} days old"


def estimate_units(session: Session, item: WatchItem, settings) -> tuple[int, int]:
    """(search units, other units): the most one run of this item can use. Same unit costs as niche_refresh."""
    if item.kind == "channel":
        return 0, CHANNEL_RUN_UNITS
    qs = queries_of(session, item)
    pages = sum(math.ceil(max(1, min(50, q.max_results or 25)) / 50) for q in qs)
    return len(qs) * settings.search_unit_cost, pages * 2


@dataclass
class ItemStatus:
    item: WatchItem
    kind_label: str
    fresh_key: str
    fresh_text: str
    last_success: datetime | None
    next_due: datetime | None
    due_now: bool
    search_units: int
    other_units: int
    evidence: str
    blocked: str = ""
    queries: list[DiscoveryQuery] = field(default_factory=list)

    @property
    def units(self) -> int:
        return self.search_units + self.other_units


def evidence_text(session: Session, item: WatchItem, queries: list[DiscoveryQuery]) -> str:
    if item.kind == "channel":
        n = session.scalar(select(func.count(Video.id)).where(Video.channel_id == item.channel_id)) or 0
        return f"{n} stored upload{'s' if n != 1 else ''}"
    if not queries:
        return "No saved search linked yet"
    hits = session.scalar(select(func.count(func.distinct(DiscoveryHit.youtube_video_id))).where(
        DiscoveryHit.query_id.in_([q.id for q in queries]))) or 0
    return f"{hits} stored search result{'s' if hits != 1 else ''} from {len(queries)} saved search" \
           f"{'es' if len(queries) != 1 else ''}"


def blocked_reason(session: Session, item: WatchItem, queries: list[DiscoveryQuery]) -> str:
    if item.kind == "channel":
        ch = session.get(Channel, item.channel_id) if item.channel_id else None
        if ch is None:
            return "The channel is no longer stored."
        if not ch.is_enabled:
            return "Tracking is off for this channel. Turn on Track on its channel page so uploads can be collected."
        return ""
    if not queries:
        return ("No saved search is linked to this niche yet. Save one on the niche page."
                if item.kind == "niche" else "No saved search is linked to it, so it can't be collected.")
    return ""


def status(session: Session, item: WatchItem, settings, now: datetime | None = None) -> ItemStatus:
    now = now or utcnow()
    qs = queries_of(session, item)
    su, ou = estimate_units(session, item, settings)
    fk, ft = freshness(item, now)
    return ItemStatus(item=item, kind_label=KIND_LABELS.get(item.kind, item.kind), fresh_key=fk, fresh_text=ft,
                      last_success=_aware(item.last_success_at), next_due=next_due(item),
                      due_now=is_due(item, now), search_units=su, other_units=ou,
                      evidence=evidence_text(session, item, qs), blocked=blocked_reason(session, item, qs),
                      queries=qs)


def statuses(session: Session, group: ResearchGroup | None, settings, now: datetime | None = None) -> list[ItemStatus]:
    now = now or utcnow()
    return [status(session, it, settings, now) for it in items(session, group)]


def followed_channel_ids(session: Session, group: ResearchGroup | None) -> list[int]:
    return [i.channel_id for i in items(session, group) if i.kind == "channel" and i.channel_id]
