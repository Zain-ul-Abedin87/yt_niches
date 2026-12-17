"""One place that decides how two pieces of text are compared.

Today only the lexical backend runs: it compares wording at query time (text_match: word stems plus
RapidFuzz) and stores nothing. The interface is here so an approved embedding model can be added
later without rebuilding the research engine: write a class with the same methods and register it
in `_BACKENDS`. `get_backend()` returns it only when YTI_DERIVED_METRICS_APPROVED is true AND the
owner has chosen it, because stored embeddings count as derived data under YouTube's Developer
Policies (III.E.4.h) on the cautious reading. Temporary embeddings are not assumed to be allowed
either, so no embedding backend ships until the policy question is settled.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

from . import text_match


@dataclass(frozen=True)
class Match:
    key: object          # whatever the caller passed in (an id, a row)
    band: str            # "close" or "partial"; never shown as a number
    hits: tuple[str, ...]  # the query words found, so the page can say why it matched


class SemanticBackend(Protocol):
    name: str
    stores_derived_data: bool

    def terms(self, text: str | None) -> list[str]: ...

    def match(self, query: str, text: str | None) -> Match | None: ...

    def rank(self, query: str, docs: Iterable[tuple[object, str]], limit: int = 20) -> list[Match]: ...

    def rank_any(self, queries: Sequence[str], docs: Iterable[tuple[object, str]], limit: int = 20) -> list[Match]: ...


class LexicalBackend:
    """Word-stem and fuzzy wording match. Computes at query time only; nothing is stored."""

    name = "lexical"
    stores_derived_data = False

    def terms(self, text: str | None) -> list[str]:
        return text_match.terms(text)

    def _hits(self, q: Sequence[str], tset: set[str]) -> tuple[str, ...]:
        return tuple(w for w in q if w in tset or any(
            len(w) >= 4 and len(x) >= 4 and (x.startswith(w) or w.startswith(x)) for x in tset))

    def match(self, query: str, text: str | None) -> Match | None:
        band = text_match.match_band(query, text)
        if band is None:
            return None
        return Match(None, band, self._hits(self.terms(query), set(self.terms(text))))

    def rank(self, query: str, docs: Iterable[tuple[object, str]], limit: int = 20) -> list[Match]:
        """Docs whose wording matches `query`, close matches first, then by how many query words hit.
        The order is a sort for display, not a score."""
        q = self.terms(query)
        if not q:
            return []
        out: list[Match] = []
        for key, text in docs:
            band = text_match.match_band(query, text)
            if band is None:
                continue
            out.append(Match(key, band, self._hits(q, set(self.terms(text)))))
        out.sort(key=lambda m: (m.band != "close", -len(m.hits)))
        return out[:limit]

    def rank_any(self, queries: Sequence[str], docs: Iterable[tuple[object, str]], limit: int = 20) -> list[Match]:
        """Docs that match ANY of several short queries (e.g. the recurring phrases of a channel).
        A doc is close when one query's words all appear, partial when at least half of a query's
        words (one of them not a number) appear. Word stems only; fast enough for thousands of rows."""
        qs = [q for q in (self.terms(x) for x in queries) if q]
        if not qs:
            return []
        out: list[Match] = []
        for key, text in docs:
            tset = set(self.terms(text))
            if not tset:
                continue
            best, hits = None, ()
            seen: set[str] = set()
            for q in qs:
                seen.update(self._hits(q, tset))
            for q in qs:
                h = self._hits(q, tset)
                if h and len(h) == len(q) and (len(q) > 1 or len(seen) > 1):
                    band = "close"   # one shared word alone is never "close" (a brand or filler word)
                elif any(not w.isdigit() for w in h) and len(h) * 2 >= len(q):
                    band = "partial"
                else:
                    continue
                if best is None or (band == "close" and best != "close") or (band == best and len(h) > len(hits)):
                    best, hits = band, h
            if best:
                # Show every shared word the band rests on, not only the best phrase's words.
                words = tuple(dict.fromkeys(w for q in qs for w in q if w in seen))
                out.append(Match(key, best, words if best == "close" else hits))
        out.sort(key=lambda m: (m.band != "close", -len(m.hits)))
        return out[:limit]


_BACKENDS: dict[str, type] = {"lexical": LexicalBackend}


def available_backends() -> list[str]:
    return list(_BACKENDS)


def get_backend(name: str | None = None) -> SemanticBackend:
    """The lexical backend unless an approved, registered backend is asked for by name."""
    from ..config import get_settings
    if name and name != "lexical" and name in _BACKENDS and get_settings().derived_metrics_approved:
        return _BACKENDS[name]()
    return LexicalBackend()
