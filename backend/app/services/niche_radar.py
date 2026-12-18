"""Explore Niches (Global Niche Radar): a category library and what stored research shows for each.

Nothing here calls YouTube, an AI model or any paid service, and nothing is invented:

* The category library is the owner's configuration. It starts from the suggested categories below
  (editorial suggestions, labelled as such) and is copied into the existing app_settings table as
  JSON the first time the owner changes it, so no migration is needed.
* Each card is filled only from rows already stored: saved searches (DiscoveryQuery), their search
  results (DiscoveryHit) and channel metadata (Channel). A category with no stored research says
  "Not researched yet" and offers to save a search; it never shows a number it doesn't have.
* No derived metrics: no growth, ratios, scores, monthly or median views, "breakout" or outlier
  labels. Channel counts are counts of stored rows.
* Owned channels, ignored channels and channels the owner marked "Not relevant" are left out of
  examples. Research groups stay apart: with a group chosen, only that group's searches count.
* Languages come from YouTube's own channel field (defaultLanguage) or read "unknown"; the search
  language of a query is never taken as a channel's language.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AppSetting, Channel, ChannelLabel, ChannelSnapshot, DiscoveryHit, DiscoveryQuery, Niche

KEY = "niche_radar:categories"
MAX_CATEGORIES = 80
MAX_NAME = 60
MAX_DESCRIPTION = 300
MAX_SUB_NICHES = 20
MAX_SEEDS = 10
MAX_SEED = 120
EXAMPLES = 5
UNKNOWN_LANGUAGE = "unknown"

STATUS_NOT_RESEARCHED = "not_researched"
STATUS_SAVED = "saved_not_run"
STATUS_RESEARCHED = "researched"
STATUS_TEXT = {
    STATUS_NOT_RESEARCHED: "Not researched yet",
    STATUS_SAVED: "Searches saved, not run yet",
    STATUS_RESEARCHED: "Researched",
}
STALE_DAYS = 30
FRESH_OK, FRESH_STALE, FRESH_NEVER = "fresh", "stale", "never"
FRESH_TEXT = {FRESH_OK: "Up to date (run in the last 30 days)",
              FRESH_STALE: "Stale: last run more than 30 days ago",
              FRESH_NEVER: "Never run"}
SORTS = {"order": "Your order", "az": "A to Z", "za": "Z to A", "recent": "Last researched first"}
STATUS_FILTERS = {"": "Any status", STATUS_RESEARCHED: "Researched", STATUS_SAVED: "Saved, not run",
                  STATUS_NOT_RESEARCHED: "Not researched yet"}


# Category families (U2 category filtering). An editorial grouping that you can change per category; it is
# not a YouTube category and not derived from any data. Categories that are not in this map (your own)
# start in OWN_FAMILY until you pick another family.
FAMILIES = {
    "Tech and science": ["Technology", "AI", "Science", "Engineering", "Education"],
    "Money and business": ["Finance", "Business", "Luxury"],
    "Stories and documentary": ["History", "Documentary", "True crime", "Celebrity", "Geography"],
    "Health and lifestyle": ["Health", "Fitness", "Lifestyle", "Travel", "Nature and plants"],
    "Entertainment": ["Entertainment", "Gaming", "Sports"],
    "Vehicles and outdoors": ["Automotive", "Firearms and survival"],
}
OWN_FAMILY = "Your own categories"
_FAMILY_BY_NAME = {name.lower(): fam for fam, names in FAMILIES.items() for name in names}


def default_family(name: str) -> str:
    return _FAMILY_BY_NAME.get((name or "").strip().lower(), OWN_FAMILY)


def family_names(cats: list["Category"] | None = None) -> list[str]:
    out = list(FAMILIES) + [OWN_FAMILY]
    for c in cats or []:
        if c.family and c.family not in out:
            out.append(c.family)
    return out


class NicheRadarError(ValueError):
    pass


def _sub(name: str, *seeds: str) -> dict:
    return {"name": name, "seeds": list(seeds)}


# Suggested starting categories (editorial, not research). Seeds are search phrases to try, nothing more.
DEFAULT_CATEGORIES: list[dict] = [
    {"name": "Technology", "description": "Gadgets, devices and how tech products work.",
     "seeds": ["new technology explained"],
     "sub_niches": [_sub("Gadget reviews", "gadget review"), _sub("Future tech", "future technology"),
                    _sub("Smart home", "smart home devices")]},
    {"name": "AI", "description": "Artificial intelligence tools, news and explainers.",
     "seeds": ["ai tools explained"],
     "sub_niches": [_sub("AI tools", "best ai tools"), _sub("AI news", "ai news this week"),
                    _sub("AI tutorials", "how to use ai")]},
    {"name": "History", "description": "Historical events, people and places.",
     "seeds": ["history documentary"],
     "sub_niches": [_sub("Ancient history", "ancient history documentary"),
                    _sub("Military history", "military history explained"),
                    _sub("Medieval battles", "medieval battle explained")]},
    {"name": "Documentary", "description": "Long-form investigative and explainer documentaries.",
     "seeds": ["documentary"],
     "sub_niches": [_sub("Investigations", "investigative documentary"),
                    _sub("Mini documentaries", "mini documentary")]},
    {"name": "Science", "description": "Physics, space, biology and how the world works.",
     "seeds": ["science explained"],
     "sub_niches": [_sub("Space", "space documentary"), _sub("Physics", "physics explained")]},
    {"name": "Education", "description": "Lessons, study help and skills.",
     "seeds": ["learn explained simply"],
     "sub_niches": [_sub("Study tips", "study tips"), _sub("Language learning", "learn a language")]},
    {"name": "Finance", "description": "Personal finance, investing basics and money explainers.",
     "seeds": ["personal finance explained"],
     "sub_niches": [_sub("Budgeting", "budgeting tips"), _sub("Investing basics", "investing for beginners")]},
    {"name": "Business", "description": "Companies, brands and how businesses work.",
     "seeds": ["business explained"],
     "sub_niches": [_sub("Company stories", "how this company"), _sub("Who makes it", "who really makes")]},
    {"name": "Automotive", "description": "Cars, trucks, motorcycles and car collections.",
     "seeds": ["car documentary"],
     "sub_niches": [_sub("Classic cars", "classic car collection"), _sub("Trucks", "truck review"),
                    _sub("Car tools", "car emergency tools")]},
    {"name": "Engineering", "description": "How things are built and machines work.",
     "seeds": ["engineering explained"],
     "sub_niches": [_sub("Mega projects", "mega project engineering"),
                    _sub("How it's made", "how it's made factory")]},
    {"name": "Health", "description": "General health information from reliable sources.",
     "seeds": ["health explained"], "sub_niches": [_sub("Sleep", "sleep science")]},
    {"name": "Fitness", "description": "Training, workouts and exercise science.",
     "seeds": ["workout routine"],
     "sub_niches": [_sub("Home workouts", "home workout"), _sub("Strength training", "strength training")]},
    {"name": "Entertainment", "description": "Film, TV, music and pop culture.",
     "seeds": ["movie explained"], "sub_niches": [_sub("Movie explainers", "movie ending explained")]},
    {"name": "Celebrity", "description": "Public figures and their stories.",
     "seeds": ["celebrity story"], "sub_niches": [_sub("Celebrity collections", "celebrity car collection")]},
    {"name": "True crime", "description": "Case stories told from public records.",
     "seeds": ["true crime documentary"], "sub_niches": [_sub("Cold cases", "cold case documentary")]},
    {"name": "Lifestyle", "description": "Everyday life, home and routines.",
     "seeds": ["lifestyle vlog"], "sub_niches": [_sub("Home and garden", "lawn care tips")]},
    {"name": "Luxury", "description": "Luxury goods, homes and collections.",
     "seeds": ["luxury lifestyle"], "sub_niches": [_sub("Luxury cars", "luxury car collection")]},
    {"name": "Firearms and survival", "description": "Firearms, airguns, crossbows, survival and prepper gear.",
     "seeds": ["survival gear"],
     "sub_niches": [_sub("Airguns", "pcp air rifle"), _sub("Crossbows", "crossbow review"),
                    _sub("Survival gear", "survival gadgets"), _sub("Firearms reviews", "rifle review")]},
    {"name": "Nature and plants", "description": "Plants, gardening, wildlife and nature.",
     "seeds": ["plants documentary"], "sub_niches": [_sub("Gardening", "gardening tips")]},
    {"name": "Geography", "description": "Countries, maps and places.",
     "seeds": ["geography explained"], "sub_niches": [_sub("Maps", "maps explained")]},
    {"name": "Travel", "description": "Places to go and how to travel.",
     "seeds": ["travel guide"], "sub_niches": [_sub("Budget travel", "budget travel tips")]},
    {"name": "Gaming", "description": "Games, gameplay and gaming news.",
     "seeds": ["gaming news"], "sub_niches": [_sub("Game reviews", "game review")]},
    {"name": "Sports", "description": "Sports stories, analysis and highlights.",
     "seeds": ["sports documentary"], "sub_niches": [_sub("Sports stories", "sports story documentary")]},
]


@dataclass
class SubNiche:
    name: str
    seeds: list[str] = field(default_factory=list)


@dataclass
class Category:
    slug: str
    name: str
    description: str = ""
    enabled: bool = True
    custom: bool = False
    seeds: list[str] = field(default_factory=list)
    sub_niches: list[SubNiche] = field(default_factory=list)
    family: str = ""

    def all_seeds(self) -> list[str]:
        out, seen = [], set()
        for s in self.seeds + [x for sn in self.sub_niches for x in sn.seeds]:
            if _norm(s) not in seen:
                seen.add(_norm(s))
                out.append(s)
        return out

    def to_dict(self) -> dict:
        return {"slug": self.slug, "name": self.name, "description": self.description, "enabled": self.enabled,
                "custom": self.custom, "seeds": list(self.seeds),
                "sub_niches": [{"name": s.name, "seeds": list(s.seeds)} for s in self.sub_niches],
                "family": self.family}


def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text or "").casefold().split())


def slugify(name: str) -> str:
    """ASCII slug from a name; names with no ASCII letters (Arabic, Urdu, ...) get a stable hashed slug."""
    base = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:48]
    if not base:
        base = "c-" + hashlib.sha256(_norm(name).encode()).hexdigest()[:10]
    return base


def _clean_text(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _clean_seeds(values) -> list[str]:
    out, seen = [], set()
    for v in values or []:
        s = _clean_text(v, MAX_SEED)
        if s and _norm(s) not in seen:
            seen.add(_norm(s))
            out.append(s)
    return out[:MAX_SEEDS]


def _from_dict(d: dict, *, custom_default: bool) -> Category | None:
    if not isinstance(d, dict):
        return None
    name = _clean_text(d.get("name"), MAX_NAME)
    if not name:
        return None
    subs = []
    for s in d.get("sub_niches") or []:
        if isinstance(s, dict) and _clean_text(s.get("name"), MAX_NAME):
            subs.append(SubNiche(_clean_text(s.get("name"), MAX_NAME), _clean_seeds(s.get("seeds"))))
    return Category(slug=_clean_text(d.get("slug"), 64) or slugify(name), name=name,
                    description=_clean_text(d.get("description"), MAX_DESCRIPTION),
                    enabled=bool(d.get("enabled", True)), custom=bool(d.get("custom", custom_default)),
                    seeds=_clean_seeds(d.get("seeds")), sub_niches=subs[:MAX_SUB_NICHES],
                    family=_clean_text(d.get("family"), MAX_NAME) or default_family(name))


def default_categories() -> list[Category]:
    return [c for c in (_from_dict(d, custom_default=False) for d in DEFAULT_CATEGORIES) if c]


def load_categories(session: Session) -> list[Category]:
    """The owner's library, or the suggested defaults when it was never changed."""
    row = session.get(AppSetting, KEY)
    if not row or not row.value:
        return default_categories()
    try:
        data = json.loads(row.value)
    except ValueError:
        return default_categories()
    cats = [c for c in (_from_dict(d, custom_default=True) for d in (data if isinstance(data, list) else [])) if c]
    return cats


