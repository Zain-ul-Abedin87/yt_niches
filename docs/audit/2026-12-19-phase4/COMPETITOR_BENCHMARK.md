# Phase 4 competitor benchmark: creator research workflows

## 1. Date, method and sources

- **Date:** 2026-12-19
- **Method:** Public pages only, read with a plain web fetch (and web search to find official pages). No accounts, no sign-in, no browser, no paid or credit-based tools. Page text was treated as data. Paraphrases are short; where a page did not say something, this file says "not stated" or "externally unverified". Nothing was tested inside any product, so every row below describes what a vendor *says*, not what was observed working.
- **Caching note:** For several pages the fetch tool served a stored copy rather than a live load. The retrieval date of each stored copy is given in the table. Those copies are recent (2026-09-29 to 2026-12-19) but may lag the live page.

| # | URL | Status |
|---|-----|--------|
| 1 | https://utuberadar.com/ | read (live) |
| 2 | https://utuberadar.com/niches/ | read (live; search/filters need JavaScript, card list readable) |
| 3 | https://utuberadar.com/faq/ | read (live) |
| 4 | https://www.nexlev.io/ | read (live) |
| 5 | https://docs.nexlev.io/ | read (live) |
| 6 | https://docs.nexlev.io/docs/mcp/video-lab-idea-engine | read (live; found from docs index) |
| 7 | https://docs.nexlev.io/docs/mcp/swipefile | read (stored copy, 2026-09-29) |
| 8 | https://docs.nexlev.io/docs/mcp/channel-search | read (live) |
| 9 | NexLev Niche Finder docs page | failed: no docs page exists in the index; only a sign-in product link (dashboard.nexlev.io/niche-finder), not opened (would need an account) |
| 10 | https://vidiq.com/ | read (stored copy, 2026-12-18) |
| 11 | https://vidiq.com/features/keyword-tools/ | read (stored copy, 2026-12-12) |
| 12 | https://vidiq.com/features/daily-ideas/ | read (stored copy, 2026-12-07) |
| 13 | https://vidiq.com/features/ai-youtube-coach/ | read (stored copy, 2026-12-07; found from vidiq.com home) |
| 14 | https://vidiq.com/features/outliers/ | read (stored copy, 2026-12-15) |
| 15 | https://vidiq.com/features/trend-alerts/ | read (stored copy, 2026-11-27; found by search) |
| 16 | https://vidiq.com/agent-skills/vidiq-competitor-watchlist/ | read (stored copy, 2026-11-14; found by search) |
| 17 | https://www.tubebuddy.com/ | read (stored copy, 2026-12-18) |
| 18 | https://www.tubebuddy.com/tools/video-topic-planner | read (live, no redirect) |
| 19 | https://www.tubebuddy.com/tools/keyword-explorer/ | read (stored copy, 2026-12-18) |
| 20 | https://www.tubebuddy.com/tools/youtube-competitor-analysis-tool | read (live) |
| 21 | https://www.tubebuddy.com/next-video-ideas/ | read (live; page's canonical URL is /tools/next-video-ideas/) |
| 22 | https://www.viewstats.com/ | read (live) |
| 23 | https://www.viewstats.com/pro-upgrade | read (live; no standard price shown, only a promotion) |
| 24 | https://developers.google.com/youtube/data | read (stored copy, 2026-12-15) |
| 25 | https://developers.google.com/youtube/analytics | read (live) |
| 26 | https://support.google.com/youtube/answer/11962757?hl=en (Trends tab / "Explore trends") | read (stored copy, 2026-12-19) |
| 27 | https://support.google.com/youtube/answer/17232321 (Research tab, "Research content & find trends") | read (stored copy, 2026-12-12) |
| 28 | https://support.google.com/youtube/answer/15575509?hl=en (Inspiration tab) | read (stored copy, 2026-12-17) |

No page returned paywalled content; the paywall sits behind sign-in, which was not attempted.

---

## 2. Per tool

### UTubeRadar

| Capability | What the public page says (paraphrase) | Source URL | Verified from public page? |
|---|---|---|---|
| Niche library | Free, no-sign-up library of researched niches across 16 categories; each record has sources and a research date | https://utuberadar.com/ | yes |
| Niche card content | Category, research date (all shown as 2026-11-26), count of "breakout" channels, approximate monthly views, "updates weekly" note | https://utuberadar.com/niches/ | yes |
| Evidence labels | Each statement labelled verified / estimate / editorial assessment / pending; says statistics are not invented and gaps are stated | https://utuberadar.com/faq/ | yes |
| Niche record sections | Overview, audience, sub-niches, opportunities, format advice, competition and demand indicators, monetisation notes, examples | https://utuberadar.com/faq/ | yes (section list only; full records not read) |
| Search / filter / sort | Keyword search, 16 category filters, sort editor's order or A-Z / Z-A | https://utuberadar.com/niches/ | yes |
| Paid product | One-time Claude editing templates (PKR 1,500 each shown); Premium Membership PKR 6,500 per 4-month term, no auto-renew | https://utuberadar.com/ , /faq/ | yes |
| Daily ideas, competitor tracking, alerts, time windows, keyword tools, saved lists, outlier scores, AI coach | Not mentioned | all three pages | not offered per public pages |

