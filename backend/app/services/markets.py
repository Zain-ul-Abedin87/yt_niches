"""Geographic and language research: one search in several markets, and saved searches side by side.

The owner types one search and picks markets. Each market is stored as its own
discovery query (same text, different regionCode), so it runs, schedules and
expires exactly like any other query. Nothing here ranks, scores, counts or
compares numbers: the comparison view lists what YouTube returned in each market
on its latest run, in the order the API returned it, with the time it was observed.

Cost: every market is one search.list call (1 unit of the search bucket) per run.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Channel, DiscoveryHit, DiscoveryQuery
from .discovery import InvalidQuery, add_query

# English-speaking markets the owner targets ("United States" and "global English").
# regionCode values are ISO 3166-1 alpha-2, as search.list expects.
ENGLISH_MARKETS: dict[str, str] = {
    "US": "United States",
    "GB": "United Kingdom",
    "CA": "Canada",
    "AU": "Australia",
    "NZ": "New Zealand",
    "IE": "Ireland",
}
# German-speaking markets, for German-language channels. Switzerland also has French and Italian
# speakers; relevanceLanguage only tells search which language to prefer, it doesn't filter.
GERMAN_MARKETS: dict[str, str] = {
    "DE": "Germany",
    "AT": "Austria",
    "CH": "Switzerland",
}
# Every market the forms offer, in display order, and the groups they are offered in:
# (group label, default relevanceLanguage, markets, checked by default).
KNOWN_MARKETS: dict[str, str] = {**ENGLISH_MARKETS, **GERMAN_MARKETS}
MARKET_GROUPS: tuple[tuple[str, str, dict[str, str], bool], ...] = (
    ("English-speaking", "en", ENGLISH_MARKETS, True),
    ("German-speaking", "de", GERMAN_MARKETS, True),
)
DEFAULT_MARKETS: tuple[str, ...] = tuple(ENGLISH_MARKETS)
SIDE_BY_SIDE_MIN, SIDE_BY_SIDE_MAX = 2, 5


def market_name(code: str | None) -> str:
    if not code:
        return "any region"
    return KNOWN_MARKETS.get(code.upper(), code.upper())


def parse_markets(value: str | list[str] | tuple[str, ...] | None) -> list[str]:
    """'us, gb' or ['US', 'GB'] -> ['US', 'GB']. Keeps order, drops repeats, checks the code shape."""
    if value is None:
        return list(DEFAULT_MARKETS)
    items = value.replace(";", ",").split(",") if isinstance(value, str) else list(value)
    out: list[str] = []
    for raw in items:
        code = (raw or "").strip().upper()
        if not code:
            continue
        if len(code) != 2 or not code.isalpha():
            raise InvalidQuery(f"'{raw}' is not a two-letter region code (for example US, GB, CA).")
        if code not in out:
            out.append(code)
    if not out:
        raise InvalidQuery("Pick at least one market.")
    return out


def add_market_queries(
    session: Session, query_text: str, markets: str | list[str] | None = None, *,
    language: str | None = "en", niche: str | None = None, published_within_days: int | None = 30,
    max_results: int = 25, order: str = "relevance", schedule: str = "manual",
    group: str | int | None = None,
) -> list[tuple[DiscoveryQuery, bool]]:
    """Store the same typed search once per market. Returns [(query, created)] in market order.
    A market that already has this search keeps its existing settings."""
    codes = parse_markets(markets)
    return [add_query(session, query_text, niche=niche, region_code=code, relevance_language=language,
                      published_within_days=published_within_days, max_results=max_results,
                      order=order, schedule=schedule, group=group) for code in codes]


def search_cost(n_markets: int) -> str:
    return f"{n_markets} search unit{'s' if n_markets != 1 else ''} per run (1 per market)"


@dataclass
class MarketResult:
    query: DiscoveryQuery
    market: str
    observed_at: datetime | None = None
    hits: list[DiscoveryHit] = field(default_factory=list)


@dataclass
class MarketComparison:
    query_text: str
    language: str | None
    markets: list[MarketResult]
    # channel id -> {region code: first position returned in that market's latest run}
    presence: dict[str, dict[str, int]]
    channels: dict[str, Channel]

    def presence_rows(self) -> list[tuple[str, Channel | None, dict[str, int]]]:
        """Channels returned in any market, sorted by name (not by any number)."""
        def key(cid: str) -> tuple[str, str]:
            ch = self.channels.get(cid)
            return ((ch.title or "").lower() if ch else "~", cid)
        return [(cid, self.channels.get(cid), self.presence[cid]) for cid in sorted(self.presence, key=key)]


def compare_markets(session: Session, query_text: str, language: str | None = "en",
                    group=None) -> MarketComparison:
    """Latest stored run of every market that has this exact search text (and language).

    The same text can be saved in two research groups (one market each). Those runs are never merged: pass
    group= to pick one, otherwise the comparison is refused (audit 16 Dec 2026). Global searches (no group)
    sit beside any one group's searches."""
    text = " ".join((query_text or "").split())
    if not text:
        raise InvalidQuery("Query is empty.")
    lang = (language or "").lower() or None
    stmt = select(DiscoveryQuery).where(DiscoveryQuery.query_text == text)
    stmt = stmt.where(DiscoveryQuery.relevance_language.is_(None) if lang is None
                      else DiscoveryQuery.relevance_language == lang)
    queries = list(session.scalars(stmt))
    from . import groups as G
    if group is not None and str(group).lower() != G.SCOPE_ALL:
        gid = G.get_group(session, group).id
        queries = [q for q in queries if q.group_id in (None, gid)]
    groups = {q.group_id for q in queries if q.group_id is not None}
    if len(groups) > 1:
        names = {g.id: g.name for g in G.list_groups(session)}
        raise InvalidQuery("This search text is saved in different research groups (" +
                           ", ".join(sorted(names.get(i, str(i)) for i in groups)) +
                           "), so its markets aren't merged. Choose one group.")
    order = list(KNOWN_MARKETS)
    queries.sort(key=lambda q: (order.index(q.region_code) if q.region_code in order else len(order),
                                q.region_code or "", q.id))
    results, presence, channels = _latest_runs(session, queries, lambda q: q.region_code or "any")
    return MarketComparison(query_text=text, language=lang, markets=results, presence=presence, channels=channels)


