"""Query-time wording match between a search phrase and stored titles/descriptions.

Used so that coverage checks don't treat a topic as uncovered just because an upload words it
differently ("Glock 19 review" vs "Reviewing the Glock19"). It runs only at query time on the
stored text: nothing is saved, scored for display or ranked as a metric. Results are shown as two
plain bands ("close", "partial"), never as a number.

RapidFuzz (MIT) does the fuzzy part when it is installed; otherwise Python's difflib is used, so a
missing package never breaks a page.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

try:  # pragma: no cover - which branch runs depends on the environment
    from rapidfuzz import fuzz as _fuzz

    def _token_set(a: str, b: str) -> float:
        return float(_fuzz.token_set_ratio(a, b))

    def _partial(a: str, b: str) -> float:
        return float(_fuzz.partial_ratio(a, b))
    def _ratio(a: str, b: str) -> float:
        return float(_fuzz.ratio(a, b))
    ENGINE = "rapidfuzz"
except ImportError:  # pragma: no cover
    def _token_set(a: str, b: str) -> float:
        sa, sb = set(a.split()), set(b.split())
        common = " ".join(sorted(sa & sb))
        ra = " ".join(sorted(sa - sb))
        rb = " ".join(sorted(sb - sa))
        t1, t2 = (common + " " + ra).strip(), (common + " " + rb).strip()
        return 100.0 * max(SequenceMatcher(None, common, t1).ratio() if common else 0,
                           SequenceMatcher(None, common, t2).ratio() if common else 0,
                           SequenceMatcher(None, t1, t2).ratio())

    def _partial(a: str, b: str) -> float:
        short, long_ = (a, b) if len(a) <= len(b) else (b, a)
        if not short:
            return 0.0
        best = 0.0
        for i in range(max(1, len(long_) - len(short) + 1)):
            best = max(best, SequenceMatcher(None, short, long_[i:i + len(short)]).ratio())
        return 100.0 * best

    def _ratio(a: str, b: str) -> float:
        return 100.0 * SequenceMatcher(None, a, b).ratio()
    ENGINE = "difflib"

# Words that say nothing about a topic. Kept short and language-neutral where possible.
STOPWORDS = frozenset("""
a an and are as at be by for from how i in is it its my of on or so that the this to vs was what
when which who why will with you your best top new full guide review reviews video videos
""".split()) | frozenset(
    # Spanish function words (Phase 2: a Spanish search turned "de la" and "el" into phrases). Only words that
    # are not also English content words; "sin", "son", "con" and "más" stay out on purpose.
    "el la los las del de que en un una unos unas por para su sus es lo al y se qué cómo".split()) | frozenset(
    # Quality pass (19 Dec 2026): function words of Portuguese, French, Italian and German titles, and of
    # romanized Hindi/Urdu titles ("channel kaise banaye"). Words that are also English content words stay out
    # on purpose: German "die"/"den"/"man", Portuguese "pão"... none of those are listed.
    """os um uma dos das na nas nos em com pra pelo pela seu sua
    le les des du et pour dans sur au aux une ce ces qui est pas avec
    il di della delle dei gli nel nella che
    und das mit für fur von zu zum zur im ist ein eine einer auf oder
    kaise kya ke ki ka se mein hai hain aur ko""".split())

_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_SPLIT = re.compile(r"(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])")


def _stem(w: str) -> str:
    for suf in ("ing", "ers", "er", "ed", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def terms(text: str | None) -> list[str]:
    """Meaningful word stems of `text`: lower-cased, letters split from digits, stopwords dropped."""
    out = []
    for raw in _WORD.findall(_SPLIT.sub(" ", (text or "").lower())):
        for w in raw.split():
            if w in STOPWORDS or (len(w) < 2 and not w.isdigit()):
                continue
            out.append(_stem(w))
    return list(dict.fromkeys(out))


def near_word(a: str, b: str) -> bool:
    """True when two word stems are the same word: equal, one a prefix of the other (both 4+ letters, so
    'scop'/'scope'), or a one-letter typo of a 5+ letter word ('glok'/'glock', 'amzaon'/'amazon').
    Digits must match exactly ('19' is never near '17')."""
    if a == b:
        return True
    if a.isdigit() or b.isdigit():
        return False
    if len(a) >= 4 and len(b) >= 4 and (a.startswith(b) or b.startswith(a)):
        return True
    if min(len(a), len(b)) >= 4 and max(len(a), len(b)) >= 5 and abs(len(a) - len(b)) <= 1 and a[0] == b[0]:
        return _ratio(a, b) >= 80
    return False


def match_band(query: str, text: str | None) -> str | None:
    """'close', 'partial' or None for how well `text` covers the wording of `query`.

    close:   every meaningful query term appears in the text (after stemming), or a near-identical
             wording (token-set similarity >= 90).
    partial: most query terms appear (at least half, and at least one non-number term), or a strong
             fuzzy similarity (>= 75).
    """
    q = terms(query)
    if not q:
        return None
    t = terms(text)
    if not t:
        return None
    tset = set(t)
    hits = [w for w in q if w in tset or any(len(w) >= 4 and (x.startswith(w) or w.startswith(x)) and len(x) >= 4
                                              for x in tset)]
    qs, ts = " ".join(q), " ".join(t)
    sim = _token_set(qs, ts)
    if len(hits) == len(q) or sim >= 90:
        return "close"
    word_hits = [w for w in hits if not w.isdigit()]
    if (word_hits and len(hits) * 2 >= len(q)) or sim >= 75:
        return "partial"
    return None
