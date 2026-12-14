"""Parse user-supplied YouTube URLs into a typed reference. No network calls."""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from urllib.parse import parse_qs, unquote, urlparse

CHANNEL_ID_RE = re.compile(r"^UC[0-9A-Za-z_-]{22}$")
VIDEO_ID_RE = re.compile(r"^[0-9A-Za-z_-]{11}$")
# YouTube handles: 3-30 chars, letters/digits/underscore/hyphen/period (plus some unicode).
HANDLE_RE = re.compile(r"^@?[\w.\-]{3,30}$", re.UNICODE)

YOUTUBE_HOSTS = {
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtu.be", "www.youtu.be",
}


class RefKind(str, Enum):
    CHANNEL_ID = "channel_id"
    HANDLE = "handle"
    LEGACY_USERNAME = "legacy_username"   # /user/NAME -> channels.list forUsername
    CUSTOM_URL = "custom_url"             # /c/NAME -> no direct API lookup
    VIDEO_ID = "video_id"


@dataclass(frozen=True)
class YouTubeRef:
    kind: RefKind
    value: str


class UnsupportedUrlError(ValueError):
    pass


def parse_youtube_reference(raw: str) -> YouTubeRef:
    text = (raw or "").strip()
    if not text:
        raise UnsupportedUrlError("Empty input")

    # Bare identifiers
    if CHANNEL_ID_RE.match(text):
        return YouTubeRef(RefKind.CHANNEL_ID, text)
    if text.startswith("@") and HANDLE_RE.match(text):
        return YouTubeRef(RefKind.HANDLE, text)

    if "://" not in text:
        text = "https://" + text
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    if host not in YOUTUBE_HOSTS:
        raise UnsupportedUrlError(f"Not a YouTube URL: {raw!r}")

    parts = [unquote(p) for p in parsed.path.split("/") if p]

    if host.endswith("youtu.be"):
        if parts and VIDEO_ID_RE.match(parts[0]):
            return YouTubeRef(RefKind.VIDEO_ID, parts[0])
        raise UnsupportedUrlError(f"Could not find a video ID in {raw!r}")

    if not parts:
        raise UnsupportedUrlError(f"URL has no channel or video path: {raw!r}")

    head = parts[0]
    if head.startswith("@"):
        if HANDLE_RE.match(head):
            return YouTubeRef(RefKind.HANDLE, head)
        raise UnsupportedUrlError(f"Invalid handle in {raw!r}")
    if head == "channel" and len(parts) > 1 and CHANNEL_ID_RE.match(parts[1]):
        return YouTubeRef(RefKind.CHANNEL_ID, parts[1])
    if head == "user" and len(parts) > 1:
        return YouTubeRef(RefKind.LEGACY_USERNAME, parts[1])
    if head == "c" and len(parts) > 1:
        return YouTubeRef(RefKind.CUSTOM_URL, parts[1])
    if head == "watch":
        vid = parse_qs(parsed.query).get("v", [""])[0]
        if VIDEO_ID_RE.match(vid):
            return YouTubeRef(RefKind.VIDEO_ID, vid)
    if head in {"shorts", "live", "embed", "v"} and len(parts) > 1 and VIDEO_ID_RE.match(parts[1]):
        return YouTubeRef(RefKind.VIDEO_ID, parts[1])

    raise UnsupportedUrlError(f"Unrecognised YouTube URL format: {raw!r}")