def _latest_runs(session: Session, queries: list[DiscoveryQuery], key) -> tuple[
        list[MarketResult], dict[str, dict[str, int]], dict[str, Channel]]:
    """Each query's latest stored run, in API order, plus where each channel appeared.
    `key(query)` names the column the query's results go under."""
    results: list[MarketResult] = []
    presence: dict[str, dict[str, int]] = {}
    for q in queries:
        # The latest run is the query's last_run_at; its hits carry that exact observation time.
        # A run that returned nothing shows as run, with no results (not as older results).
        last = q.last_run_at
        hits: list[DiscoveryHit] = []
        if last is not None:
            hits = list(session.scalars(select(DiscoveryHit).where(
                DiscoveryHit.query_id == q.id, DiscoveryHit.observed_at == last
            ).order_by(DiscoveryHit.result_position)))
        code = key(q)
        results.append(MarketResult(query=q, market=code, observed_at=last, hits=hits))
        for h in hits:
            presence.setdefault(h.youtube_channel_id, {}).setdefault(code, h.result_position)
    channels = {c.youtube_channel_id: c for c in session.scalars(
        select(Channel).where(Channel.youtube_channel_id.in_(set(presence))))} if presence else {}
    return results, presence, channels


def parse_query_ids(value: str | list | tuple | None) -> list[int]:
    """'3, 7 9' or [3, 7, 9] -> [3, 7, 9]. Keeps order, drops repeats, needs 2 to 5 ids."""
    items = (value or "").replace(",", " ").split() if isinstance(value, str) or value is None else list(value)
    out: list[int] = []
    for raw in items:
        try:
            qid = int(str(raw).strip().lstrip("#"))
        except ValueError:
            raise InvalidQuery(f"'{raw}' is not a search number.") from None
        if qid not in out:
            out.append(qid)
    if not SIDE_BY_SIDE_MIN <= len(out) <= SIDE_BY_SIDE_MAX:
        raise InvalidQuery(f"Pick {SIDE_BY_SIDE_MIN} to {SIDE_BY_SIDE_MAX} saved searches to compare "
                           f"(got {len(out)}).")
    return out


@dataclass
class SideBySide:
    """2 to 5 saved searches (any wording, language or region), latest run of each.
    Columns are keyed by the search's number, e.g. '#12', in the order the owner picked them."""
    columns: list[MarketResult]
    presence: dict[str, dict[str, int]]
    channels: dict[str, Channel]
    missing: list[int] = field(default_factory=list)

    def presence_rows(self) -> list[tuple[str, Channel | None, dict[str, int]]]:
        return MarketComparison.presence_rows(self)  # same sort: by channel name, never by a number


def compare_queries(session: Session, query_ids) -> SideBySide:
    """Latest stored run of each picked search, side by side. Reads only stored data (no quota)."""
    ids = parse_query_ids(query_ids)
    found = {q.id: q for q in session.scalars(select(DiscoveryQuery).where(DiscoveryQuery.id.in_(ids)))}
    queries = [found[i] for i in ids if i in found]
    groups = {q.group_id for q in queries if q.group_id is not None}
    if len(groups) > 1:  # global searches (no group) may sit beside one group's searches, never two groups
        from . import groups as G
        names = {g.id: g.name for g in G.list_groups(session)}
        raise InvalidQuery("These searches belong to different research groups, so they aren't compared side "
                           "by side. Pick searches of one group (" + ", ".join(sorted(names.get(i, str(i)) for i in groups)) + ").")
    results, presence, channels = _latest_runs(session, queries, lambda q: f"#{q.id}")
    return SideBySide(columns=results, presence=presence, channels=channels,
                      missing=[i for i in ids if i not in found])


def describe_query(q: DiscoveryQuery) -> str:
    """'"bug out bag" · US · en · relevance' — what makes this search different from the others."""
    parts = [f'"{q.query_text}"', q.region_code or "any region", q.relevance_language or "any language", q.order]
    if q.video_duration:
        parts.append(f"{q.video_duration} videos")
    if q.published_within_days:
        parts.append(f"last {q.published_within_days} days")
    return " · ".join(parts)


def market_search_texts(session: Session) -> list[tuple[str, str | None, list[str]]]:
    """Stored search texts that exist in two or more regions: [(text, language, [regions])]."""
    groups: dict[tuple[str, str | None], list[str]] = {}
    for q in session.scalars(select(DiscoveryQuery).order_by(DiscoveryQuery.id)):
        groups.setdefault((q.query_text, q.relevance_language), []).append(q.region_code or "any")
    return [(t, lang, regions) for (t, lang), regions in groups.items() if len(regions) > 1]
