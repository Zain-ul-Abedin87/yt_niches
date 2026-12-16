"""Your owned channels, read from config/channel_profiles.json (classification "owned").

Adding an owned channel later = add it to that file (with expected_channel_id) and run
`cli fix-ownership --apply`; it then shows up here and can be authorized on its own.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..profiles import load_profiles

_UC = re.compile(r"^UC[0-9A-Za-z_-]{22}$")


@dataclass(frozen=True)
class OwnedChannel:
    channel_id: str
    key: str
    url: str
    niche: str | None
    handle: str | None


def owned_channels(path: Path | None = None) -> list[OwnedChannel]:
    out = []
    for c in load_profiles(path).get("channels", []):
        if c.get("classification") != "owned":
            continue
        cid = c.get("expected_channel_id")
        if not cid:
            m = re.search(r"/channel/(UC[0-9A-Za-z_-]{22})", c.get("url", ""))
            cid = m.group(1) if m else None
        if not cid or not _UC.match(cid):
            continue  # not verifiable: an owned channel needs a known channel ID before OAuth
        h = re.search(r"/@([^/?#]+)", c.get("url", ""))
        out.append(OwnedChannel(cid, c.get("key", cid), c.get("url", ""), c.get("niche"),
                                h.group(1) if h else None))
    return out


def resolve_owned(value: str, path: Path | None = None) -> OwnedChannel:
    """A channel ID, profile key (e.g. futurestech) or @handle of one of YOUR channels."""
    v = (value or "").strip()
    low = v.lstrip("@").lower()
    for c in owned_channels(path):
        if v == c.channel_id or low == c.key.lower() or (c.handle and low == c.handle.lower()):
            return c
    names = ", ".join(f"{c.key} ({c.channel_id})" for c in owned_channels(path)) or "none"
    raise LookupError(f"'{value}' is not one of your owned channels in config/channel_profiles.json. "
                      f"Owned channels: {names}.")
