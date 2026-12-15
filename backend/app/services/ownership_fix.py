"""One-off fix that brings channel rows already in the database in line with
config/channel_profiles.json: every channel the file lists as owned becomes owned, with the
niche the file gives it.

Why it exists: before 2026-12-15 the file listed FuturesTech as a creative reference and put
the two survival channels in two different niches. Re-running seed-profiles promotes a
reference row to owned, but it only fills empty labels, so it would leave the old niche
labels and the old "Creative reference" profile text in place. This fix sets them.

It makes no API calls. It only touches rows whose YouTube channel ID the file names as an
expected owned ID; every other row is reported, never changed. Run it as a preview first
(the default); --apply backs the database up before writing anything.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from ..models import Channel, ChannelProfile, ChannelRelationship, DiscoveryQuery, Niche, ResearchTopic
from .profiles import load_profiles

OLD_REFERENCE_PREFIX = "Creative reference"


@dataclass
class RowChange:
    key: str
    youtube_channel_id: str
    title: str
    before: dict
    after: dict

    @property
    def changed(self) -> bool:
        return self.before != self.after


@dataclass
class OwnershipPlan:
    changes: list[RowChange] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # owned entries with no row yet
    niches_to_create: list[str] = field(default_factory=list)
    # niche name -> research-group slug, for the niches the owner's channels use (config file).
    # A niche no owned channel uses stays global (no entry here).
    niche_groups: dict[str, str] = field(default_factory=dict)
    # existing niches with no group yet that will be put in their group
    niches_to_group: list[str] = field(default_factory=list)
    # relationships whose "other" side is (or will be) one of the owner's channels
    bad_relationships: list[dict] = field(default_factory=list)
    # rows the file doesn't name but whose handle looks like an owned channel's
    lookalikes: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # Phase 2: research-group links for your own channels ("Would link X to group Y as owned")
    group_links: list[str] = field(default_factory=list)

    @property
    def has_work(self) -> bool:
        return bool([c for c in self.changes if c.changed] or self.niches_to_create or self.niches_to_group
                    or self.bad_relationships or self.group_links)


def _niche_groups(data: dict, plan: OwnershipPlan) -> dict[str, str]:
    """niche name -> group slug, read from the owned channels in the config file (their niche
    and the group that niche maps to). A niche used by owned channels of two different groups
    gets no group and a note; a niche no owned channel uses gets none (it stays global)."""
    from .groups import LEGACY_NICHE_TO_GROUP
    seen: dict[str, set[str]] = {}
    for e in data.get("channels", []):
        niche = e.get("niche")
        if e.get("classification") != "owned" or not niche:
            continue
        slug = LEGACY_NICHE_TO_GROUP.get(niche.lower())
        if slug:
            seen.setdefault(niche, set()).add(slug)
    out = {}
    for niche, slugs in seen.items():
        if len(slugs) == 1:
            out[niche] = next(iter(slugs))
        else:
            plan.notes.append(f"Niche {niche!r} is used by your channels in more than one research group "
                              f"({', '.join(sorted(slugs))}); it is left without a group.")
    return out


AUDIT_REASON = "fix-ownership: listed as your own channel in config/channel_profiles.json"
AUDIT_BY = "fix-ownership"


def _state(ch: Channel, prof: ChannelProfile | None) -> dict:
    return {"is_owned": bool(ch.is_owned), "classification": ch.classification,
            "tracking_status": ch.tracking_status, "is_enabled": bool(ch.is_enabled), "niche_label": ch.niche_label,
            "profile_purpose": prof.purpose if prof is not None else None}


def _handle_of(url: str) -> str | None:
    tail = url.rstrip("/").rsplit("/", 1)[-1]
    return tail.lower() if tail.startswith("@") else None


def plan_ownership_fix(session: Session, path: Path | None = None) -> OwnershipPlan:
    data = load_profiles(path)
    plan = OwnershipPlan()
    plan.niche_groups = _niche_groups(data, plan)
    for n in data.get("niches", []):
        existing = session.scalar(select(Niche).where(Niche.name == n["name"]))
        want = plan.niche_groups.get(n["name"])
        if existing is None:
            plan.niches_to_create.append(n["name"])
        elif want and existing.group_id is None:
            plan.niches_to_group.append(n["name"])
        elif want and existing.group is not None and existing.group.slug != want:
            plan.notes.append(f"Niche {n['name']!r} is in research group {existing.group.slug!r}, but your channels "
                              f"using it belong to {want!r}. Not changed; move it yourself if that is wrong.")

    owned_entries = [e for e in data["channels"] if e.get("classification") == "owned"]
    owned_ids: set[str] = set()
    owned_handles: dict[str, str] = {}
    for e in owned_entries:
        yt = e.get("expected_channel_id")
        if not yt:
            plan.notes.append(f"{e['key']}: no expected channel ID in the file, so this fix can't match it; "
                              "run seed-profiles for it instead.")
            continue
        owned_ids.add(yt)
        h = _handle_of(e.get("url", ""))
        if h:
            owned_handles[h] = yt
        ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == yt))
        if ch is None:
            plan.missing.append(e["key"])
            continue
        if ch.handle:  # the stored handle covers entries whose URL is a /channel/ link
            owned_handles.setdefault(ch.handle.lower(), yt)
        prof = session.get(ChannelProfile, ch.id)
        before = _state(ch, prof)
        after = dict(before, is_owned=True, classification="owned", tracking_status="owned", is_enabled=True)
        if e.get("niche"):
            after["niche_label"] = e["niche"]
        new_purpose = (e.get("profile") or {}).get("purpose")
        if new_purpose and (not before["profile_purpose"]
                            or before["profile_purpose"].startswith(OLD_REFERENCE_PREFIX)):
            after["profile_purpose"] = new_purpose
        plan.changes.append(RowChange(e["key"], yt, ch.title, before, after))

    owned_rows = session.scalars(select(Channel).where(Channel.youtube_channel_id.in_(owned_ids))).all() \
        if owned_ids else []
    owned_db_ids = {c.id for c in owned_rows} | {
        c.id for c in session.scalars(select(Channel).where(Channel.is_owned.is_(True))).all()}
    if owned_db_ids:
        a, b = aliased(Channel), aliased(Channel)
        rows = session.execute(
            select(ChannelRelationship, a, b)
            .join(a, ChannelRelationship.owned_channel_id == a.id)
            .join(b, ChannelRelationship.other_channel_id == b.id)
            .where(ChannelRelationship.other_channel_id.in_(owned_db_ids))).all()
        for rel, own, other in rows:
            plan.bad_relationships.append({"id": rel.id, "owned": own.title or own.youtube_channel_id,
                                           "other": other.title or other.youtube_channel_id,
                                           "type": rel.relationship_type})

    with_handle = session.scalars(select(Channel).where(Channel.handle.is_not(None))).all()
    for h, yt in owned_handles.items():
        for c in with_handle:
            if (c.handle or "").lower() == h and c.youtube_channel_id not in owned_ids:
                plan.lookalikes.append({"youtube_channel_id": c.youtube_channel_id, "title": c.title,
                                        "handle": c.handle, "classification": c.classification,
                                        "expected": yt})
    _plan_group_links(session, plan)
    return plan


def _plan_group_links(session: Session, plan: OwnershipPlan) -> None:
    """What the fix will do to research-group links of your own channels (shown in the preview)."""
    from .groups import configured_owned_ids, links_of, plan_owned_links
    cfg = configured_owned_ids()
    rp = plan_owned_links(session)
    for link in rp.drop_wrong:
        ch = session.get(Channel, link.channel_id)
        plan.group_links.append(f"{ch.title or ch.youtube_channel_id}: remove from research group "
                                f"{link.group.slug} as {link.role} (your own channel)")
    for ch, slug in rp.add_owned:
        plan.group_links.append(f"{ch.title or ch.youtube_channel_id}: add to research group {slug} as owned")
    pending = {c.youtube_channel_id for c in plan.changes if c.changed and not c.before.get("is_owned")}
    for yt in pending:
        ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == yt))
        slug = cfg.get(yt)
        if ch is None or not slug:
            continue
        if not any(l.role == "owned" and l.group.slug == slug for l in links_of(session, [ch.id])[ch.id]):
            plan.group_links.append(f"{ch.title or yt}: add to research group {slug} as owned")


def apply_ownership_fix(session: Session, plan: OwnershipPlan, path: Path | None = None) -> None:
    """Write the plan. The caller backs the database up first and commits."""
    from .discovery import get_or_create_niche

    from .groups import get_group, log_event
    data = load_profiles(path)
    for n in data.get("niches", []):
        slug = plan.niche_groups.get(n["name"])
        gid = get_group(session, slug).id if slug else None  # no group: the niche stays global
        niche = get_or_create_niche(session, n["name"], n.get("description"), group_id=gid)
        if gid and niche.group_id == gid:
            # Same rule as the Phase 2 migration: searches and topics of a grouped niche that have
            # no group of their own belong to the niche's group. Ones with a group are left alone.
            for model in (DiscoveryQuery, ResearchTopic):
                for row in session.scalars(select(model).where(model.niche_id == niche.id, model.group_id.is_(None))):
                    row.group_id = gid
    for c in plan.changes:
        if not c.changed:
            continue
        ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == c.youtube_channel_id))
        # Audit history: one event per field that really changes (old value, new value, reason, time).
        for k in c.before:
            if c.before[k] != c.after[k]:
                log_event(session, ch, k, c.before[k], c.after[k],
                          reason=f"{AUDIT_REASON} ({c.youtube_channel_id})", by=AUDIT_BY)
        ch.is_owned, ch.classification, ch.tracking_status = True, "owned", "owned"
        ch.is_enabled = True
        ch.niche_label = c.after["niche_label"]
        if c.after["profile_purpose"] != c.before["profile_purpose"]:
            prof = session.get(ChannelProfile, ch.id)
            if prof is None:
                prof = ChannelProfile(channel_id=ch.id)
                session.add(prof)
            prof.purpose = c.after["profile_purpose"]
    for r in plan.bad_relationships:
        rel = session.get(ChannelRelationship, r["id"])
        if rel is not None:
            own = session.get(Channel, rel.owned_channel_id)
            log_event(session, own, "relationship", f"#{rel.id} {r['other']} as {r['type']}", None,
                      reason="fix-ownership: both channels are your own, so this link was removed", by=AUDIT_BY)
            session.delete(rel)
    session.flush()
    # Phase 2: your channels' research-group links follow config/channel_profiles.json.
    from .groups import apply_owned_links, plan_owned_links
    apply_owned_links(session, plan_owned_links(session), by=AUDIT_BY, reason=AUDIT_REASON)
    session.flush()


def format_plan(plan: OwnershipPlan, applied: bool) -> list[str]:
    verb = "Changed" if applied else "Would change"
    out: list[str] = []
    for c in plan.changes:
        if not c.changed:
            out.append(f"{c.key} ({c.youtube_channel_id}, {c.title}): already correct")
            continue
        out.append(f"{verb} {c.key} ({c.youtube_channel_id}, {c.title}):")
        for k in c.before:
            if c.before[k] != c.after[k]:
                out.append(f"    {k}: {c.before[k]!r} -> {c.after[k]!r}")
    for k in plan.missing:
        out.append(f"{k}: not in this database yet; run seed-profiles to add it as owned.")
    for n in plan.niches_to_create:
        where = f"in research group {plan.niche_groups[n]}" if n in plan.niche_groups else "global (no research group)"
        out.append(f"{'Created' if applied else 'Would create'} niche: {n} ({where})")
    for n in plan.niches_to_group:
        out.append(f"{'Put' if applied else 'Would put'} niche {n} in research group {plan.niche_groups[n]}")
    for r in plan.bad_relationships:
        out.append(f"{'Removed' if applied else 'Would remove'} link #{r['id']}: {r['other']} marked as "
                   f"{r['type']} of {r['owned']} (both are your own channels)")
    for la in plan.lookalikes:
        out.append(f"Not changed, check it yourself: {la['title']} ({la['youtube_channel_id']}, {la['handle']}, "
                   f"{la['classification']}) has the handle of your channel {la['expected']} but a different ID.")
    for g in plan.group_links:
        out.append(f"Done: {g}" if applied else f"Would: {g}")
    out.extend(plan.notes)
    if not plan.has_work:
        out.append("Nothing to fix.")
    elif not applied:
        out.append("Preview only: nothing was written. Run again with --apply to make these changes "
                   "(a backup is made first).")
    return out
