"""Load config/channel_profiles.json into the database, verifying each channel through the API."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from ..collectors.youtube_client import YouTubeClient
from ..config import REPO_ROOT
from ..models import ChannelProfile
from .channels import ChannelIdentityMismatch, ChannelNotFound, add_external_channel, add_owned_channel
from .discovery import get_or_create_niche
from .research import upsert_profile

DEFAULT_PATH = REPO_ROOT / "config" / "channel_profiles.json"


@dataclass
class SeedOutcome:
    key: str
    status: str  # added | refreshed | mismatch | not_found | error
    channel_id: str | None = None
    title: str | None = None
    detail: str = ""


@dataclass
class SeedResult:
    outcomes: list[SeedOutcome] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(o.status in ("added", "refreshed") for o in self.outcomes)


def load_profiles(path: Path | None = None) -> dict:
    return json.loads((path or DEFAULT_PATH).read_text(encoding="utf-8"))


def seed_profiles(session: Session, client: YouTubeClient, path: Path | None = None) -> SeedResult:
    """Resolve each channel by its URL through the API. Where an expected channel ID is
    given, a different answer stores nothing. Where none is given (FuturesTech), the
    resolved ID is reported back so the owner can confirm it.

    Safe to re-run: labels and profile text only fill empty fields, so nothing the owner
    edited (classification, niche, market, profile text) is overwritten."""
    data = load_profiles(path)
    for n in data.get("niches", []):
        get_or_create_niche(session, n["name"], n.get("description"))
    session.commit()
    result = SeedResult()
    for entry in data["channels"]:
        key = entry["key"]
        try:
            if entry["classification"] == "owned":
                ch, created = add_owned_channel(
                    session, client, entry["url"], niche_label=entry.get("niche"),
                    target_markets=entry.get("target_markets"), expected_channel_id=entry.get("expected_channel_id"),
                    keep_existing_labels=True, profile_channel_id=entry.get("expected_channel_id"))
            else:
                ch, created = add_external_channel(
                    session, client, entry["url"], classification=entry["classification"],
                    niche_label=entry.get("niche"), target_markets=entry.get("target_markets"), track=True,
                    expected_channel_id=entry.get("expected_channel_id"), keep_existing_labels=True)
            # Fill only empty profile fields: a re-run never overwrites text the owner edited.
            existing = session.get(ChannelProfile, ch.id)
            prof = {k: v for k, v in (entry.get("profile") or {}).items()
                    if v is not None and not (existing is not None and getattr(existing, k, None))}
            if prof:
                upsert_profile(session, ch.id, **prof)
            session.commit()
            detail = "" if entry.get("expected_channel_id") else (
                "No expected ID was supplied: confirm this channel ID and title are the channel you meant.")
            result.outcomes.append(SeedOutcome(key, "added" if created else "refreshed", ch.youtube_channel_id,
                                               ch.title, detail))
        except ChannelIdentityMismatch as exc:
            session.rollback()
            result.outcomes.append(SeedOutcome(key, "mismatch", detail=str(exc)))
        except ChannelNotFound as exc:
            session.rollback()
            result.outcomes.append(SeedOutcome(key, "not_found", detail=str(exc)))
        except Exception as exc:  # reported per channel; one failure doesn't stop the others
            session.rollback()
            result.outcomes.append(SeedOutcome(key, "error", detail=str(exc)))
    return result
