# Phase 0 audit: constraints that change the blueprint

Date: 2026-12-14.

**How these facts were checked.** This environment couldn't load `developers.google.com`, `youtube.com` or the GitHub API directly. Everything marked **search-verified** came from web searches restricted to official Google and GitHub domains. Those searches return excerpts, not the full page. Confirm each item yourself before you rely on it. Links are given for that.

| # | Claim | Status | Source |
|---|---|---|---|
| 1 | Default project quota is 10,000 units/day. `channels.list`, `videos.list` and `playlistItems.list` cost 1 unit. | search-verified (`channels.list` cost confirmed; the others are consistent but weren't individually confirmed) | developers.google.com/youtube/v3/determine_quota_cost |
| 2 | Since ~June 2026, `search.list` sits in its **own quota bucket**, reportedly around 100 calls/day. | search-verified, **conflicting sources** | developers.google.com/youtube/v3/revision_history |
| 3 | `channels.list?forHandle=` resolves @handles (added 2024-01-31). | search-verified | developers.google.com/youtube/v3/docs/channels/list |
| 4 | Public subscriber counts are **rounded down to 3 significant figures** above 1,000 subscribers. | search-verified | revision history, 2019-09-10 |
| 5 | Developer Policies: **non-authorized statistics may not be stored for more than 30 days**. Longer storage needs Google's approval under the derived-metrics policy. | search-verified | developers.google.com/youtube/terms/developer-policies, …/derived-metrics-policy |
| 6 | YouTube ToS bans automated access (scrapers) except public search engines following robots.txt, or with prior written permission. | search-verified | youtube.com/static?template=terms |
| 7 | `videos.list?chart=mostPopular` changed on 2025-07-21, when the Trending page was retired. It now draws from Music, Movies and Gaming charts. | search-verified | revision history |
| 8 | There's an official Google Trends API, but it's an alpha open to a limited number of developers. `pytrends` was archived on 2025-04-17. | search-verified | developers.google.com/search/apis/trends, github.com/GeneralMills/pytrends |

## What this breaks in the blueprint

**1. Discovery runs on searches, and searches are the scarcest resource.**
Modules 02, 03, 04, 05 and 08 all start with "search YouTube for X". At about 100 searches a day, you can't run all five daily across many categories and countries.

Rough budget: one niche explored in five countries with three query variants is 15 searches. That's about six niche checks a day, total. The engine has to queue searches and rotate them across days. A daily pass over everything isn't possible.

Plan this way:
- Phase 2+ must build a search scheduler with priorities.
- Use 1-unit calls (`channels.list`, `playlistItems.list`, `videos.list`) for everything after the first discovery.

**2. "Historical snapshots forever" conflicts with the Developer Policies.**
The spec's core analytics (view velocity, growth curves, breakout detection) depend on keeping public view and subscriber counts over time. By default, policy caps that at 30 days.

What the code does now:
- It purges snapshots older than `YTI_SNAPSHOT_RETENTION_DAYS` (default 30) on every run.
- 30 days is enough for velocity and breakout detection.
- It isn't enough for long-horizon niche-growth analysis.

If you want longer history, apply for the derived-metrics programme. Don't just raise the setting.

**3. yt-dlp and autocomplete scraping are ToS violations, not grey areas.**
The spec says "respect YouTube terms" and also lists yt-dlp and autocomplete scraping. Both can't be true. As written, the ToS clause forbids automated access to the service without permission.

The codebase uses the official API only. Adding yt-dlp is your call to make knowingly. It's a risk to your Google account and API key, not just a theoretical one.

**4. Google Trends isn't available for free and on demand.**
`pytrends` is archived and unmaintained. The official API is a limited alpha that needs an application.

Treat Trends as "apply now, maybe later". Don't make it a Phase 3 dependency.

**5. "Trending" from the API no longer means general trending.**
`chart=mostPopular` now reflects music, movies and gaming charts. Don't build niche discovery on it.

**6. Subscriber counts are coarse.**
A channel showing 1.23M can't gain fewer than 10,000 subscribers between snapshots and still show it. Subscriber "growth" for mid-size channels will look like a staircase. Score growth on **views**, which are exact.

**7. RPM.**
No public source gives RPM by niche or country. The blueprint already forbids fabricating it. Even "monetization potential categories" need a cited, dated public source per category, or they're opinion. Module 09 should launch only with a documented source table.

**8. Language ≠ country, and the API gives you almost nothing on audience geography.**
`snippet.country` is self-declared and often blank. Viewer geography is private analytics. Module 08 can infer market signals (regionCode-filtered search results, local-language competitors). It can't measure where any channel's audience actually is. The UI has to say that.

## Repository reuse

The blueprint asks for an audit of existing GitHub projects before building. I didn't do that survey: GitHub search here only reaches this repo, and the 2026 landscape can't be verified from this environment.

Phase 1 uses only established PyPI packages pinned in `requirements.txt`:
- MIT: FastAPI, SQLAlchemy, Alembic, Pydantic, pydantic-settings, pytest
- BSD-3-Clause: uvicorn, httpx, Jinja2
- Apache-2.0: tzdata, python-multipart

Licenses were read from each installed package's metadata.

I wrote no code from third-party YouTube tools, so there's nothing unvetted to trust.
