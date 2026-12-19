"""Research alerts and the notification centre (Phase 4). In-app only: nothing is e-mailed, texted or pushed.

The existing alerts table gains a dedupe key, a category, a research group and an owned channel. refresh_alerts
looks at what is stored and adds a notice once per fact (the dedupe key), so calling it again never doubles a
notice. It reads stored rows only: no YouTube call, no AI call.

Categories: upload (a followed channel published), research (a watch item stored new results), review
(discovered channels wait for your review), collection (a watch run failed, or a scheduled item is overdue),
stale (watched research is more than a week old), quota (today's YouTube budget is mostly used), ai_budget
(the Claude budget is near or at its limit) and idea (a saved video idea has waited two weeks).
Preferences switch categories off per research group; a switched-off category adds nothing new.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..collectors.quota import quota_day
from ..config import Settings
from ..models import (
    Alert, AppSetting, Channel, ChannelGroupLink, ChannelLabel, Opportunity, ResearchGroup, Video, WatchItem, utcnow,
)
from . import watchlist as W

CATEGORIES = {
    "upload": "New competitor uploads",
    "research": "New research results",
    "review": "Research to review",
    "collection": "Failed or overdue collections",
    "stale": "Stale research",
    "quota": "YouTube quota",
    "ai_budget": "AI budget",
    "idea": "Saved ideas waiting",
}
LEGACY_CATEGORY = {"new_channel": "review"}
UPLOAD_LOOKBACK = timedelta(days=7)      # a newly collected upload counts as news when published within a week
IDEA_WAIT = timedelta(days=14)
QUOTA_WARN = 0.8
PREFS_KEY = "alerts:prefs:"


def _aware(ts):
    if ts is None:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def category_of(a: Alert) -> str:
    return a.category or LEGACY_CATEGORY.get(a.alert_type, "research")


# ----------------------------------------------------------------------------- preferences
def load_prefs(session: Session, group: ResearchGroup | None) -> dict[str, bool]:
    row = session.get(AppSetting, PREFS_KEY + W.group_key(group))
    prefs = {k: True for k in CATEGORIES}
    if row is not None and row.value:
        try:
            for k, v in json.loads(row.value).items():
                if k in prefs:
                    prefs[k] = bool(v)
        except (ValueError, AttributeError):
            pass
    return prefs


def save_prefs(session: Session, group: ResearchGroup | None, enabled: set[str]) -> dict[str, bool]:
    prefs = {k: k in enabled for k in CATEGORIES}
    key = PREFS_KEY + W.group_key(group)
    row = session.get(AppSetting, key) or AppSetting(key=key)
    row.value = json.dumps(prefs)
    session.merge(row)
    return prefs


# ----------------------------------------------------------------------------- adding
def _add(session: Session, *, key: str, category: str, message: str, group: ResearchGroup | None = None,
         group_id: int | None = None, channel_id: int | None = None, owned_channel_id: int | None = None,
         watch_item_id: int | None = None, link: str | None = None, prefs: dict | None = None) -> bool:
    """Add one notice unless its key exists already or its category is switched off. True when added."""
    if prefs is not None and not prefs.get(category, True):
        return False
    if session.scalar(select(Alert.id).where(Alert.dedupe_key == key)) is not None:
        return False
    gid = group.id if group is not None else group_id
    a = Alert(alert_type=category, category=category, message=message[:1000], dedupe_key=key[:200],
              group_id=gid, channel_id=channel_id, owned_channel_id=owned_channel_id,
              watch_item_id=watch_item_id, link=(link or "")[:512] or None, delivered_via="in_app")
    try:
        with session.begin_nested():
            session.add(a)
            session.flush()
    except IntegrityError:      # the same notice raced in from another run
        return False
    return True


def _groups(session: Session) -> list[ResearchGroup | None]:
    return [*session.scalars(select(ResearchGroup).order_by(ResearchGroup.id)), None]


def refresh_alerts(session: Session, settings: Settings, now: datetime | None = None) -> int:
    """Add the notices stored facts call for. Returns how many were added. Safe to call any number of times."""
    now = now or utcnow()
    added = 0
    for group in _groups(session):
        prefs = load_prefs(session, group)
        gkey = W.group_key(group)
        q = f"?group={gkey}" if gkey else ""
        for item in W.items(session, group):
            st = W.status(session, item, settings, now)
            # Newly collected uploads of a followed channel.
            if item.kind == "channel" and item.channel_id:
                since = _aware(item.created_at) or now
                for v in session.scalars(select(Video).where(Video.channel_id == item.channel_id)
                                         .order_by(Video.published_at.desc()).limit(50)):
                    seen, pub = _aware(v.first_seen_at), _aware(v.published_at)
                    if seen is None or seen < since or pub is None or now - pub > UPLOAD_LOOKBACK:
                        continue
                    added += _add(session, key=f"upload:{gkey}:{v.youtube_video_id}", category="upload",
                                  group=group, channel_id=item.channel_id, owned_channel_id=item.owned_channel_id,
                                  watch_item_id=item.id, prefs=prefs, link=f"/watchlist/uploads{q}",
                                  message=f"{item.label} published a video on {pub:%Y-%m-%d %H:%M} UTC; it was "
                                          f"collected on {seen:%Y-%m-%d %H:%M} UTC.")
            # New research results from the last run of a keyword, topic, niche or saved search.
            if item.kind != "channel" and item.last_success_at and (item.last_new_results or 0) > 0:
                at = _aware(item.last_success_at)
                added += _add(session, key=f"research:{item.id}:{at.isoformat(timespec='seconds')}",
                              category="research", group=group, watch_item_id=item.id, prefs=prefs,
                              owned_channel_id=item.owned_channel_id, link=f"/watchlist{q}#w{item.id}",
                              message=f"{item.last_new_results} new stored result(s) for {st.kind_label.lower()} "
                                      f"\u201c{item.label}\u201d (collected {at:%Y-%m-%d %H:%M} UTC).")
            # Failed run.
            if item.last_error and item.last_attempt_at:
                at = _aware(item.last_attempt_at)
                paused = " It is paused now; resume it when the cause is fixed." if item.paused else ""
                added += _add(session, key=f"failed:{item.id}:{at.isoformat(timespec='seconds')}:{item.consecutive_failures}",
                              category="collection", group=group, watch_item_id=item.id, prefs=prefs,
                              link=f"/watchlist{q}#w{item.id}",
                              message=f"Collecting \u201c{item.label}\u201d failed on {at:%Y-%m-%d %H:%M} UTC: "
                                      f"{item.last_error[:200]}.{paused}")
            # Overdue: scheduled, due for more than a day, and not paused.
            nxt = st.next_due
            if nxt is not None and now - nxt > timedelta(days=1):
                added += _add(session, key=f"overdue:{item.id}:{nxt:%Y-%m-%d}", category="collection",
                              group=group, watch_item_id=item.id, prefs=prefs, link=f"/watchlist{q}#w{item.id}",
                              message=f"\u201c{item.label}\u201d was due on {nxt:%Y-%m-%d} and has not been collected. "
                                      "Scheduled watching only runs when it is switched on and your PC is on.")
            # Stale research.
            if st.fresh_key == "stale":
                week = now.strftime("%G-W%V")
                added += _add(session, key=f"stale:{item.id}:{week}", category="stale", group=group,
                              watch_item_id=item.id, prefs=prefs, link=f"/watchlist{q}#w{item.id}",
                              message=f"Research for \u201c{item.label}\u201d is {st.fresh_text.lower()}. "
                                      "Run it when you have quota to spare, or pause it.")
        # Discovered channels waiting for review in this group.
        if group is not None:
            pending = session.scalars(select(ChannelLabel.channel_id).join(
                ChannelGroupLink, ChannelGroupLink.channel_id == ChannelLabel.channel_id).where(
                ChannelLabel.label == "pending_review", ChannelGroupLink.group_id == group.id)).all()
            n = len(set(pending))
            if n:
                added += _add(session, key=f"review:{gkey}:{now:%Y-%m-%d}", category="review", group=group,
                              prefs=prefs, link=f"/emerging{q}",
                              message=f"{n} discovered channel(s) in {group.name} wait for your review.")
        # Saved ideas waiting two weeks.
        stmt = select(Opportunity).where(Opportunity.status.in_(("proposed", "researching")))
        stmt = stmt.where(Opportunity.group_id == group.id) if group is not None else stmt.where(
            Opportunity.group_id.is_(None))
        for o in session.scalars(stmt):
            upd = _aware(o.updated_at) or _aware(o.created_at)
            if upd and now - upd > IDEA_WAIT:
                added += _add(session, key=f"idea:{o.id}:{o.status}:{upd:%Y-%m-%d}", category="idea",
                              group=group, prefs=prefs, link=f"/opportunities/{o.id}",
                              message=f"Your saved idea \u201c{o.title[:80]}\u201d has been {o.status} for "
                                      f"{(now - upd).days} days. Plan it, move it on or reject it.")
    # Whole-tool notices (no group): quota and AI budget.
    from .watch_scheduler import units_used_today
    used = units_used_today(session, now)
    if settings.daily_quota_budget and used >= settings.daily_quota_budget * QUOTA_WARN:
        added += _add(session, key=f"quota:{quota_day(now)}", category="quota", link="/quota",
                      prefs=load_prefs(session, None),
                      message=f"{used} of today's {settings.daily_quota_budget} YouTube quota units are used. "
                              "Runs stop at the budget.")
    try:
        from .ai_finops import budget_alerts
        for b in budget_alerts(settings, now):
            if settings.ai_assistant_enabled or b.level != "stop" or b.limit > 0:
                added += _add(session, key=f"ai:{b.period}:{now:%Y-%m-%d}:{b.level}", category="ai_budget",
                              link="/assistant", prefs=load_prefs(session, None), message=b.message)
    except Exception:  # the AI ledger is optional; a missing ledger must never block alerts
        pass
    return added


# ----------------------------------------------------------------------------- reading and changing
@dataclass
class AlertRow:
    alert: Alert
    category: str
    category_label: str
    link: str


def _scope(stmt, session: Session, group: ResearchGroup | None, owned_channel_id: int | None):
    if group is not None:
        from ..api import group_scope as GS
        ids = GS.channel_ids(session, group) or {-1}
        stmt = stmt.where(or_(Alert.group_id == group.id,
                              (Alert.group_id.is_(None) & Alert.channel_id.in_(ids)),
                              (Alert.group_id.is_(None) & Alert.channel_id.is_(None) &
                               Alert.category.in_(("quota", "ai_budget")))))
    if owned_channel_id:
        stmt = stmt.where(or_(Alert.owned_channel_id.is_(None), Alert.owned_channel_id == owned_channel_id))
    return stmt


def list_alerts(session: Session, group: ResearchGroup | None, *, category: str = "", unread_only: bool = False,
                include_dismissed: bool = False, owned_channel_id: int | None = None, limit: int = 200) -> list[AlertRow]:
    stmt = _scope(select(Alert), session, group, owned_channel_id)
    if not include_dismissed:
        stmt = stmt.where(Alert.dismissed_at.is_(None))
    if unread_only:
        stmt = stmt.where(Alert.read_at.is_(None))
    rows = []
    for a in session.scalars(stmt.order_by(Alert.created_at.desc(), Alert.id.desc()).limit(limit * 2)):
        cat = category_of(a)
        if category and cat != category:
            continue
        link = a.link or (f"/channels/{a.channel_id}" if a.channel_id else "/alerts")
        if not link.startswith("/") or link.startswith("//") or "\\" in link:   # only app paths, never outside
            link = "/alerts"
        rows.append(AlertRow(a, cat, CATEGORIES.get(cat, cat), link))
        if len(rows) >= limit:
            break
    return rows


def unread_count(session: Session, group: ResearchGroup | None, owned_channel_id: int | None = None) -> int:
    return len(list_alerts(session, group, unread_only=True, owned_channel_id=owned_channel_id, limit=500))


def _owned(session: Session, ids: list[int], group: ResearchGroup | None) -> list[Alert]:
    allowed = {r.alert.id for r in list_alerts(session, group, include_dismissed=True, limit=5000)}
    return [a for a in session.scalars(select(Alert).where(Alert.id.in_(ids or [-1]))) if a.id in allowed]


def mark_read(session: Session, ids: list[int], group: ResearchGroup | None) -> int:
    n = 0
    for a in _owned(session, ids, group):
        if a.read_at is None:
            a.read_at = utcnow()
            n += 1
    return n


def mark_all_read(session: Session, group: ResearchGroup | None) -> int:
    return mark_read(session, [r.alert.id for r in list_alerts(session, group, unread_only=True, limit=5000)], group)


def dismiss(session: Session, ids: list[int], group: ResearchGroup | None) -> int:
    n = 0
    for a in _owned(session, ids, group):
        if a.dismissed_at is None:
            a.dismissed_at = utcnow()
            a.read_at = a.read_at or utcnow()
            n += 1
    return n