def _store(session: Session, cats: list[Category]) -> None:
    row = session.get(AppSetting, KEY) or AppSetting(key=KEY)
    row.value = json.dumps([c.to_dict() for c in cats], ensure_ascii=False)
    session.add(row)


def get_category(session: Session, slug: str) -> Category | None:
    return next((c for c in load_categories(session) if c.slug == slug), None)


def parse_sub_niches(text: str) -> list[SubNiche]:
    """One sub-niche per line: "Name: seed one, seed two". A line with no colon uses its name as the seed."""
    subs, seen = [], set()
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        name, _, seeds = line.partition(":")
        name = _clean_text(name, MAX_NAME)
        if not name or _norm(name) in seen:
            continue
        seen.add(_norm(name))
        seed_list = _clean_seeds(seeds.split(",")) if seeds.strip() else [name]
        subs.append(SubNiche(name, seed_list))
    if len(subs) > MAX_SUB_NICHES:
        raise NicheRadarError(f"Keep it to {MAX_SUB_NICHES} sub-niches per category.")
    return subs


def format_sub_niches(cat: Category) -> str:
    return "\n".join(f"{s.name}: {', '.join(s.seeds)}" for s in cat.sub_niches)


# Page names under /niches/ that a category slug must never take.
RESERVED_SLUGS = {"methodology"}


