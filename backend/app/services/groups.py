"""Research groups: keep each niche's research apart, even when the same owner runs both.

A research group (firearms-survival, technology, any group the owner adds later) collects
owned channels, competitors, references, searches and topics that belong together.

Rules
- Membership is an explicit link (ChannelGroupLink), made by the owner: by pressing a button,
  by marking a competitor of one of their channels, by adding a suggestion from a group's list,
  or by the Phase 2 migration from the owner's own earlier records. It is never inferred from a
  channel's name, title or language.
- An owned channel only ever has the role "owned". It can never be a competitor or reference,
  in any group. The owner's three channel IDs in config/channel_profiles.json count as owned even
  when an older database row still says otherwise (before `fix-ownership --apply`).
- A channel may sit in several groups, one explicit link each.
- Every change writes a ChannelReviewEvent row; nothing earlier is overwritten.
- "All research" never adds rows of different groups into one total: lists stay row by row and
  each row carries its group labels.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import Session

from ..config import REPO_ROOT
from ..models import (
    AUTO_LABELS, GROUP_ROLES, REVIEW_LABELS, Channel, ChannelGroupLink, ChannelLabel, ChannelReviewEvent, ChannelTag,
    DiscoveryEvent, ResearchGroup, utcnow,
)

DEFAULT_GROUPS = (
    ("firearms-survival", "Firearms / Survival",
     "Firearms, handguns, rifles, airguns, crossbows, survival equipment, bushcraft and outdoor survival. "
     "Owned channels: Survival Pulse Zone and The Survival Legacy."),
    ("technology", "Technology",
     "AI, AI tools, software development, programming, mobile apps, consumer tech and tech products. "
     "Owned channel: FuturesTech."),
)
# Niche names the owner used before groups existed (lower case) -> group. Used by the migration
# and by `groups repair`; a niche typed later is never assigned to a group by its name.
LEGACY_NICHE_TO_GROUP = {
    "firearms-survival": "firearms-survival", "firearms": "firearms-survival", "survival": "firearms-survival",
    "bushcraft": "firearms-survival", "technology": "technology", "tech": "technology",
}
SCOPE_ALL = "all"
COMPETITOR_ROLES = ("competitor", "reference")
GROUP_ROLES_EXTERNAL = ("competitor", "reference", "research")
CLASSIFICATION_ROLE = {"direct_competitor": "competitor", "niche_competitor": "competitor",
                       "emerging_competitor": "competitor", "creative_reference": "reference",
                       "thumbnail_reference": "reference", "inspiration": "reference"}
LABEL_TEXT = {
    "newly_discovered": "Newly discovered", "pending_review": "Pending review", "small_channel": "Small channel",
    "established_channel": "Established channel", "potential_emerging": "Potential emerging channel",
    "not_relevant": "Not relevant", "likely_off_topic": "Likely off topic", "confirmed_competitor": "Confirmed competitor",
    "creative_reference": "Creative reference", "growth_status_unknown": "Growth status unknown",
}
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{1,63}")


class GroupError(ValueError):
    pass


# ---- groups --------------------------------------------------------------------
def ensure_default_groups(session: Session) -> None:
    """The migration seeds these; this covers databases built without it (tests, create_all). Not in a tester
    copy: it holds only the groups the owner shared with that tester, and must not grow the others back."""
    from ..config import get_settings
    if get_settings().tester_name:
        return
    have = set(session.scalars(select(ResearchGroup.slug)))
    for slug, name, desc in DEFAULT_GROUPS:
        if slug not in have:
            session.add(ResearchGroup(slug=slug, name=name, description=desc, created_by="system"))
    session.flush()


def list_groups(session: Session) -> list[ResearchGroup]:
    return list(session.scalars(select(ResearchGroup).order_by(ResearchGroup.id)))


def get_group(session: Session, ref: str | int | ResearchGroup | None) -> ResearchGroup:
    if isinstance(ref, ResearchGroup):
        return ref
    text = str(ref or "").strip()
    if not text or text == SCOPE_ALL:
        raise GroupError("choose a research group")
    g = session.get(ResearchGroup, int(text)) if text.isdigit() else session.scalar(
        select(ResearchGroup).where(ResearchGroup.slug == text.lower()))
    if g is None and text.lower() in {d[0] for d in DEFAULT_GROUPS}:
        ensure_default_groups(session)
        g = session.scalar(select(ResearchGroup).where(ResearchGroup.slug == text.lower()))
    if g is None:
        raise GroupError(f"No research group {text!r}. Existing: {', '.join(x.slug for x in list_groups(session)) or 'none'}")
    return g


def resolve_scope(session: Session, value: str | int | None) -> ResearchGroup | None:
    """'' / None / 'all' -> None (all research); otherwise the group (unknown slug -> GroupError)."""
    if value is None or str(value).strip() in ("", SCOPE_ALL):
        return None
    return get_group(session, value)


def create_group(session: Session, slug: str, name: str, description: str | None = None,
                 created_by: str = "user") -> ResearchGroup:
    slug = (slug or "").strip().lower()
    name = " ".join((name or "").split())
    if not _SLUG.fullmatch(slug) or slug == SCOPE_ALL:
        raise GroupError("Group id: 2-64 characters, lower-case letters, digits and hyphens (e.g. personal-finance).")
    if not name or len(name) > 128:
        raise GroupError("Group name: 1-128 characters.")
    if session.scalar(select(ResearchGroup).where(ResearchGroup.slug == slug)):
        raise GroupError(f"A group {slug!r} already exists.")
    g = ResearchGroup(slug=slug, name=name, description=(description or "").strip() or None, created_by=created_by)
    session.add(g)
    session.flush()
    return g


# ---- owner's own channels --------------------------------------------------------
@lru_cache(maxsize=4)
def _config_owned(path: str) -> dict[str, str]:
    try:
        data = json.loads(open(path, encoding="utf-8").read())
    except (OSError, ValueError):
        return {}
    out = {}
    for e in data.get("channels", []):
        cid = e.get("expected_channel_id")
        if e.get("classification") == "owned" and cid:
            out[cid] = LEGACY_NICHE_TO_GROUP.get((e.get("niche") or "").lower(), "")
    return out


def configured_owned_ids(path=None) -> dict[str, str]:
    """Channel ID -> group slug for the owner's channels listed in config/channel_profiles.json."""
    return _config_owned(str(path or REPO_ROOT / "config" / "channel_profiles.json"))


