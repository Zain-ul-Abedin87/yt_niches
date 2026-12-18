"""Creator profile: what one creator tells the app about their channel, kept per research group.

Each research group is one workspace, so a profile never leaks into another group's research or AI context.
Everything here is typed by the creator (or a tester in their own copy). Nothing is read from YouTube, guessed
or scored. A channel named here is "declared": typing a channel never grants its private analytics, which
need Google sign-in for that channel (own_analytics).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from ..models import AppSetting
from . import formats as FMT

KEY = "creator_profile:"
ALL = "_all"
FIELDS = {  # name: (label, max length)
    "channel": ("Your channel (name, @handle or link, as you call it)", 200),
    "niche": ("Niche", 120),
    "sub_niches": ("Sub-niches (comma separated)", 400),
    "format": ("Format you make", 20),
    "audience": ("Who you make videos for", 400),
    "language": ("Language of your videos", 60),
    "country": ("Main audience country or region", 80),
    "style": ("Style (tone, length, editing)", 400),
    "objectives": ("What you want from the next videos", 400),
    "competitors": ("Channels you compare yourself with (comma separated)", 600),
}
LIST_FIELDS = ("sub_niches", "competitors")


class ProfileError(ValueError):
    pass


def _key(group_slug: str | None) -> str:
    k = KEY + (group_slug or ALL)
    if len(k) > 64:  # app_settings.key is 64 characters
        import hashlib
        k = KEY + hashlib.sha256(k.encode("utf-8")).hexdigest()[:40]
    return k


def empty(session: Session, *, tester: bool = False) -> dict:
    """A blank profile. Its format starts at the owner's format preference (Faceless by default); a tester's
    copy starts at "all", because the Faceless default is the owner's choice, not the tester's."""
    p = {k: "" for k in FIELDS}
    p["format"] = "all" if tester else FMT.preference(session)
    for k in LIST_FIELDS:
        p[k] = []
    p["updated_at"] = ""
    return p


def get(session: Session, group_slug: str | None, *, tester: bool = False) -> dict:
    p = empty(session, tester=tester)
    row = session.get(AppSetting, _key(group_slug))
    if row is not None and row.value:
        try:
            stored = json.loads(row.value)
        except ValueError:
            stored = {}
        for k in list(FIELDS) + ["updated_at"]:
            if k in stored:
                p[k] = stored[k]
    return p


def is_set(p: dict) -> bool:
    return any(p.get(k) for k in FIELDS if k != "format")


def _split(text: str) -> list[str]:
    out = []
    for part in (text or "").split(","):
        part = " ".join(part.split())
        if part and part.lower() not in {o.lower() for o in out}:
            out.append(part)
    return out[:20]


def save(session: Session, group_slug: str | None, form: dict) -> dict:
    """Validate and store. Unknown keys are ignored; over-long text is refused, not cut."""
    p = {}
    for k, (label, limit) in FIELDS.items():
        raw = str(form.get(k) or "").strip()
        if len(raw) > limit:
            raise ProfileError(f"{label}: at most {limit} characters.")
        p[k] = _split(raw) if k in LIST_FIELDS else " ".join(raw.split())
    if p["format"] not in FMT.PREFERENCES:
        raise ProfileError("Format must be Faceless, On camera, Mixed or All formats.")
    p["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    row = session.get(AppSetting, _key(group_slug)) or AppSetting(key=_key(group_slug))
    row.value = json.dumps(p, ensure_ascii=False)
    session.add(row)
    session.flush()
    return p


def clear(session: Session, group_slug: str | None) -> None:
    row = session.get(AppSetting, _key(group_slug))
    if row is not None:
        session.delete(row)
        session.flush()


def for_ai(p: dict) -> dict:
    """The part of a profile sent to an AI provider: only what the creator typed, empty fields left out."""
    return {k: p[k] for k in FIELDS if p.get(k)}
