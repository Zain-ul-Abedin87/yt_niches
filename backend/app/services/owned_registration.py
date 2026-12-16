"""Register a new channel of the owner's (Phase A, A3): the one authorized way to add an owned channel
that is not yet in the database, besides the original seed.

The workflow is explicit and checked at every step:
1. The channel must first be written into config/channel_profiles.json by the owner, with
   "classification": "owned", its "expected_channel_id" (UC...), its "url", and a research group
   ("group": "<slug>", or a "niche" that names one, e.g. firearms-survival or technology).
2. `register-owned-channel --profile <key>` (preview) resolves the URL through the YouTube API
   (channels.list, 1 unit, read only) and refuses unless YouTube answers with exactly the expected ID.
   Nothing is written.
3. `register-owned-channel --profile <key> --apply` makes a database backup first, then stores the
   channel as owned and links it to its research group with the role "owned".

An import file can never do this (see user_data._import): only this workflow and the seed read the
config file, and the config file is edited by the owner only.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..collectors.youtube_client import YouTubeClient
from ..models import Channel, ResearchGroup
from . import groups as G
from .channels import ChannelIdentityMismatch, ChannelNotFound, add_owned_channel, resolve_channel_resource
from .profiles import DEFAULT_PATH, load_profiles

_CHANNEL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")


class RegistrationError(ValueError):
    pass


@dataclass
class RegistrationPlan:
    key: str
    url: str
    expected_channel_id: str
    group_slug: str
    niche: str | None
    target_markets: str | None
    already_owned: bool
    exists_as_external: bool
    resolved_title: str | None = None
    verified: bool = False

    def lines(self, applied: bool = False) -> list[str]:
        out = [f"profile: {self.key}", f"url: {self.url}", f"expected channel ID: {self.expected_channel_id}",
               f"research group: {self.group_slug} (role: owned)"]
        if self.verified:
            out.append(f"YouTube API answer: {self.expected_channel_id} \"{self.resolved_title}\" (matches)")
        if self.already_owned:
            out.append("already stored as one of your channels: its details are refreshed, nothing is demoted")
        elif self.exists_as_external:
            out.append("stored now as a discovered/external channel: it becomes owned (its competitor or "
                       "reference links are refused from then on)")
        else:
            out.append("not stored yet: it is added as owned")
        out.append("Done: the channel is stored as yours." if applied else
                   "Preview only: nothing was written. Add --apply to store it (a database backup is made first).")
        return out


def _entry(key: str, path: Path | None) -> dict:
    data = load_profiles(path)
    for e in data.get("channels", []):
        if e.get("key") == key:
            return e
    keys = ", ".join(str(e.get("key")) for e in data.get("channels", []))
    raise RegistrationError(f"No profile {key!r} in {path or DEFAULT_PATH}. Profiles: {keys or 'none'}. "
                            "Add the channel there first (classification owned, expected_channel_id, url, group).")


def plan_registration(session: Session, key: str, path: Path | None = None) -> RegistrationPlan:
    """Checks the config entry and the database. No API call, no write."""
    e = _entry(key, path)
    if e.get("classification") != "owned":
        raise RegistrationError(f"Profile {key!r} is not marked \"classification\": \"owned\" in the config file; "
                                "only your own channels can be registered as owned.")
    cid = str(e.get("expected_channel_id") or "").strip()
    if not _CHANNEL_ID.fullmatch(cid):
        raise RegistrationError(f"Profile {key!r} needs \"expected_channel_id\" (UC followed by 22 characters) so "
                                "the API answer can be checked. Copy it from YouTube Studio > Settings > Channel > "
                                "Advanced settings.")
    url = str(e.get("url") or "").strip() or f"https://www.youtube.com/channel/{cid}"
    niche = e.get("niche")
    slug = str(e.get("group") or "").strip().lower() or G.LEGACY_NICHE_TO_GROUP.get(str(niche or "").lower(), "")
    if not slug and niche and session.scalar(select(ResearchGroup).where(ResearchGroup.slug == str(niche).lower())):
        slug = str(niche).lower()
    if not slug:
        raise RegistrationError(f"Profile {key!r} names no research group. Add \"group\": \"<slug>\" (e.g. "
                                "firearms-survival or technology), or create a new group first with "
                                "`groups create`.")
    try:
        G.get_group(session, slug)
    except G.GroupError as exc:
        raise RegistrationError(f"{exc} Create it first with `groups create`.") from exc
    ch = session.scalar(select(Channel).where(Channel.youtube_channel_id == cid))
    return RegistrationPlan(key=key, url=url, expected_channel_id=cid, group_slug=slug, niche=niche,
                            target_markets=e.get("target_markets"), already_owned=bool(ch and ch.is_owned),
                            exists_as_external=bool(ch and not ch.is_owned))


def verify_registration(client: YouTubeClient, plan: RegistrationPlan) -> RegistrationPlan:
    """Resolve the URL through the API (read only). The answer must be the expected channel ID."""
    item = resolve_channel_resource(client, plan.url)
    if item.get("id") != plan.expected_channel_id:
        raise ChannelIdentityMismatch(f"{plan.url} resolved to {item.get('id')}, not the expected "
                                      f"{plan.expected_channel_id}. Nothing was stored.")
    plan.resolved_title = (item.get("snippet") or {}).get("title")
    plan.verified = True
    return plan


def apply_registration(session: Session, client: YouTubeClient, plan: RegistrationPlan) -> Channel:
    """Store the channel as owned and link it to its group (role owned). Call only after the caller
    made a backup. add_owned_channel checks the expected ID again, so nothing is stored on a mismatch."""
    if not plan.verified:
        raise RegistrationError("verify the channel through the API before applying")
    ch, _ = add_owned_channel(session, client, plan.url, niche_label=plan.niche, target_markets=plan.target_markets,
                              expected_channel_id=plan.expected_channel_id, keep_existing_labels=True,
                              group=plan.group_slug, profile_channel_id=plan.expected_channel_id)
    G.link_channel(session, ch, plan.group_slug, "owned", reason=f"Registered from profile {plan.key!r}", by="user")
    # An owned channel is never a competitor or reference anywhere: drop such earlier links (kept in history).
    for link in G.links_of(session, [ch.id])[ch.id]:
        if link.role != "owned":
            G.log_event(session, ch, "group", f"{link.group.slug}:{link.role}", None, group=link.group,
                        reason="Removed: registered as your own channel", by="user")
            session.delete(link)
    session.flush()
    return ch


__all__ = ["RegistrationError", "RegistrationPlan", "plan_registration", "verify_registration",
           "apply_registration", "ChannelIdentityMismatch", "ChannelNotFound"]