def is_owners_channel(ch: Channel) -> bool:
    return bool(ch.is_owned) or ch.youtube_channel_id in configured_owned_ids()


# ---- history -----------------------------------------------------------------------
def log_event(session: Session, ch: Channel, field_name: str, old, new, *, group: ResearchGroup | None = None,
              reason: str | None = None, by: str = "user") -> None:
    session.add(ChannelReviewEvent(
        channel_id=ch.id, field=field_name, old_value=None if old is None else str(old)[:256],
        new_value=None if new is None else str(new)[:256], group_id=group.id if group else None,
        reason=reason, changed_by=by, changed_at=utcnow()))


def history(session: Session, channel_id: int, limit: int = 100) -> list[ChannelReviewEvent]:
    return list(session.scalars(select(ChannelReviewEvent).where(ChannelReviewEvent.channel_id == channel_id)
                                .order_by(ChannelReviewEvent.changed_at.desc(), ChannelReviewEvent.id.desc())
                                .limit(limit)))


# ---- owner's free-form tags (master prompt P3) -----------------------------------
TAG_MAX = 48


def _clean_tag(tag: str) -> str:
    t = " ".join((tag or "").split()).lower()
    if not t:
        raise GroupError("a tag can't be empty")
    if len(t) > TAG_MAX:
        raise GroupError(f"a tag can be at most {TAG_MAX} characters")
    return t


