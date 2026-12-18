"""A live-shaped demo database for browser audits: the normal demo data plus the owner's six Milestone I
searches (#4-#9 on his PC), pushed through the real run_discovery code with a mocked YouTube transport.

    python -m backend.tests.live_shaped_data <new-file.db>

Why: the plain demo data has about 15 channels, all in the US, so it cannot reproduce the defects seen on the
owner's own data (a US filter returning other countries, a 25-result "ai gadgets 2026" search, a niche with
dozens of channels found by search, titles stored with "&amp;" before the decoding fix). Every channel and
video here is invented (UClive... IDs); nothing is fetched from YouTube and no real database is opened.
"""
from __future__ import annotations

import html
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

COUNTRIES = ["US", "US", "US", "CA", "DE", "IN", "GB", None, "US", "AU"]
LANGS = ["en", "en", None, "en", "de", "hi", "en-GB", None, "en", "en"]

# (query text, region, language, niche name, group slug, number of results)
SEARCHES = [
    ("ai gadgets 2026", "US", "en", "Technology", "technology", 25),
    ("future technology", "US", "en", "Technology", "technology", 20),
    ("beste smartwatch 2026", "DE", "de", "Technology", "technology", 15),
    ("lever action rifle review", "US", "en", "Firearms and survival", "firearms-survival", 25),
    ("bug out bag essentials", "US", "en", "Firearms and survival", "firearms-survival", 20),
    ("survival knife test", "US", "en", "Firearms and survival", "firearms-survival", 15),
]
TITLE_WORDS = {
    "ai gadgets 2026": ["AI gadgets 2026 you can buy", "Top AI gadgets 2026 & accessories", "AI pin vs phone: worth it in 2026?",
                        "I tried 10 AI gadgets 2026 edition", "Don't buy these AI gadgets"],
    "future technology": ["Future technology that's already here", "10 future technology ideas", "Future tech: robots at home"],
    "beste smartwatch 2026": ["Beste Smartwatch 2026 im Test", "Smartwatch Vergleich 2026", "Die beste Smartwatch unter 200 Euro"],
    "lever action rifle review": ["Henry lever action rifle review", "Marlin 336 lever action review", "Lever action vs AR: range test",
                                  "Unboxing & Test: new lever gun"],
    "bug out bag essentials": ["Bug out bag essentials for beginners", "My 72-hour bug out bag", "Bug out bag mistakes I made"],
    "survival knife test": ["Survival knife test: 5 knives", "Budget survival knife torture test", "Mora vs Ka-Bar survival knife"],
}


