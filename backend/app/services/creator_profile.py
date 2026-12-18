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


def _key(group_slug: str | None, channel_id: int | None = None) -> str:
    """One key per group, and one per channel inside it: a channel's profile never overwrites the group's or
    another channel's."""
    k = KEY + (group_slug or ALL) + (f":ch{int(channel_id)}" if channel_id else "")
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
    p["confirmed_sub_niches"] = []   # sub-niches the creator confirmed from observed shared wording
    p["scope"] = "group"
    p["inherited"] = False
    return p


def _load(session: Session, key: str) -> dict | None:
    row = session.get(AppSetting, key)
    if row is None or not row.value:
        return None
    try:
        return json.loads(row.value)
    except ValueError:
        return {}


def get(session: Session, group_slug: str | None, *, tester: bool = False, channel_id: int | None = None) -> dict:
    """The profile for a group, or for one channel inside it. A channel without its own profile shows the
    group's, marked inherited (read-only until saved as the channel's own)."""
    p = empty(session, tester=tester)
    stored = _load(session, _key(group_slug, channel_id)) if channel_id else None
    if channel_id and stored is not None:
        p["scope"] = "channel"
    else:
        stored = _load(session, _key(group_slug))
        p["inherited"] = bool(channel_id)
    for k in list(FIELDS) + ["updated_at", "confirmed_sub_niches"]:
        if stored and k in stored:
            p[k] = stored[k]
    p["channel_id"] = channel_id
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


def save(session: Session, group_slug: str | None, form: dict, *, channel_id: int | None = None) -> dict:
    """Validate and store. Unknown keys are ignored; over-long text is refused, not cut."""
    p = {}
    for k, (label, limit) in FIELDS.items():
        raw = str(form.get(k) or "").strip()
        if len(raw) > limit:
            raise ProfileError(f"{label}: at most {limit} characters.")
        p[k] = _split(raw) if k in LIST_FIELDS else " ".join(raw.split())
    if p["format"] not in FMT.PREFERENCES:
        raise ProfileError("Format must be Faceless, On camera, Mixed or All formats.")
    prev = _load(session, _key(group_slug, channel_id)) or {}
    # confirmed sub-niches stay confirmed while their name is still in the list
    p["confirmed_sub_niches"] = [c for c in prev.get("confirmed_sub_niches", [])
                                 if c.lower() in {x.lower() for x in p["sub_niches"]}]
    p["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    key = _key(group_slug, channel_id)
    row = session.get(AppSetting, key) or AppSetting(key=key)
    row.value = json.dumps(p, ensure_ascii=False)
    session.add(row)
    session.flush()
    return p


def confirm_sub_niches(session: Session, group_slug: str | None, names: list[str], *,
                       channel_id: int | None = None) -> dict:
    """Add sub-niches the creator ticked from the observed suggestions. They become the creator's own (marked
    confirmed); nothing is added without the tick. Other fields are kept as they are."""
    cur = get(session, group_slug, channel_id=channel_id)
    form = {k: (", ".join(cur[k]) if k in LIST_FIELDS else cur[k]) for k in FIELDS}
    clean = [" ".join(n.split())[:80] for n in names if n and n.strip()][:10]
    form["sub_niches"] = ", ".join(cur["sub_niches"] + [c for c in clean if c.lower() not in
                                                         {x.lower() for x in cur["sub_niches"]}])
    if len(form["sub_niches"]) > FIELDS["sub_niches"][1]:
        raise ProfileError("Too many sub-niches: remove some on the profile page first.")
    p = save(session, group_slug, form, channel_id=channel_id)
    p["confirmed_sub_niches"] = list(dict.fromkeys(cur.get("confirmed_sub_niches", []) + [
        c for c in clean if c.lower() in {x.lower() for x in p["sub_niches"]}]))
    row = session.get(AppSetting, _key(group_slug, channel_id))
    row.value = json.dumps(p, ensure_ascii=False)
    session.flush()
    return p


def clear(session: Session, group_slug: str | None, *, channel_id: int | None = None) -> None:
    row = session.get(AppSetting, _key(group_slug, channel_id))
    if row is not None:
        session.delete(row)
        session.flush()


def for_ai(p: dict) -> dict:
    """The part of a profile sent to an AI provider: only what the creator typed, empty fields left out."""
    return {k: p[k] for k in FIELDS if p.get(k)}