### NexLev

| Capability | What the public page says (paraphrase) | Source URL | Verified from public page? |
|---|---|---|---|
| Niche Finder | Discovers/tracks channels and keywords with growth, strategy and revenue insights; Pro lists 21 filters and 20,000+ curated niches | https://www.nexlev.io/ | yes (claim only) |
| Channel search filters | Monetisation, faceless, kids, subscriber/avg-view ranges, RPM threshold, category, format, length, channel age, upload frequency, outlier score, revenue range, growth rate | https://docs.nexlev.io/docs/mcp/channel-search | yes |
| Video Lab idea engine | Searches a curated channel set for videos that beat their own channel's average; filters for category, language, country, tier, faceless, subscribers, views, length, excluded words | https://docs.nexlev.io/docs/mcp/video-lab-idea-engine | yes |
| Outlier score | Video views ÷ channel's average views per upload; 1 = average, 3+ recommended for idea research | same | yes |
| Recent-upload windows | "latest" source ≈ last three months of uploads; "popular" = all-time; explicit start/end date filters | same | yes |
| Data freshness | Long-form refresh every 8 hours, Shorts daily (per docs) | same | yes (claim only) |
| Saved lists / folders | "Swipefile": private or shared folders; save channels, videos, Shorts, thumbnails, clips; tags; folder insights | https://docs.nexlev.io/docs/mcp/swipefile | yes |
| Competitor tracking | Home page names a real-time channel tracker and similar channels; no tracking or alert workflow described | https://www.nexlev.io/ | partly; details externally unverified |
| Alerts | Not mentioned | https://www.nexlev.io/ | externally unverified |
| Daily ideas | Not stated; a "niche feed" (Pro) is the nearest item | https://www.nexlev.io/ | externally unverified |
| Revenue / RPM | Revenue estimates described; RPM used as a filter | home + channel-search docs | yes (estimates, by their own description) |
| AI | 70+ MCP tools for AI assistants, AI thumbnail generator | https://www.nexlev.io/ | yes (claim only) |

### vidIQ

| Capability | What the public page says (paraphrase) | Source URL | Verified from public page? |
|---|---|---|---|
| Daily Ideas | AI ideas from similar channels, your own video history and trends; features section says 50/day, FAQ says count depends on plan; each gets a View Prediction (Very High to Low); swipe to save or dismiss | https://vidiq.com/features/daily-ideas/ | yes |
| AI Coach | Connects to your channel analytics (views, watch metrics, subscriber change, likes), data up to 3 days old; audits, video diagnoses, ideas, content plans; works best with 2+ uploads in 60 days | https://vidiq.com/features/ai-youtube-coach/ | yes |
| Keyword research | Estimated monthly search volume, competition score and an overall score; page calls it directional | https://vidiq.com/features/keyword-tools/ | yes |
| Keyword trends | "Rising Keywords" for the past 7 days; trending-keywords page updated every 6 hours | same | yes |
| Keyword lists / grouping | Mentions keyword templates for series and a "ready-to-use keyword list"; no grouping feature described; rank tracking on Boost | same | partly; grouping externally unverified |
| Outliers | Score from views, velocity and channel baseline; filters for VPH, subscribers, publish date, length, video/Shorts; free plan shows 6 videos per search | https://vidiq.com/features/outliers/ | yes |
| Trend Alerts | Email alerts on chosen keywords, categories, competitor channels and a views-per-hour threshold; daily / 2-day / weekly / monthly | https://vidiq.com/features/trend-alerts/ | yes |
| Competitor tracking | Competitor outlier tracking on home page; agent "Competitor Watchlist" skill sorts tracked channels into direct competitors / format references / noise and proposes adds/removes with reasons, applying only after approval | https://vidiq.com/ , https://vidiq.com/agent-skills/vidiq-competitor-watchlist/ | yes |
| Content planning | Plan built in an AI chat via its MCP integration | https://vidiq.com/ | yes (claim only) |
| Saved lists | Only saved Daily Ideas described | daily-ideas page | otherwise externally unverified |

### TubeBuddy