def add_tag(session: Session, ch: Channel, tag: str, *, group: ResearchGroup | None, by: str = "user") -> bool:
    """Adds your tag to a channel in one research group (None = no group). Returns False if it was already
    there. Owned channels can't be tagged: they are never competitors."""
    if is_owners_channel(ch):
        raise GroupError("your own channels can't be tagged as research channels")
    t = _clean_tag(tag)
    gid = group.id if group is not None else None
    exists_ = session.scalar(select(ChannelTag.id).where(
        ChannelTag.channel_id == ch.id, ChannelTag.tag == t,
        ChannelTag.group_id.is_(None) if gid is None else ChannelTag.group_id == gid))
    if exists_ is not None:
        return False
    session.add(ChannelTag(channel_id=ch.id, group_id=gid, tag=t, created_at=utcnow()))
    log_event(session, ch, "tag", None, t, group=group, by=by)
    session.flush()
    return True


def remove_tag(session: Session, ch: Channel, tag: str, *, group: ResearchGroup | None, by: str = "user") -> bool:
    t = _clean_tag(tag)
    gid = group.id if group is not None else None
    row = session.scalar(select(ChannelTag).where(
        ChannelTag.channel_id == ch.id, ChannelTag.tag == t,
        ChannelTag.group_id.is_(None) if gid is None else ChannelTag.group_id == gid))
    if row is None:
        return False
    session.delete(row)
    log_event(session, ch, "tag", t, None, group=group, by=by)
    session.flush()
    return True


def tags_of(session: Session, channel_ids: list[int], group: ResearchGroup | None) -> dict[int, list[str]]:
    """Tags per channel in ONE group (None = only tags set with no group). Other groups' tags never show."""
    if not channel_ids:
        return {}
    gid = group.id if group is not None else None
    rows = session.execute(select(ChannelTag.channel_id, ChannelTag.tag).where(
        ChannelTag.channel_id.in_(channel_ids),
        ChannelTag.group_id.is_(None) if gid is None else ChannelTag.group_id == gid).order_by(ChannelTag.tag))
    out: dict[int, list[str]] = {}
    for cid, t in rows:
        out.setdefault(cid, []).append(t)
    return out


def group_tags(session: Session, group: ResearchGroup | None) -> list[str]:
    gid = group.id if group is not None else None
    return sorted(set(session.scalars(select(ChannelTag.tag).where(
        ChannelTag.group_id.is_(None) if gid is None else ChannelTag.group_id == gid))))


# ---- links ------------------------------------------------------------------------
def link_channel(session: Session, ch: Channel, group, role: str, *, reason: str | None = None,
                 by: str = "user") -> ChannelGroupLink:
    """Explicitly put a channel in a group. Refuses an owner's channel as competitor/reference
    and a non-owned channel as 'owned'. Re-linking with another role keeps history."""
    g = get_group(session, group)
    if role not in GROUP_ROLES:
        raise GroupError(f"role must be one of {GROUP_ROLES}")
    if role == "owned" and not ch.is_owned:
        raise GroupError(f"{ch.title or ch.youtube_channel_id} is not one of your channels, so it can't be "
                         "'owned' in a group. A discovered channel never becomes owned.")
    if role != "owned" and is_owners_channel(ch):
        raise GroupError(f"{ch.title or ch.youtube_channel_id} is one of your own channels; it can't be a "
                         f"{role} in any group.")
    link = session.scalar(select(ChannelGroupLink).where(
        ChannelGroupLink.channel_id == ch.id, ChannelGroupLink.group_id == g.id))
    if link is None:
        link = ChannelGroupLink(channel_id=ch.id, group_id=g.id, role=role, reason=reason, approved_by=by)
        session.add(link)
        log_event(session, ch, "group", None, f"{g.slug}:{role}", group=g, reason=reason, by=by)
    elif link.role != role:
        log_event(session, ch, "group", f"{g.slug}:{link.role}", f"{g.slug}:{role}", group=g, reason=reason, by=by)
        link.role = role
        link.reason = reason or link.reason
    session.flush()
    return link


def unlink_channel(session: Session, ch: Channel, group, *, reason: str | None = None, by: str = "user") -> bool:
    g = get_group(session, group)
    link = session.scalar(select(ChannelGroupLink).where(
        ChannelGroupLink.channel_id == ch.id, ChannelGroupLink.group_id == g.id))
    if link is None:
        return False
    if link.role == "owned":
        raise GroupError("An owned channel keeps its group. Change config/channel_profiles.json and run fix-ownership.")
    log_event(session, ch, "group", f"{g.slug}:{link.role}", None, group=g, reason=reason, by=by)
    session.delete(link)
    session.flush()
    return True