def save_category(session: Session, *, name: str, description: str = "", seeds: str = "",
                  sub_niches: str = "", slug: str | None = None, family: str | None = None) -> Category:
    """Add a custom category (slug None) or edit one. Names are unique, ignoring case."""
    name = _clean_text(name, MAX_NAME)
    if not name:
        raise NicheRadarError("Give the category a name.")
    seed_list = _clean_seeds((seeds or "").split(","))
    subs = parse_sub_niches(sub_niches)
    if not seed_list and not subs:
        seed_list = [name]
    cats = load_categories(session)
    for c in cats:
        if _norm(c.name) == _norm(name) and c.slug != slug:
            raise NicheRadarError(f'A category called "{c.name}" already exists.')
    if slug:
        cat = next((c for c in cats if c.slug == slug), None)
        if cat is None:
            raise NicheRadarError("That category no longer exists.")
        cat.name, cat.description, cat.seeds, cat.sub_niches = name, _clean_text(description, MAX_DESCRIPTION), \
            seed_list, subs
        if family is not None:
            cat.family = _clean_text(family, MAX_NAME) or default_family(name)
    else:
        if len(cats) >= MAX_CATEGORIES:
            raise NicheRadarError(f"You already have {MAX_CATEGORIES} categories. Delete one first.")
        new_slug, taken, n = slugify(name), {c.slug for c in cats} | RESERVED_SLUGS, 2
        candidate = new_slug
        while candidate in taken:
            candidate, n = f"{new_slug}-{n}", n + 1
        cat = Category(slug=candidate, name=name, description=_clean_text(description, MAX_DESCRIPTION),
                       custom=True, seeds=seed_list, sub_niches=subs,
                       family=_clean_text(family or "", MAX_NAME) or default_family(name))
        cats.append(cat)
    _store(session, cats)
    return cat


