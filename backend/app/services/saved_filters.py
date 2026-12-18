"""Saved filters for Discover Channels: a name and the page's own filter values, nothing derived.

Stored as JSON in the existing app_settings table (no migration). Only the filter fields the page
already accepts are kept, so a saved filter can never carry anything the page would not take from
its own form.
"""
from __future__ import annotations

import json
from urllib.parse import parse_qsl, urlencode

from sqlalchemy.orm import Session

from ..models import AppSetting

KEY = "saved_filters:emerging"
MAX_FILTERS = 30
MAX_NAME = 60
# The /emerging filter fields (page and group are left out on purpose: a saved filter is the filter only).
FIELDS = (
    "niche", "status", "created_after", "created_before", "uploaded_after", "method", "region", "label",
    "classification", "candidate", "subniche", "found_after", "found_before", "subs_min", "subs_max",
    "videos_min", "videos_max", "views_min", "views_max", "history", "hidden", "sort", "language",
    "cat_found", "cat_created", "cat_small", "cat_active", "channel_language", "exclude_language", "country",
)


class SavedFilterError(ValueError):
    pass


def clean_query(query: str) -> str:
    """Keep only known, non-empty filter fields, in a fixed order."""
    pairs = dict(parse_qsl((query or "").lstrip("?"), keep_blank_values=False))
    kept = [(k, pairs[k][:100]) for k in FIELDS if pairs.get(k, "").strip()]
    return urlencode(kept)


def list_filters(session: Session) -> list[dict]:
    row = session.get(AppSetting, KEY)
    try:
        data = json.loads(row.value) if row and row.value else []
    except ValueError:
        return []
    return [d for d in data if isinstance(d, dict) and d.get("name") and isinstance(d.get("query"), str)]


def _store(session: Session, items: list[dict]) -> None:
    row = session.get(AppSetting, KEY) or AppSetting(key=KEY)
    row.value = json.dumps(items, ensure_ascii=False)
    session.add(row)


def save_filter(session: Session, name: str, query: str) -> dict:
    name = " ".join((name or "").split())[:MAX_NAME]
    if not name:
        raise SavedFilterError("Give the filter a name.")
    q = clean_query(query)
    if not q:
        raise SavedFilterError("Nothing to save: no filter is on.")
    items = [d for d in list_filters(session) if d["name"].lower() != name.lower()]
    if len(items) >= MAX_FILTERS:
        raise SavedFilterError(f"You already have {MAX_FILTERS} saved filters. Delete one first.")
    item = {"name": name, "query": q}
    items.append(item)
    items.sort(key=lambda d: d["name"].lower())
    _store(session, items)
    return item


def delete_filter(session: Session, name: str) -> bool:
    items = list_filters(session)
    kept = [d for d in items if d["name"].lower() != (name or "").strip().lower()]
    if len(kept) == len(items):
        return False
    _store(session, kept)
    return True