def links_of(session: Session, channel_ids) -> dict[int, list[ChannelGroupLink]]:
    ids = list(channel_ids)
    out: dict[int, list[ChannelGroupLink]] = {i: [] for i in ids}
    for i in range(0, len(ids), 500):
        for link in session.scalars(select(ChannelGroupLink).where(ChannelGroupLink.channel_id.in_(ids[i:i + 500]))
                                    .order_by(ChannelGroupLink.group_id)):
            out[link.channel_id].append(link)
    return out


def in_group(group: ResearchGroup, roles=None):
    """SQL condition: Channel has an explicit link to `group` (optionally with one of `roles`)."""
    cond = [ChannelGroupLink.channel_id == Channel.id, ChannelGroupLink.group_id == group.id]
    if roles:
        cond.append(ChannelGroupLink.role.in_(tuple(roles)))
    return exists().where(and_(*cond))


def owned_channels(session: Session, group: ResearchGroup | None = None) -> list[Channel]:
    stmt = select(Channel).where(Channel.is_owned.is_(True))
    if group is not None:
        stmt = stmt.where(in_group(group, ("owned",)))
    return list(session.scalars(stmt.order_by(Channel.title)))


def competitor_channels(session: Session, group: ResearchGroup | None = None,
                        include_ignored: bool = False) -> list[Channel]:
    """External competitors and references. In a group: only channels the owner linked to it as
    competitor or reference. In all research: those plus channels classified globally."""
    stmt = select(Channel).where(Channel.is_owned.is_(False))
    if not include_ignored:
        stmt = stmt.where(Channel.tracking_status != "ignored")
    if group is not None:
        stmt = stmt.where(in_group(group, COMPETITOR_ROLES))
    else:
        any_link = exists().where(and_(ChannelGroupLink.channel_id == Channel.id,
                                       ChannelGroupLink.role.in_(COMPETITOR_ROLES)))
        stmt = stmt.where(or_(Channel.classification.in_(tuple(CLASSIFICATION_ROLE)), any_link))
    owned_cfg = set(configured_owned_ids())
    return [c for c in session.scalars(stmt.order_by(Channel.classification, Channel.title))
            if c.youtube_channel_id not in owned_cfg]


def unassigned_competitors(session: Session) -> list[Channel]:
    """Classified competitors/references with no group yet: the owner decides where they go."""
    no_link = ~exists().where(ChannelGroupLink.channel_id == Channel.id)
    owned_cfg = set(configured_owned_ids())
    return [c for c in session.scalars(select(Channel).where(
        Channel.is_owned.is_(False), Channel.tracking_status != "ignored",
        Channel.classification.in_(tuple(CLASSIFICATION_ROLE)), no_link).order_by(Channel.title))
        if c.youtube_channel_id not in owned_cfg]


# ---- labels and review ---------------------------------------------------------------
def labels_of(session: Session, channel_ids) -> dict[int, list[str]]:
    ids = list(channel_ids)
    out: dict[int, list[str]] = {i: [] for i in ids}
    for i in range(0, len(ids), 500):
        for lab in session.scalars(select(ChannelLabel).where(ChannelLabel.channel_id.in_(ids[i:i + 500]))):
            out[lab.channel_id].append(lab.label)
    return {k: sorted(v, key=REVIEW_LABELS.index) for k, v in out.items()}


def set_labels(session: Session, ch: Channel, *, add=(), remove=(), by: str = "user",
               reason: str | None = None) -> list[str]:
    if ch.is_owned:
        raise GroupError("Your own channels don't get discovery labels.")
    bad = [x for x in [*add, *remove] if x not in REVIEW_LABELS]
    if bad:
        raise GroupError(f"unknown label(s) {bad}; labels: {REVIEW_LABELS}")
    if by != "system" and any(x in AUTO_LABELS for x in add):
        raise GroupError("'newly_discovered', 'pending_review' and 'likely_off_topic' are set by discovery only")
    have = {lab.label: lab for lab in session.scalars(select(ChannelLabel).where(ChannelLabel.channel_id == ch.id))}
    for x in add:
        if x not in have:
            session.add(ChannelLabel(channel_id=ch.id, label=x, set_by=by, reason=reason))
            log_event(session, ch, "label", None, x, reason=reason, by=by)
    for x in remove:
        if x in have:
            session.delete(have[x])
            log_event(session, ch, "label", x, None, reason=reason, by=by)
    session.flush()
    return labels_of(session, [ch.id])[ch.id]