def set_enabled(session: Session, slug: str, enabled: bool) -> Category:
    cats = load_categories(session)
    cat = next((c for c in cats if c.slug == slug), None)
    if cat is None:
        raise NicheRadarError("That category no longer exists.")
    cat.enabled = enabled
    _store(session, cats)
    return cat


def move(session: Session, slug: str, direction: str) -> None:
    cats = load_categories(session)
    i = next((n for n, c in enumerate(cats) if c.slug == slug), None)
    if i is None:
        raise NicheRadarError("That category no longer exists.")
    j = i - 1 if direction == "up" else i + 1
    if 0 <= j < len(cats):
        cats[i], cats[j] = cats[j], cats[i]
        _store(session, cats)


def delete_category(session: Session, slug: str) -> None:
    """Only custom categories can be deleted; suggested ones are turned off instead. Stored research stays."""
    cats = load_categories(session)
    cat = next((c for c in cats if c.slug == slug), None)
    if cat is None:
        raise NicheRadarError("That category no longer exists.")
    if not cat.custom:
        raise NicheRadarError(f'"{cat.name}" is a suggested category: turn it off instead of deleting it.')
    _store(session, [c for c in cats if c.slug != slug])


def restore_defaults(session: Session) -> int:
    """Add back any suggested category that is missing (by name). Changes nothing else. Returns how many."""
    cats = load_categories(session)
    have = {_norm(c.name) for c in cats} | {c.slug for c in cats}
    added = [d for d in default_categories() if _norm(d.name) not in have and d.slug not in have]
    if added:
        _store(session, cats + added)
    return len(added)


