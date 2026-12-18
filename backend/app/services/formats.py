"""Faceless-first research mode.

Two things, both set by a person and never guessed by the app:

- The creator's format preference (faceless, on camera, mixed or all formats), kept in app_settings. Faceless is
  the default: the owner's channels and his testers make faceless videos.
- A manual call per channel (faceless, on camera, mixed or unknown) with who set it, when and an optional note.
  A channel nobody classified is "unknown". There is no automatic detection and no confidence score: YouTube's
  API has no such field, and guessing one from thumbnails or audio would be an unapproved classification.

Filters use the manual calls only. "Faceless first" puts confirmed faceless channels on top and keeps every other
channel (unknown ones included) below them, so an unclassified channel is never treated as on camera.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CHANNEL_FORMATS, AppSetting, Channel, ChannelFormat, utcnow

PREF_KEY = "creator_format_preference"
PREFERENCES = ("faceless", "on_camera", "mixed", "all")
DEFAULT_PREFERENCE = "faceless"
NOTE_MAX = 300

FORMAT_LABELS = {"faceless": "Faceless", "on_camera": "On camera", "mixed": "Mixed", "unknown": "Unknown"}
PREFERENCE_LABELS = {"faceless": "Faceless", "on_camera": "On camera", "mixed": "Mixed", "all": "All formats"}

# Filter values offered on channel and video lists. "first" keeps everything and orders by the preference.
FILTERS = {
    "": "All formats",
    "faceless_first": "Faceless first (confirmed faceless on top, others kept)",
    "faceless": "Faceless only (confirmed by you)",
    "on_camera": "On camera only",
    "mixed": "Mixed only",
    "unknown": "Not classified yet",
}


class FormatError(ValueError):
    pass


def preference(session: Session) -> str:
    row = session.get(AppSetting, PREF_KEY)
    value = (row.value or "").strip() if row is not None else ""
    return value if value in PREFERENCES else DEFAULT_PREFERENCE


def set_preference(session: Session, value: str) -> str:
    value = (value or "").strip().lower()
    if value not in PREFERENCES:
        raise FormatError(f"format preference must be one of: {', '.join(PREFERENCE_LABELS.values())}")
    row = session.get(AppSetting, PREF_KEY) or AppSetting(key=PREF_KEY)
    row.value = value
    session.add(row)
    session.flush()
    return value


def default_filter(session: Session) -> str:
    """The list filter a page starts with when the creator picked nothing: faceless preference -> faceless first."""
    pref = preference(session)
    return "faceless_first" if pref == "faceless" else ""


def parse_filter(raw: str | None, session: Session | None = None) -> str:
    """'' or 'all' = no filter; None (not in the address) = the creator's default. Unknown values -> no filter."""
    if raw is None:
        return default_filter(session) if session is not None else ""
    raw = raw.strip().lower()
    if raw == "all":
        return ""
    return raw if raw in FILTERS else ""


def formats_of(session: Session, channel_ids) -> dict[int, ChannelFormat]:
    ids = [i for i in set(channel_ids or []) if i is not None]
    if not ids:
        return {}
    out = {}
    for chunk in range(0, len(ids), 500):
        for row in session.scalars(select(ChannelFormat).where(ChannelFormat.channel_id.in_(ids[chunk:chunk + 500]))):
            out[row.channel_id] = row
    return out


def format_of(row: ChannelFormat | None) -> str:
    return row.format if row is not None and row.format in CHANNEL_FORMATS else "unknown"


def set_format(session: Session, ch: Channel, fmt: str, *, note: str | None = None, by: str = "user") -> bool:
    """Record a person's call on a channel's format. 'unknown' removes the call. Returns False if nothing changed."""
    from .groups import log_event
    fmt = (fmt or "").strip().lower().replace("-", "_").replace(" ", "_")
    if fmt not in CHANNEL_FORMATS:
        raise FormatError("format must be faceless, on camera, mixed or unknown")
    note = " ".join((note or "").split())[:NOTE_MAX] or None
    row = session.get(ChannelFormat, ch.id)
    old = format_of(row)
    if fmt == "unknown":
        if row is None:
            return False
        session.delete(row)
        log_event(session, ch, "format", old, "unknown", reason=note, by=by)
        session.flush()
        return True
    if row is not None and row.format == fmt and (note is None or note == row.note):
        return False
    if row is None:
        row = ChannelFormat(channel_id=ch.id)
        session.add(row)
    row.format, row.set_by, row.set_at = fmt, by, utcnow()
    if note is not None or row.note is None:
        row.note = note
    log_event(session, ch, "format", old, fmt, reason=note, by=by)
    session.flush()
    return True


def matches(fmt: str, flt: str) -> bool:
    if not flt or flt == "faceless_first":
        return True
    return fmt == flt


def apply(items, flt: str, fmt_by_channel_id: dict[int, ChannelFormat], key=lambda x: x.id):
    """Filter (and for 'faceless_first' re-order, stably) a list of items by their channel's manual format."""
    items = list(items)
    if not flt:
        return items
    if flt == "faceless_first":
        return sorted(items, key=lambda x: format_of(fmt_by_channel_id.get(key(x))) != "faceless")
    return [x for x in items if matches(format_of(fmt_by_channel_id.get(key(x))), flt)]


def counts(fmt_by_channel_id: dict[int, ChannelFormat], channel_ids) -> dict[str, int]:
    out = {f: 0 for f in CHANNEL_FORMATS}
    for cid in set(channel_ids):
        out[format_of(fmt_by_channel_id.get(cid))] += 1
    return out


FACELESS_APPROACHES = (
    "Narration over stock or licensed B-roll, with on-screen text for every key number",
    "Screen recording or product close-ups with a voiceover (no presenter on camera)",
    "Animated explainer: simple motion graphics, diagrams and maps",
    "Top-list format: one segment per item, each with its own clips and a short caption",
)


def production_note(pref: str) -> str:
    if pref == "faceless":
        return "Made without a presenter on camera: voiceover, B-roll, screen recordings, graphics."
    if pref == "on_camera":
        return "Made with a presenter on camera."
    if pref == "mixed":
        return "Mixes presenter segments with voiceover and B-roll."
    return "Any format."
