"""Convert raw API resources into plain values. Missing stays None."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

_ISO_DURATION = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")
SHORTS_MAX_SECONDS = 180  # YouTube raised the Shorts limit to 3 min in Oct 2024


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def parse_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_duration(value: str | None) -> int | None:
    if not value:
        return None
    m = _ISO_DURATION.match(value)
    if not m:
        return None
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def best_thumbnail(snippet: dict[str, Any]) -> str | None:
    thumbs = snippet.get("thumbnails") or {}
    for key in ("high", "medium", "default"):
        if key in thumbs:
            return thumbs[key].get("url")
    return None