# ---- What stored research shows for a category ------------------------------------------------

@dataclass
class ChannelExample:
    id: int
    youtube_channel_id: str
    title: str
    handle: str | None
    thumbnail_url: str | None
    subscribers: int | None
    subscribers_hidden: bool
    videos: int | None
    created_at: datetime | None
    language: str
    country: str | None
    stats_date: datetime | None = None


def _latest_snapshots(session: Session, channel_ids: list[int]) -> dict[int, ChannelSnapshot]:
    """The newest stored statistics row per channel (raw values; nothing computed from them)."""
    out: dict[int, ChannelSnapshot] = {}
    if not channel_ids:
        return out
    for snap in session.scalars(select(ChannelSnapshot).where(ChannelSnapshot.channel_id.in_(channel_ids))
                                .order_by(ChannelSnapshot.collected_at, ChannelSnapshot.id)):
        out[snap.channel_id] = snap
    return out


@dataclass
class VideoExample:
    youtube_video_id: str
    title: str
    channel_title: str | None
    published_at: datetime | None
    observed_at: datetime


@dataclass
class CategoryCard:
    category: Category
    status: str
    n_queries: int = 0
    n_queries_run: int = 0
    last_researched: datetime | None = None
    n_channels: int = 0
    channels: list[ChannelExample] = field(default_factory=list)
    videos: list[VideoExample] = field(default_factory=list)
    languages: list[tuple[str, int]] = field(default_factory=list)
    sub_status: dict[str, str] = field(default_factory=dict)
    n_videos: int = 0
    n_scheduled: int = 0  # saved searches set to daily or weekly (they run only through the daily job)

    @property
    def status_text(self) -> str:
        return STATUS_TEXT[self.status]

    def freshness(self, now: datetime | None = None) -> str:
        """fresh / stale / never: stale when the newest run is older than STALE_DAYS (stored search results
        are kept 30 days, so older research may already be partly gone)."""
        if self.last_researched is None:
            return FRESH_NEVER
        now = now or datetime.now(timezone.utc)
        last = self.last_researched if self.last_researched.tzinfo else \
            self.last_researched.replace(tzinfo=timezone.utc)
        return FRESH_STALE if (now - last).days > STALE_DAYS else FRESH_OK


# ---------------------------------------------------------------- search-to-niche mapping (Milestone I, F12)
# A saved search belongs to a category when it is linked to the category's niche or its text is one of the
# category's seeds (_queries_for). Inside the category, it maps to a sub-niche by its own words only:
#   exact:   its text is one of that sub-niche's seeds (after case/space normalisation);
#   related: every meaningful word of a seed, or of the sub-niche's name, is in the search's words
#            (text_match.terms: stopwords such as "review" and "best" dropped, simple plural/-ing stems).
# When several sub-niches relate, only the one(s) whose matched wording has the most words are kept, so
# "pcp air rifle review" maps to Airguns ("pcp air rifle") and not also to Firearms reviews ("rifle review").
# A linked search that matches no sub-niche stays "linked to the niche". Nothing is stored, nothing is scored.
MATCH_EXACT = "exact"
MATCH_RELATED = "related"
MATCH_TEXT = {MATCH_EXACT: "exact seed", MATCH_RELATED: "related search"}


@dataclass
class QueryMapping:
    query: DiscoveryQuery
    kind: str                         # "exact" | "related" | "niche" (linked to the niche, no sub-niche words)
    sub_niches: list[str] = field(default_factory=list)
    seed: str = ""                    # the seed (or sub-niche name) whose words matched
    top_seed: str = ""                # a category-level seed this search is exact for or related to

    @property
    def label(self) -> str:
        if self.kind == MATCH_EXACT:
            return f'exact seed "{self.seed}"'
        if self.kind == MATCH_RELATED:
            return f'related: has every word of "{self.seed}"'
        return "linked to the niche (no sub-niche words)"


def seed_relation(seed: str, text: str) -> str | None:
    """'exact' when `text` is the seed itself, 'related' when it contains every meaningful word of the seed."""
    from .text_match import terms
    if _norm(seed) == _norm(text):
        return MATCH_EXACT
    want = set(terms(seed))
    return MATCH_RELATED if want and want <= set(terms(text)) else None