class LiveShapedYouTube:
    """Answers the four endpoints discovery uses with invented, varied channels and videos."""

    def __init__(self, now: datetime):
        self.now = now
        self.channels: dict[str, dict] = {}
        self.videos: dict[str, dict] = {}
        self.search: dict[str, list[str]] = {}
        n = 0
        for qi, (text, *_rest, count) in enumerate(SEARCHES):
            ids = []
            for i in range(count):
                n += 1
                # Some channels appear in two searches of the same group (realistic overlap).
                cnum = n if i % 6 else max(1, n - 3)
                cid = "UClive" + str(cnum).rjust(16, "0")
                if cid not in self.channels:
                    k = cnum % 10
                    subs = [450, 2_100, 9_800, 48_000, 120_000, 750_000, 1_400_000, 3_300, 26_000, 210][k]
                    created = now - timedelta(days=[40, 95, 200, 400, 900, 1800, 3000, 150, 700, 25][k])
                    sn = {"title": f"Live-shaped {text.split()[0].title()} Channel {cnum}" + (" & Co" if cnum % 13 == 0 else ""),
                          "customUrl": f"@liveshaped{cnum}", "publishedAt": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
                          "thumbnails": {}}
                    if COUNTRIES[k]:
                        sn["country"] = COUNTRIES[k]
                    if LANGS[k]:
                        sn["defaultLanguage"] = LANGS[k]
                    self.channels[cid] = {"id": cid, "snippet": sn,
                                          "statistics": {"subscriberCount": str(subs), "viewCount": str(subs * 37),
                                                         "videoCount": str(20 + k * 15), "hiddenSubscriberCount": False},
                                          "contentDetails": {"relatedPlaylists": {"uploads": "UU" + cid[2:]}}}
                vid = f"lv{qi}x{i:03d}".ljust(11, "0")
                words = TITLE_WORDS[text]
                title = words[i % len(words)] + ("" if i < len(words) else f" (part {i})")
                pub = now - timedelta(days=[1, 4, 10, 25, 45, 75, 120, 200, 300, 29][i % 10], hours=3)
                dur = ["PT45S", "PT3M10S", "PT8M30S", "PT14M2S", "PT22M", "PT1H5M"][i % 6]
                self.videos[vid] = {"id": vid, "snippet": {"channelId": cid, "title": title,
                                                           "publishedAt": pub.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                           "tags": text.split(), "categoryId": "28",
                                                           "defaultAudioLanguage": LANGS[cnum % 10] or "en"},
                                    "statistics": {"viewCount": str(1_000 * (i + 1) ** 2), "likeCount": "40",
                                                   "commentCount": "6"},
                                    "contentDetails": {"duration": dur}}
                ids.append(vid)
            self.search[text] = ids

    def handler(self, request: httpx.Request) -> httpx.Response:
        resource = request.url.path.rsplit("/", 1)[-1]
        p = dict(request.url.params)
        if resource == "search":
            ids = self.search.get(p["q"], [])[: int(p.get("maxResults", 25))]
            items = [{"id": {"kind": "youtube#video", "videoId": v},
                      "snippet": {"channelId": self.videos[v]["snippet"]["channelId"],
                                  "title": html.escape(self.videos[v]["snippet"]["title"]),
                                  "publishedAt": self.videos[v]["snippet"]["publishedAt"]}} for v in ids]
            return httpx.Response(200, json={"items": items})
        if resource == "videos":
            return httpx.Response(200, json={"items": [self.videos[i] for i in p["id"].split(",") if i in self.videos]})
        if resource == "channels":
            return httpx.Response(200, json={"items": [self.channels[i] for i in p.get("id", "").split(",")
                                                       if i in self.channels]})
        return httpx.Response(200, json={"items": []})


def make_live_shaped_db(path: str | Path) -> Path:
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker

    from ..app.collectors.quota import QuotaTracker
    from ..app.collectors.youtube_client import YouTubeClient
    from ..app.migrate import upgrade_to_head
    from ..app.services.discovery import add_query, run_discovery
    from .demo_data import seed

    p = Path(path).resolve()
    if p.exists():
        raise SystemExit(f"{p} already exists. This database is only ever written to a new file.")
    url = f"sqlite:///{p.as_posix()}"
    upgrade_to_head(url)
    eng = create_engine(url)
    now = datetime.now(timezone.utc)
    fake = LiveShapedYouTube(now)
    client = YouTubeClient("audit-fake-key", QuotaTracker(daily_budget=10_000),
                           http=httpx.Client(transport=httpx.MockTransport(fake.handler)), backoff_seconds=0)
    with sessionmaker(bind=eng, expire_on_commit=False)() as s:
        seed(s, now=now)
        ids = []
        for text_, region, lang, niche, group, count in SEARCHES:
            q, _ = add_query(s, text_, niche=niche, region_code=region, relevance_language=lang, group=group,
                             max_results=count, published_within_days=None)
            ids.append(q.id)
        s.commit()
        run_discovery(s, client, query_ids=ids, force=True, now=now)
        s.commit()
        # Search-result rows stored before the 17f1163 decoding fix kept YouTube's escaped text (videos.list and
        # channels.list return plain text, so only discovery_hits can hold it). Write two that way, bypassing the
        # decoding column, so the pages can be checked for literal "&amp;" and "&#39;".
        s.execute(text("UPDATE discovery_hits SET video_title = 'Legacy row: Unboxing &amp; Test' "
                       "WHERE id = (SELECT MIN(id) FROM discovery_hits WHERE youtube_video_id LIKE 'lv3%')"))
        s.execute(text("UPDATE discovery_hits SET video_title = 'Legacy row: Tom&#39;s AI gadgets &amp; more' "
                       "WHERE id = (SELECT MIN(id) FROM discovery_hits WHERE youtube_video_id LIKE 'lv0%')"))
        s.commit()
    eng.dispose()
    return p


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m backend.tests.live_shaped_data <new-file.db>")
    print(f"Live-shaped database written: {make_live_shaped_db(sys.argv[1])}")
