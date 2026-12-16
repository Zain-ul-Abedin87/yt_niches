"""Provider-independent boundary for external keyword and market data (master prompt, "External connectors").

What this module is: the interface every future keyword/market connector must implement, the validation and
source labelling applied to anything such a connector returns, and the registry of connectors. What it is not:
a connector. No provider-specific code that calls a network endpoint exists here, because none of the providers
below has granted the owner access yet (Google Trends API is an alpha behind an application; Google Ads
Keyword Planner needs a developer token with Basic access). Writing calls against an interface the owner can't
use would mean guessing endpoints, which the owner's rules forbid.

When access is granted, a connector is written against the provider's documented interface, implements
`KeywordConnector`, is registered in CONNECTORS in place of its DisabledConnector, and every reading it
returns goes through `validate_reading` before anything is stored or shown.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Protocol, runtime_checkable
from urllib.parse import urlparse

from ..models import KEYWORD_SOURCE_TYPES
from .providers import DATA_KINDS


class ConnectorUnavailable(RuntimeError):
    """The connector can't run: no access, no code, or switched off. The message says which."""


class ReadingInvalid(ValueError):
    """A reading breaks a labelling rule (wrong kind for its provider, no source link, a volume claim...)."""


# Each provider: the keyword-evidence source type its readings are stored as, and the only data kind it may
# report (P4: observed / estimated / relative / unavailable, never mixed).
PROVIDER_RULES: dict[str, dict] = {
    "google_trends_api": {"source_type": "google_trends_relative", "data_kind": "relative",
                          "label": "Google Trends relative interest (0-100 scale, not search counts)"},
    "google_ads_keyword_planner": {"source_type": "google_search_demand", "data_kind": "estimated",
                                   "label": "Google Search demand ranges (Google web search, not YouTube)"},
}

# Words a relative or Google-web reading must never be labelled with.
_VOLUME_WORDS = ("youtube search volume", "youtube volume", "searches per month on youtube")


@dataclass(frozen=True)
class ProviderReading:
    """One value a provider returned for one phrase, market and date, with where it came from."""
    provider_key: str
    phrase: str
    data_kind: str                 # one of DATA_KINDS
    value_text: str                # as the provider showed it ("72", "1K-10K"); never converted to a count
    source_url: str
    observed_on: date
    market: str | None = None      # ISO country code, e.g. US
    language: str | None = None
    label: str = ""
    notes: list[str] = field(default_factory=list)


def validate_reading(r: ProviderReading) -> ProviderReading:
    """Refuse a reading that would mislabel what it is. Returns it unchanged when it is fine."""
    rules = PROVIDER_RULES.get(r.provider_key)
    if rules is None:
        raise ReadingInvalid(f"unknown provider {r.provider_key!r}; register it in PROVIDER_RULES first")
    if r.data_kind not in DATA_KINDS:
        raise ReadingInvalid(f"data_kind must be one of {DATA_KINDS}")
    if r.data_kind != rules["data_kind"]:
        raise ReadingInvalid(f"{r.provider_key} readings are {rules['data_kind']}, not {r.data_kind}")
    if not " ".join((r.phrase or "").split()):
        raise ReadingInvalid("phrase is empty")
    if not (r.value_text or "").strip():
        raise ReadingInvalid("value_text is empty; an unavailable value is not a reading")
    u = urlparse(r.source_url or "")
    if u.scheme != "https" or not u.netloc:
        raise ReadingInvalid("source_url must be an https link the owner can open to check the value")
    if r.observed_on > date.today():
        raise ReadingInvalid("observed_on is in the future")
    text = f"{r.label} {' '.join(r.notes)}".lower()
    if any(w in text for w in _VOLUME_WORDS):
        raise ReadingInvalid("a Trends or Keyword Planner reading is never YouTube search volume")
    if r.market is not None and not (len(r.market) == 2 and r.market.isalpha()):
        raise ReadingInvalid("market must be a two-letter country code")
    return r


def evidence_fields(r: ProviderReading) -> dict:
    """The keyword-evidence fields a validated reading maps to (stored apart by source type, never mixed)."""
    validate_reading(r)
    rules = PROVIDER_RULES[r.provider_key]
    assert rules["source_type"] in KEYWORD_SOURCE_TYPES
    return {"phrase": " ".join(r.phrase.split()), "source_type": rules["source_type"],
            "source_name": rules["label"], "value_text": r.value_text.strip(), "source_url": r.source_url,
            "observed_on": r.observed_on, "region_code": r.market, "language": r.language,
            "observation": f"{rules['label']}: {r.value_text.strip()}"}


@runtime_checkable
class KeywordConnector(Protocol):
    key: str

    def status(self) -> tuple[bool, str]:
        """(can run, reason in plain words)."""

    def fetch(self, phrase: str, *, market: str | None = None, language: str | None = None) -> list[ProviderReading]:
        """Readings for one phrase. Raises ConnectorUnavailable when it can't run."""


@dataclass(frozen=True)
class DisabledConnector:
    """Stands in for a provider whose access the owner doesn't have. It never touches the network."""
    key: str
    reason: str

    def status(self) -> tuple[bool, str]:
        return False, self.reason

    def fetch(self, phrase: str, *, market: str | None = None, language: str | None = None) -> list[ProviderReading]:
        raise ConnectorUnavailable(f"{self.key}: {self.reason}")


CONNECTORS: dict[str, KeywordConnector] = {
    "google_trends_api": DisabledConnector(
        "google_trends_api", "no access: the Google Trends API is an alpha behind an application form, and no "
        "connector is written until access is granted. Record readings from trends.google.com yourself."),
    "google_ads_keyword_planner": DisabledConnector(
        "google_ads_keyword_planner", "no access: Keyword Planner needs a Google Ads developer token with Basic "
        "access (Explorer access refuses keyword planning). Record what the Keyword Planner screen showed yourself."),
}


def connector_status() -> list[dict]:
    """One row per registered connector: whether it can run and why not."""
    out = []
    for key, c in CONNECTORS.items():
        ok, reason = c.status()
        out.append({"key": key, "can_run": ok, "reason": reason,
                    "data_kind": PROVIDER_RULES[key]["data_kind"], "stored_as": PROVIDER_RULES[key]["source_type"]})
    return out
