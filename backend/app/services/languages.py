"""Channel language filters (Stage 2 spec §7, Milestone D).

A channel's language here is only what YouTube itself returns for the channel (snippet.defaultLanguage),
stored as Channel.default_language. When YouTube returns none, the language is "unknown". Nothing guesses a
language from titles or text, and nothing is stored from a guess. Language is kept apart from country: a
Spanish-language channel can be in any country, and the country filter is a separate field.

Matching: a plain code ("es") matches that language and its regional forms ("es", "es-419", "es-MX");
a regional code ("es-mx") matches only that form. Case does not matter.
"""
from __future__ import annotations

import re

UNKNOWN = "unknown"
_CODE = re.compile(r"[a-z]{2,3}(-[a-z0-9]{2,8})*")
# Scripts written right to left, by primary language code, so pages can say so; text direction itself is
# left to the browser (dir="auto"), which reads the characters.
RTL_LANGUAGES = frozenset({"ar", "fa", "he", "iw", "ur", "ps", "sd", "ug", "yi", "dv", "ckb"})


def normalize(code: str | None) -> str:
    c = (code or "").strip().lower().replace("_", "-")
    return c or UNKNOWN


def channel_language(default_language: str | None) -> str:
    """The channel's language as YouTube reports it, or "unknown"."""
    return normalize(default_language)


def parse_list(raw: str | None, label: str) -> list[str]:
    """Comma- or space-separated language codes the owner typed; "unknown" is allowed.
    Raises ValueError naming the bad entry, so the page can explain it instead of guessing."""
    out: list[str] = []
    for part in re.split(r"[,\s]+", (raw or "").strip()):
        if not part:
            continue
        c = normalize(part)
        if c != UNKNOWN and not _CODE.fullmatch(c):
            raise ValueError(f"{label}: {part!r} is not a language code (for example en, es, de, ar or unknown)")
        if c not in out:
            out.append(c)
    return out


def matches(language: str, wanted: str) -> bool:
    lang, want = normalize(language), normalize(wanted)
    if want == UNKNOWN or lang == UNKNOWN:
        return lang == want
    return lang == want or ("-" not in want and lang.split("-")[0] == want)


def keep(language: str | None, include: list[str] | None, exclude: list[str] | None) -> bool:
    """True when a channel with this YouTube language passes the include and exclude lists."""
    lang = channel_language(language)
    if include and not any(matches(lang, w) for w in include):
        return False
    if exclude and any(matches(lang, w) for w in exclude):
        return False
    return True


def is_rtl(language: str | None) -> bool:
    return normalize(language).split("-")[0] in RTL_LANGUAGES