def shown_labels(stored: list[str], links: list[ChannelGroupLink]) -> list[str]:
    """Stored labels plus the ones that follow from links. Growth is always unknown while
    derived metrics are off (the tool never claims growth)."""
    out = list(stored)
    if any(l.role == "competitor" for l in links):
        out.append("confirmed_competitor")
    if any(l.role == "reference" for l in links):
        out.append("creative_reference")
    out.append("growth_status_unknown")
    return out


REVIEW_STAGES = ("discovered", "evidence_stored", "duplicate_checked", "candidate_niche", "human_reviewed",
                 "approved")


def review_stage(ch: Channel, n_events: int, labels: list[str], links: list[ChannelGroupLink]) -> str:
    """Where a discovered channel is in the review workflow. Read from records, not stored twice:
    discovered -> evidence stored -> duplicate check -> candidate niche -> human review -> approved."""
    if links or (ch.tracking_status in ("reviewed", "tracked", "ignored") and any(
            x not in AUTO_LABELS for x in labels)):
        return "approved"
    if ch.tracking_status in ("reviewed", "tracked", "ignored"):
        return "human_reviewed"
    if ch.candidate_niche:
        return "candidate_niche"
    if n_events:
        return "duplicate_checked"  # every recorded event went through the channel-ID check
    return "discovered"


def review_discovered(session: Session, channel_id: int, *, group=None, role: str | None = None,
                      add_labels=(), remove_labels=(), candidate_niche: str | None = None,
                      candidate_subniche: str | None = None, reason: str | None = None,
                      by: str = "user") -> Channel:
    """The owner's review of one discovered channel. This is the only path by which a discovered
    channel gets a group, a competitor/reference role or review labels."""
    ch = session.get(Channel, channel_id)
    if ch is None:
        raise GroupError("channel not found")
    if is_owners_channel(ch):
        raise GroupError("This is one of your own channels; it isn't reviewed as a discovery.")
    if candidate_niche is not None and (candidate_niche.strip() or None) != ch.candidate_niche:
        log_event(session, ch, "candidate_niche", ch.candidate_niche, candidate_niche.strip() or None,
                  reason=reason, by=by)
        ch.candidate_niche = candidate_niche.strip()[:128] or None
    if candidate_subniche is not None and (candidate_subniche.strip() or None) != ch.candidate_subniche:
        log_event(session, ch, "candidate_subniche", ch.candidate_subniche, candidate_subniche.strip() or None,
                  reason=reason, by=by)
        ch.candidate_subniche = candidate_subniche.strip()[:128] or None
    if group:
        link_channel(session, ch, group, role or "research", reason=reason, by=by)
    set_labels(session, ch, add=add_labels, remove=[*remove_labels, "pending_review"], by=by, reason=reason)
    if ch.tracking_status == "discovered":
        log_event(session, ch, "review_status", "discovered", "reviewed", reason=reason, by=by)
        ch.tracking_status = "reviewed"
    session.flush()
    return ch


# ---- discovery history ----------------------------------------------------------------
def discovery_history(session: Session, channel_id: int, limit: int = 200) -> list[DiscoveryEvent]:
    return list(session.scalars(select(DiscoveryEvent).where(DiscoveryEvent.channel_id == channel_id)
                                .order_by(DiscoveryEvent.observed_at.desc(), DiscoveryEvent.id.desc()).limit(limit)))


# ---- repair (owned links) ---------------------------------------------------------------
@dataclass
class RepairPlan:
    add_owned: list[tuple[Channel, str]] = field(default_factory=list)
    drop_wrong: list[ChannelGroupLink] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def has_work(self) -> bool:
        return bool(self.add_owned or self.drop_wrong)