def map_query(cat: Category, q: DiscoveryQuery) -> QueryMapping:
    from .text_match import terms
    text = q.query_text
    best: list[tuple[int, int, str, str]] = []   # (exact?, matched word count, sub-niche, seed or name)
    for sn in cat.sub_niches:
        for cand in list(sn.seeds) + [sn.name]:
            rel = seed_relation(cand, text)
            if rel is None:
                continue
            best.append((1 if rel == MATCH_EXACT and cand in sn.seeds else 0, len(set(terms(cand))), sn.name, cand))
    top = ""
    for s in cat.seeds:
        if seed_relation(s, text):
            top = s
            break
    if not best:
        if top:
            kind = MATCH_EXACT if _norm(top) == _norm(text) else MATCH_RELATED
            return QueryMapping(q, kind, [], top, top)
        return QueryMapping(q, "niche", [], "", "")
    if any(b[0] for b in best):
        best = [b for b in best if b[0]]
    else:
        most = max(b[1] for b in best)
        best = [b for b in best if b[1] == most]
    subs = list(dict.fromkeys(b[2] for b in best))
    return QueryMapping(q, MATCH_EXACT if best[0][0] else MATCH_RELATED, subs, best[0][3], top)


def queries_for_sub_niche(cat: Category, queries: list[DiscoveryQuery], sub_niche: str) -> list[DiscoveryQuery]:
    want = _norm(sub_niche)
    return [q for q in queries if want in {_norm(s) for s in map_query(cat, q).sub_niches}]


def queries_for_seed(queries: list[DiscoveryQuery], seed: str) -> list[tuple[DiscoveryQuery, str]]:
    """The saved searches that ran this seed exactly or a search containing all of its words."""
    out = []
    for q in queries:
        rel = seed_relation(seed, q.query_text)
        if rel:
            out.append((q, rel))
    return sorted(out, key=lambda t: (t[1] != MATCH_EXACT, t[0].query_text.lower(), t[0].id))


def _queries_for(session: Session, cat: Category, group) -> list[DiscoveryQuery]:
    """Saved searches that belong to a category: its niche (same name) or a query whose text is one of its
    seeds. With a research group chosen, only that group's searches (or searches of its niches) count."""
    seeds = {_norm(s) for s in cat.all_seeds()}
    stmt = select(DiscoveryQuery, Niche.name, Niche.group_id).outerjoin(Niche, DiscoveryQuery.niche_id == Niche.id)
    out = []
    for q, niche_name, niche_group in session.execute(stmt).all():
        if not (_norm(niche_name or "") == _norm(cat.name) or _norm(q.query_text) in seeds):
            continue
        if group is not None and q.group_id != group.id and niche_group != group.id:
            continue
        out.append(q)
    return out


def _hidden_channel_ids(session: Session) -> set[int]:
    return set(session.scalars(select(ChannelLabel.channel_id).where(ChannelLabel.label == "not_relevant")))


