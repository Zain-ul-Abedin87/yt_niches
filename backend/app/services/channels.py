"""Module 01: add and manage owned channels by URL (no OAuth)."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..collectors.youtube_client import YouTubeClient
from ..collectors.youtube_url import RefKind, parse_youtube_reference
from datetime import timedelta

from ..models import Channel, ChannelSnapshot, utcnow

# Same window collection uses: re-adding a channel the same day adds no snapshot.
MIN_SNAPSHOT_INTERVAL = timedelta(hours=20)
from .parsing import best_thumbnail, parse_dt, parse_int

log = logging.getLogger(__name__)


class ChannelNotFound(LookupError):
    pass


def resolve_channel_resource(client: YouTubeClient, raw_url: str) -> dict[str, Any]:
    ref = parse_youtube_reference(raw_url)
    item: dict[str, Any] | None = None
    if ref.kind is RefKind.CHANNEL_ID:
        items = client.channels_by_ids([ref.value])
        item = items[0] if items else None
    elif ref.kind is RefKind.HANDLE:
        item = client.channel_by_handle(ref.value)
    elif ref.kind is RefKind.LEGACY_USERNAME:
        item = client.channel_by_username(ref.value)
    elif ref.kind is RefKind.CUSTOM_URL:
        # The API has no lookup for /c/ URLs. Many custom names match the handle,
        # so try that (1 unit) rather than a 100-unit search.
        item = client.channel_by_handle("@" + ref.value)
        if item is None:
            raise ChannelNotFound(
                f"/c/{ref.value} can't be resolved by the API. Paste the channel's @handle "
                "or /channel/UC... URL instead."
            )
    elif ref.kind is RefKind.VIDEO_ID:
        videos = client.videos_by_ids([ref.value])
        if videos:
            cid = videos[0]["snippet"]["channelId"]
            items = client.channels_by_ids([cid])
            item = items[0] if items else None
    if item is None:
        raise ChannelNotFound(f"No public channel found for {raw_url!r}")
    return item


def apply_channel_resource(channel: Channel, item: dict[str, Any]) -> None:
    sn = item.get("snippet") or {}
    channel.title = sn.get("title") or channel.title or "(untitled)"
    channel.description = sn.get("description")
    channel.handle = sn.get("customUrl") or channel.handle
    channel.channel_created_at = parse_dt(sn.get("publishedAt"))
    channel.country = sn.get("country")
    channel.default_language = sn.get("defaultLanguage")
    channel.thumbnail_url = best_thumbnail(sn)
    uploads = ((item.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
    channel.uploads_playlist_id = uploads or channel.uploads_playlist_id


def snapshot_from_resource(item: dict[str, Any]) -> ChannelSnapshot:
    st = item.get("statistics") or {}
    hidden = bool(st.get("hiddenSubscriberCount"))
    return ChannelSnapshot(
        collected_at=utcnow(),
        subscriber_count=None if hidden else parse_int(st.get("subscriberCount")),
        subscriber_count_hidden=hidden,
        view_count=parse_int(st.get("viewCount")),
        video_count=parse_int(st.get("videoCount")),
    )


class OwnershipNotAuthorized(ValueError):
    """A channel that is not yet yours can't become owned this way."""


def assert_owner_authorized(yt_id: str, channel: Channel | None, *, profile_channel_id: str | None = None) -> None:
    """The one rule for owned status (Phase A, ownership protection).

    A channel may be stored or refreshed as owned only when it already is owned, or when its channel
    ID is listed as "owned" with that "expected_channel_id" in config/channel_profiles.json, the file
    only the owner edits. The dashboard form, the JSON API, `add-channel`, the seed and
    `register-owned-channel` all pass through here, so none of them can make any other channel yours.
    To add a new channel of yours: put it in that file, then run `register-owned-channel --profile KEY`.
    """
    if channel is not None and channel.is_owned:
        return
    if profile_channel_id and yt_id == profile_channel_id:
        return  # the seed or register-owned-channel, checked against an "owned" entry of the profile file
    from . import groups as G
    if yt_id in G.configured_owned_ids():
        return
    raise OwnershipNotAuthorized(
        f"{yt_id} is not one of your registered channels, so nothing was stored. To add a new channel of yours, "
        "list it in config/channel_profiles.json (classification owned, expected_channel_id, group), then run "
        "`register-owned-channel --profile KEY` (preview), then add --apply.")