| Capability | What the public page says (paraphrase) | Source URL | Verified from public page? |
|---|---|---|---|
| Keyword Explorer | Search-demand data with 30-day and 12-month trend, competition score, overall keyword score, related keywords | https://www.tubebuddy.com/tools/keyword-explorer/ | yes |
| Video Topic Planner | Keywords saved from Keyword Explorer ("Add to Topic Planner") collect in one list; notes per keyword; no boards, scores or calendar mentioned | https://www.tubebuddy.com/tools/video-topic-planner | yes |
| Competitor analysis | Compare with up to 10 competitors: lifetime views/subs, recent engagement, growth spikes | https://www.tubebuddy.com/tools/youtube-competitor-analysis-tool | yes |
| Competitor upload alerts | Email, in-app or text notification shortly after a tracked competitor publishes | same | yes |
| Next Video Ideas | Ideas from your videos, comments, niche and trend data; ranked by potential (method not explained); monthly count depends on tier | https://www.tubebuddy.com/next-video-ideas/ | yes |
| A/B testing | Rotates title/thumbnail variants, measures CTR, picks a winner | https://www.tubebuddy.com/ | yes (claim only) |
| Daily ideas, AI coach, saved folders | Not mentioned | home page | externally unverified |

### Viewstats

| Capability | What the public page says (paraphrase) | Source URL | Verified from public page? |
|---|---|---|---|
| Outliers | Videos performing well above expectations for size/niche; long and short form | https://www.viewstats.com/ , /pro-upgrade | yes |
| Competitor tracking | Follow rival channels to see what works | same | yes (claim only) |
| Alerts | Notifications on custom keywords and thresholds; also "when trends emerge in your niche" | same | yes (claim only) |
| Saved lists | Collections and Research Boards for videos and thumbnails | same | yes |
| Thumbnail search | By URL or image | /pro-upgrade | yes |
| Top lists | Rank channels by subscribers, views, or subscribers gained over a period such as yesterday | https://www.viewstats.com/ | yes |
| Daily ideas, idea generator, keyword volume, planner | Not mentioned | both pages | externally unverified |
| Price | No standard Pro price on the page; only a 50% promotion | /pro-upgrade | yes |

### YouTube (official: Studio and APIs)

