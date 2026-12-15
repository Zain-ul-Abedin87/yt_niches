"""Suggested competitors and searches, researched by hand and shipped as a file.

Nothing here writes to the database on its own. A suggestion becomes a tracked channel or
a saved search only when the user presses Add (one item, or "Add all" for a section), so
the row it creates is the user's own (DiscoveryQuery.created_by stays "user").

The list lives in backend/app/suggestion_lists/suggestions_*.json. It was researched with free web
searches; it holds handles, names and one-line reasons, never numbers.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import AppSetting, Channel, DiscoveryQuery

DATA_DIR = Path(__file__).resolve().parent.parent / "suggestion_lists"
HIDDEN_KEY = "suggestions.hidden"
GROUP_LABELS = {
    "survival": "Survival and prepper gear", "airguns": "Air rifles and air pistols",
    "crossbows": "Crossbows, slingshots and archery", "bushcraft": "Bushcraft and EDC gear",
    "firearms": "Firearms reviews, news and history",
}
FOR_LABELS = {"legacy": "Survival Legacy", "pulse": "Survival Pulse", "both": "Both channels"}
# How an approved search is saved: US, English, top results from the past year, re-run weekly.
SEARCH_DEFAULTS = {"region_code": "US", "relevance_language": "en", "published_within_days": 365,
                   "max_results": 25, "order": "relevance", "schedule": "weekly"}


@dataclass
class Suggestion:
    id: str
    kind: str          # channel | search
    label: str         # channel name or query text
    group: str
    for_: str
    why: str = ""
    handle: str = ""
    classification: str = ""
    state: str = "new"  # new | added | hidden
    link_id: int | None = None  # the Channel or DiscoveryQuery row once added

    @property
    def group_label(self) -> str:
        return GROUP_LABELS.get(self.group, self.group)

    @property
    def for_label(self) -> str:
        return FOR_LABELS.get(self.for_, self.for_)


def load_sets(data_dir: Path | None = None) -> list[dict]:
    out = []
    for p in sorted((data_dir or DATA_DIR).glob("suggestions_*.json")):
        with p.open(encoding="utf-8") as f:
            out.append(json.load(f))
    return out


def hidden_ids(session: Session) -> set[str]:
    row = session.get(AppSetting, HIDDEN_KEY)
    try:
        return set(json.loads(row.value)) if row and row.value else set()
    except ValueError:
        return set()


def set_hidden(session: Session, ids: set[str]) -> None:
    row = session.get(AppSetting, HIDDEN_KEY) or AppSetting(key=HIDDEN_KEY)
    row.value = json.dumps(sorted(ids))
    session.add(row)


def _channel_for(session: Session, handle: str) -> Channel | None:
    h = handle.lower()
    return session.scalar(select(Channel).where(func.lower(Channel.handle).in_((h, h.lstrip("@")))))


def _search_for(session: Session, text: str) -> DiscoveryQuery | None:
    return session.scalar(select(DiscoveryQuery).where(
        func.lower(DiscoveryQuery.query_text) == text.lower(),
        DiscoveryQuery.region_code == SEARCH_DEFAULTS["region_code"],
        DiscoveryQuery.relevance_language == SEARCH_DEFAULTS["relevance_language"]))


def all_suggestions(session: Session, data_dir: Path | None = None) -> list[Suggestion]:
    hidden = hidden_ids(session)
    out: list[Suggestion] = []
    for s in load_sets(data_dir):
        for c in s.get("channels", []):
            row = _channel_for(session, c["handle"])
            # A channel counts as added once it's tracked or labelled; one the tool only
            # discovered in a search still waits for the user's decision.
            added = row is not None and (row.is_owned or row.classification != "unclassified")
            out.append(Suggestion(c["id"], "channel", c["name"], c["group"], c["for"], c.get("why", ""),
                                  c["handle"], c.get("classification", "niche_competitor"),
                                  "added" if added else ("hidden" if c["id"] in hidden else "new"),
                                  row.id if row else None))
        for q in s.get("searches", []):
            row = _search_for(session, q["query"])
            out.append(Suggestion(q["id"], "search", q["query"], q["group"], q["for"],
                                  state="added" if row else ("hidden" if q["id"] in hidden else "new"),
                                  link_id=row.id if row else None))
    return out


def meta(data_dir: Path | None = None) -> list[dict]:
    return [{"name": s.get("name", ""), "researched": s.get("researched", ""), "how": s.get("how", "")}
            for s in load_sets(data_dir)]


SUGGESTION_GROUPS = {"survival": "firearms-survival"}  # the suggestion file's own group names


def research_group_for(session: Session, suggestion_group: str | None):
    """The research group a suggestion set belongs to, from the file's own label (not a guess)."""
    from .groups import get_group
    slug = SUGGESTION_GROUPS.get((suggestion_group or "").lower())
    return get_group(session, slug) if slug else None


def approve(session: Session, client, ids: list[str], data_dir: Path | None = None) -> tuple[list[str], list[str]]:
    """Add the chosen suggestions. Returns (added labels, problems). Commits after each item."""
    from .channels import add_external_channel
    from .discovery import add_query

    wanted = set(ids)
    added, problems = [], []
    for s in all_suggestions(session, data_dir):
        if s.id not in wanted or s.state == "added":
            continue
        try:
            grp = research_group_for(session, s.group_label)
            if s.kind == "channel":
                if client is None:
                    raise RuntimeError("no API key set")
                ch, _ = add_external_channel(session, client, s.handle, classification=s.classification,
                                             niche_label=s.group_label, track=True)
                if grp is not None:
                    from .groups import CLASSIFICATION_ROLE, link_channel
                    link_channel(session, ch, grp, CLASSIFICATION_ROLE.get(s.classification, "research"),
                                 reason="From the suggestions list (you pressed Add)")
            else:
                add_query(session, s.label, niche=s.group_label, group=grp, **SEARCH_DEFAULTS)
            session.commit()
            added.append(s.label)
        except Exception as exc:  # one bad handle shouldn't stop the rest
            session.rollback()
            problems.append(f"{s.label}: {exc}")
    return added, problems