def add_owned_channel(
    session: Session,
    client: YouTubeClient,
    raw_url: str,
    *,
    category_label: str | None = None,
    niche_label: str | None = None,
    target_markets: str | None = None,
    expected_channel_id: str | None = None,
    keep_existing_labels: bool = False,
    group=None,
    profile_channel_id: str | None = None,
) -> tuple[Channel, bool]:
    """Returns (channel, created). Re-adding an existing channel updates it.

    group: the research group this owned channel belongs to. Without it, the channel's own niche
    label is used when it names a known group (firearms/survival -> firearms-survival,
    technology -> technology); otherwise it stays in no group until you link it.

    expected_channel_id: if given, the API's answer must match it or nothing is stored.
    keep_existing_labels: only fill category, niche and market where they are empty.
    profile_channel_id: only the seed and register-owned-channel pass this, from an "owned" entry
    of the profile file; see assert_owner_authorized for who may make a channel owned.
    """
    item = resolve_channel_resource(client, raw_url)
    yt_id = item["id"]
    if expected_channel_id and yt_id != expected_channel_id:
        raise ChannelIdentityMismatch(
            f"{raw_url} resolved to {yt_id}, not the expected {expected_channel_id}. Nothing was stored.")
    channel = session.scalar(select(Channel).where(Channel.youtube_channel_id == yt_id))
    assert_owner_authorized(yt_id, channel, profile_channel_id=profile_channel_id)
    created = channel is None
    if channel is None:
        channel = Channel(youtube_channel_id=yt_id, title="", source_url=raw_url)
        session.add(channel)
    channel.is_owned = True
    channel.tracking_status = "owned"
    channel.classification = "owned"
    channel.is_enabled = True
    keep = keep_existing_labels
    if category_label is not None and (not keep or not channel.category_label):
        channel.category_label = category_label
    if niche_label is not None and (not keep or not channel.niche_label):
        channel.niche_label = niche_label
    if target_markets is not None and (not keep or not channel.target_markets):
        channel.target_markets = target_markets
    apply_channel_resource(channel, item)
    now = utcnow()
    last = channel.snapshots[-1].collected_at if channel.snapshots else None
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=now.tzinfo)
    if last is None or now - last >= MIN_SNAPSHOT_INTERVAL:
        channel.snapshots.append(snapshot_from_resource(item))
    channel.last_scanned_at = now
    session.flush()
    from . import groups as G
    grp = G.get_group(session, group) if group else None
    cfg_slug = G.configured_owned_ids().get(yt_id)
    if grp is None and cfg_slug:  # your config file wins over an old niche label
        grp = G.get_group(session, cfg_slug)
    if grp is None and channel.niche_label and yt_id not in G.configured_owned_ids():
        slug = G.LEGACY_NICHE_TO_GROUP.get(channel.niche_label.strip().lower())
        grp = G.get_group(session, slug) if slug else None
    if grp is not None:
        G.link_channel(session, channel, grp, "owned", reason="Your own channel", by="user")
    log.info("channel added" if created else "channel refreshed",
             extra={"data": {"channel_id": yt_id, "title": channel.title}})
    return channel, created


EXTERNAL_CLASSIFICATIONS = ("direct_competitor", "niche_competitor", "emerging_competitor",
                            "creative_reference", "thumbnail_reference", "inspiration", "unclassified")


def add_external_channel(
    session: Session, client: YouTubeClient, raw_url: str, *, classification: str = "unclassified",
    niche_label: str | None = None, target_markets: str | None = None, track: bool = True,
    expected_channel_id: str | None = None, keep_existing_labels: bool = False,
) -> tuple[Channel, bool]:
    """Add a channel you don't own (competitor or reference), resolved through the API.

    expected_channel_id: if given, the API's answer must match it or nothing is stored.
    keep_existing_labels: for a channel already stored, keep its classification, tracking
    choice, niche and market as the owner left them (used by seed-profiles re-runs).
    An owned channel is never downgraded here.
    """
    if classification not in EXTERNAL_CLASSIFICATIONS:
        raise ValueError(f"classification must be one of {EXTERNAL_CLASSIFICATIONS}")
    item = resolve_channel_resource(client, raw_url)
    yt_id = item["id"]
    if expected_channel_id and yt_id != expected_channel_id:
        raise ChannelIdentityMismatch(
            f"{raw_url} resolved to {yt_id}, not the expected {expected_channel_id}. Nothing was stored.")
    channel = session.scalar(select(Channel).where(Channel.youtube_channel_id == yt_id))
    created = channel is None
    if channel is None:
        channel = Channel(youtube_channel_id=yt_id, title="", source_url=raw_url, is_owned=False)
        session.add(channel)
    if channel.is_owned:
        raise ValueError(f"{yt_id} is one of your owned channels; it can't be added as {classification}.")
    if created or not keep_existing_labels:
        channel.classification = classification
        channel.tracking_status = "tracked" if track else "reviewed"
        channel.is_enabled = track
    if niche_label is not None and (not keep_existing_labels or not channel.niche_label):
        channel.niche_label = niche_label
    if target_markets is not None and (not keep_existing_labels or not channel.target_markets):
        channel.target_markets = target_markets
    apply_channel_resource(channel, item)
    now = utcnow()
    last = channel.snapshots[-1].collected_at if channel.snapshots else None
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=now.tzinfo)
    if last is None or now - last >= MIN_SNAPSHOT_INTERVAL:
        channel.snapshots.append(snapshot_from_resource(item))
    channel.last_scanned_at = now
    session.flush()
    return channel, created


class ChannelIdentityMismatch(ValueError):
    pass