| Capability | What the public page says (paraphrase) | Source URL | Verified from public page? |
|---|---|---|---|
| Data API scope | Videos, channels, playlists, comments, keyword search, view and similar counts, uploads, live; no search volume, keyword competition, CTR or impressions mentioned | https://developers.google.com/youtube/data | yes |
| Analytics / Reporting APIs | Channel owners get reports on their own channel (views, watch time, demographics, geography); content owners across linked channels | https://developers.google.com/youtube/analytics | yes (metric list on separate pages, not read) |
| Studio Trends tab | Top searches (last 28 days, from your audience and saved searches), breakout videos from similar creators, recent videos on topics your audience watched, content gaps (incl. Shorts); audience interest on a very-low to very-high scale, no raw search volume | https://support.google.com/youtube/answer/11962757?hl=en | yes |
| Studio Research tab | High-performing videos across YouTube and your niche; filters for videos/Shorts, external views, an official Outlier Score (views vs channel's past average), "watched by my viewers" (last month), subscribers, channel age, length, upload date; "More like this" saves a title as a search chip | https://support.google.com/youtube/answer/17232321 | yes |
| Inspiration tab | AI idea cards, hooks, outlines, titles, thumbnails from your channel data; bookmark ideas; desktop + English only; being phased out from August 2026 in favour of Ask Studio | https://support.google.com/youtube/answer/15575509?hl=en | yes |
| Alerts | None mentioned on any of the three Help pages | above | not offered per public pages |

---

## 3. Cross-tool table

Legend: **yes** = public page describes it; **no** = public pages read do not mention it; **unverified** = hinted but not described; *(our app must not)* = excluded by policy for the local app.

| Capability | UTubeRadar | NexLev | vidIQ | TubeBuddy | Viewstats | YouTube Studio (official) |
|---|---|---|---|---|---|---|
| Daily ideas | no | unverified (niche feed) | yes (Daily Ideas, plan-dependent count, view prediction) | yes-ish (Next Video Ideas, tier-limited, not daily) | no | yes-ish (Inspiration tab, being phased out; Ask Studio) |
| Competitor upload tracking | no | unverified ("real-time channel tracker") | yes (competitor channels in Trend Alerts; watchlist skill) | yes (up to 10 competitors) | yes (follow rivals) | no |
| Alerts / notifications | no | no | yes (email: keywords, categories, competitors, VPH threshold) | yes (email / in-app / text on competitor publish) | yes (keywords and thresholds) | no |
| Recent-upload time windows | no (weekly-updated niche cards) | yes (≈3-month "latest", date range) | yes (publish-date filter; 7-day rising keywords) | partial (30-day / 12-month keyword trends) | partial (top lists, e.g. yesterday) | yes (28-day Trends; last-month and upload-date filters) |
| Keyword research with search volume / competition scores *(our app must not: YouTube API does not provide these)* | no | yes ("tracks keyword rankings"; details unverified) | yes (volume, competition, overall score) | yes (volume, competition, overall score) | no | no raw volume; audience-interest scale only |
| Keyword grouping / families | no | no | unverified (keyword templates / list) | partial (Topic Planner keyword list with notes) | no | partial (saved searches, search chips) |
| Topic planner / calendar | no | no | unverified (plan via AI chat) | yes (Topic Planner list; no calendar mentioned) | no | no |
| Saved lists / folders | no | yes (Swipefile folders, shared) | partial (saved Daily Ideas) | partial (Topic Planner) | yes (Collections, Research Boards) | partial (bookmarked ideas, saved searches) |
| Niche finder | yes (curated niche library, 16 categories) | yes (filters incl. revenue/RPM) | no dedicated finder described | no | no | no |
| Outlier / viral scoring *(our app must not)* | no (counts "breakout" channels) | yes (views ÷ channel avg) | yes | no | yes | yes (official Research tab Outlier Score) |
| AI coach | no | unverified (MCP tools for AI assistants) | yes (AI Coach on connected channel) | no | no | yes-ish (Ask Studio, not read in full) |

---

## 4. What a policy-limited local app can honestly offer instead

All of these use only stored YouTube Data API public data (titles, publish dates, view counts at the time we collected them, channel IDs), the creator's own words, and fixed rules. No search volume, no CTR, no outlier scores, no revenue, no invented numbers.

1. **"New since your last look" digest** instead of daily AI ideas: list videos stored since the creator's last visit for each saved search or niche, with publish date, channel and the view count *as collected on* a stated date. Label it "uploads we stored", not "trending".
2. **Watched-channel upload log** instead of competitor alerts: the creator picks channels; each manual or scheduled refresh lists their new uploads by publish date. Notification stays inside the app (badge or list), no email/SMS unless separately approved.
3. **Fixed recent-upload windows** (last 24 h, 7 d, 30 d by publish date) over stored videos, always showing when the data was last collected so a "24 h" window is never presented as live.
4. **Creator-owned keyword families**: the creator types seed words and groups them; the app shows which stored titles contain each family (plain text / fuzzy match), counts of matching stored videos and channels, and nothing about search demand.
5. **Coverage gaps against own uploads**: for each keyword family, show "stored videos from other channels: N; your uploads matching: M", worded as a coverage comparison, not an opportunity score.
6. **Title pattern notes from stored titles**: common words, numbers, question titles, and length bands across stored titles in a niche, with every count traceable to the listed videos.
7. **Rules-based competition label** with visible thresholds (e.g. how many stored channels exceed a subscriber level), shown with the rule text, the sample size and a minimum-sample guard, never as a model score.
8. **Idea board / topic planner**: creator-written ideas with status (idea, researching, scripting, published), notes, and links to the stored reference videos that inspired them; optional target date column instead of a full calendar.
9. **Saved research folders**: save videos, channels and searches into named folders with the creator's own notes and tags; export to CSV.
10. **Evidence labels on every figure**: "stored from API on <date>", "creator input", "rule result", so nothing reads as a prediction.
11. **Quota-aware refresh plan**: show which saved searches are due and the estimated API units before the creator presses Run, instead of silent background monitoring.
12. **Pointers to official tools for what we can't do**: link the creator to YouTube Studio's Trends and Research tabs (search interest, content gaps, official Outlier Score) for their own signed-in view, rather than imitating those metrics.

---

## 5. Do not copy

- This benchmark records **public claims only**. It is a list of capabilities, used to decide what our own app should and should not do.
- **No proprietary interface, layout, wording, database, scoring formula or algorithm from UTubeRadar, NexLev, vidIQ, TubeBuddy, Viewstats or YouTube Studio is copied** into the app. In particular: vidIQ's view predictions and keyword scores, TubeBuddy's keyword scores, NexLev's and Viewstats' outlier and revenue figures, and YouTube's Outlier Score and audience-interest scale are not reproduced or approximated.
- NexLev's documented outlier formula (views ÷ channel average) is noted only to explain the market; the local app stays under the decision "no outlier scores until Google approval".
- Features in section 4 are built from our own stored YouTube Data API data and the creator's input, within the YouTube API Services Terms and Developer Policies.