def build_card(session: Session, cat: Category, group=None, *, hidden: set[int] | None = None) -> CategoryCard:
    queries = _queries_for(session, cat, group)
    if not queries:
        return CategoryCard(cat, STATUS_NOT_RESEARCHED,
                            sub_status={s.name: STATUS_NOT_RESEARCHED for s in cat.sub_niches})
    run = [q for q in queries if q.last_run_at is not None]
    card = CategoryCard(cat, STATUS_RESEARCHED if run else STATUS_SAVED, n_queries=len(queries),
                        n_queries_run=len(run), last_researched=max((q.last_run_at for q in run), default=None),
                        n_scheduled=sum(1 for q in queries if q.enabled and q.schedule in ("daily", "weekly")))
    for sn in cat.sub_niches:
        mine = queries_for_sub_niche(cat, queries, sn.name)
        card.sub_status[sn.name] = (STATUS_RESEARCHED if any(q.last_run_at for q in mine)
                                    else STATUS_SAVED if mine else STATUS_NOT_RESEARCHED)
    hits = session.scalars(select(DiscoveryHit).where(DiscoveryHit.query_id.in_([q.id for q in queries]))
                           .order_by(DiscoveryHit.observed_at.desc(), DiscoveryHit.result_position)).all()
    if not hits:
        return card
    hidden = _hidden_channel_ids(session) if hidden is None else hidden
    yt_ids = {h.youtube_channel_id for h in hits}
    channels = {c.youtube_channel_id: c for c in session.scalars(
        select(Channel).where(Channel.youtube_channel_id.in_(yt_ids)))}

    def shown(yt_id: str) -> Channel | None:
        c = channels.get(yt_id)
        if c is None or c.is_owned or c.tracking_status == "ignored" or c.id in hidden:
            return None
        return c

    seen_ch: list[Channel] = []
    lang_counts: dict[str, int] = {}
    for h in hits:
        c = shown(h.youtube_channel_id)
        if c is not None and c not in seen_ch:
            seen_ch.append(c)
            lang = (c.default_language or "").strip() or UNKNOWN_LANGUAGE
            lang_counts[lang] = lang_counts.get(lang, 0) + 1
    card.n_channels = len(seen_ch)
    card.languages = sorted(lang_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    snaps = _latest_snapshots(session, [c.id for c in seen_ch[:EXAMPLES]])
    card.channels = []
    for c in seen_ch[:EXAMPLES]:
        sn = snaps.get(c.id)
        hidden_subs = bool(sn and sn.subscriber_count_hidden)
        card.channels.append(ChannelExample(
            id=c.id, youtube_channel_id=c.youtube_channel_id, title=c.title or c.handle or c.youtube_channel_id,
            handle=c.handle, thumbnail_url=c.thumbnail_url,
            subscribers=None if (sn is None or hidden_subs) else sn.subscriber_count,
            subscribers_hidden=hidden_subs, videos=sn.video_count if sn else None, created_at=c.channel_created_at,
            language=(c.default_language or "").strip() or UNKNOWN_LANGUAGE, country=c.country,
            stats_date=sn.collected_at if sn else None))
    seen_v: set[str] = set()
    for h in hits:
        c = shown(h.youtube_channel_id)
        if c is None or h.youtube_video_id in seen_v:
            continue
        seen_v.add(h.youtube_video_id)
        if len(card.videos) < EXAMPLES:
            card.videos.append(VideoExample(h.youtube_video_id, h.video_title or h.youtube_video_id,
                                            c.title, h.video_published_at, h.observed_at))
    card.n_videos = len(seen_v)
    return card


def explore(session: Session, group=None, *, q: str = "", status: str = "", sort: str = "order",
            show_disabled: bool = False, family: str = "", language: str = "",
            freshness: str = "") -> list[CategoryCard]:
    """Cards for the Explore Niches page, filtered and sorted. Reads stored rows only.
    family: the editorial family; language: keep cards whose stored channels include that channel language
    (a two-letter code, or "unknown"); freshness: fresh / stale / never."""
    hidden = _hidden_channel_ids(session)
    cats = [c for c in load_categories(session) if show_disabled or c.enabled]
    if family:
        cats = [c for c in cats if _norm(c.family) == _norm(family)]
    needle = _norm(q)
    if needle:
        cats = [c for c in cats if needle in _norm(" ".join([c.name, c.description]
                                                            + [s.name for s in c.sub_niches] + c.all_seeds()))]
    cards = [build_card(session, c, group, hidden=hidden) for c in cats]
    if status in STATUS_TEXT:
        cards = [k for k in cards if k.status == status]
    lang = (language or "").strip().lower()
    if lang:
        cards = [k for k in cards if any(code.lower().split("-")[0] == lang.split("-")[0] or code.lower() == lang
                                         for code, _ in k.languages)]
    if freshness in FRESH_TEXT:
        cards = [k for k in cards if k.freshness() == freshness]
    if sort == "az":
        cards.sort(key=lambda k: _norm(k.category.name))
    elif sort == "za":
        cards.sort(key=lambda k: _norm(k.category.name), reverse=True)
    elif sort == "recent":
        cards.sort(key=lambda k: (k.last_researched is None, -(k.last_researched.timestamp()
                                                               if k.last_researched else 0)))
    return cards


def seed_belongs(cat: Category, seed: str) -> bool:
    return _norm(seed) in {_norm(s) for s in cat.all_seeds()}