def plan_owned_links(session: Session) -> RepairPlan:
    """Owned channels without an 'owned' link, and links that put an owner's channel in a group
    as something other than owned (possible in a database from before fix-ownership)."""
    cfg = configured_owned_ids()
    plan = RepairPlan()
    links = links_of(session, [c.id for c in session.scalars(select(Channel))])
    for ch in session.scalars(select(Channel).order_by(Channel.id)):
        mine = links.get(ch.id, [])
        if is_owners_channel(ch):
            want = cfg.get(ch.youtube_channel_id)
            plan.drop_wrong += [l for l in mine if l.role != "owned"
                                or (want and l.group is not None and l.group.slug != want)]
            mine = [l for l in mine if l not in plan.drop_wrong]
        if not ch.is_owned:
            if ch.youtube_channel_id in cfg:
                plan.notes.append(f"{ch.title or ch.youtube_channel_id} is listed as yours in channel_profiles.json "
                                  "but the database row isn't marked owned yet: run fix-ownership first.")
            continue
        if any(l.role == "owned" for l in mine):
            continue
        slug = cfg.get(ch.youtube_channel_id) or LEGACY_NICHE_TO_GROUP.get((ch.niche_label or "").lower())
        if slug:
            plan.add_owned.append((ch, slug))
        else:
            plan.notes.append(f"{ch.title or ch.youtube_channel_id}: owned but no group can be read from its niche "
                              f"label ({ch.niche_label or 'none'}); link it with `groups link`.")
    return plan


def apply_owned_links(session: Session, plan: RepairPlan, by: str = "user", reason: str | None = None) -> None:
    for link in plan.drop_wrong:
        ch = session.get(Channel, link.channel_id)
        log_event(session, ch, "group", f"{link.group.slug}:{link.role}", None, group=link.group,
                  reason=reason or "Removed: an owned channel can't be a competitor or reference", by=by)
        session.delete(link)
    session.flush()
    for ch, slug in plan.add_owned:
        link_channel(session, ch, slug, "owned", reason=reason or "Owned channel (from your channel list)", by=by)


# ---- markets -----------------------------------------------------------------------------
def market_context(ch: Channel, events: list[DiscoveryEvent] | None = None) -> dict:
    """Keeps apart what is known about a channel's market. Never guessed from language."""
    regions = sorted({e.region_code for e in (events or []) if e.region_code})
    return {
        "channel_country": {"value": ch.country, "source": "YouTube snippet.country (set by the channel itself, "
                            "not verified by YouTube)" if ch.country else "not set by the channel: unknown"},
        "video_location": {"value": None, "source": "not collected (recordingDetails is not requested)"},
        "search_regions": {"value": regions, "source": "regionCode of your searches that found it"
                           if regions else "no search region recorded"},
        "your_target_markets": {"value": ch.target_markets, "source": "set by you" if ch.target_markets else "not set"},
    }


def research_member(group: ResearchGroup | None):
    """SQL condition used by emerging lists and reports.

    For a group: linked to it, or found by one of its searches and not yet put in any group by the
    owner. For None ("not in any group"): no link and no grouped discovery event.
    """
    any_link = exists().where(ChannelGroupLink.channel_id == Channel.id)
    if group is None:
        grouped_event = exists().where(and_(DiscoveryEvent.channel_id == Channel.id, DiscoveryEvent.group_id.is_not(None)))
        return and_(~any_link, ~grouped_event)
    found_here = exists().where(and_(DiscoveryEvent.channel_id == Channel.id, DiscoveryEvent.group_id == group.id))
    return or_(in_group(group), and_(found_here, ~any_link))


def scope_sections(session: Session, group: ResearchGroup | None, *, include_unassigned: bool = True):
    """[(heading, group-or-None)] for a report or page. One group, or every group kept apart."""
    if group is not None:
        return [(group.name, group)]
    out = [(g.name, g) for g in list_groups(session)]
    if include_unassigned:
        out.append(("Not in any research group", None))
    return out
