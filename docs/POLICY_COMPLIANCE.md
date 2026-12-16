# YouTube API policy compliance review

**Prepared:** 2026-12-14. **Status:** review document. It isn't legal advice, and no application has been submitted to Google. **Revised 2026-12-14:** all derived calculations off until approval (see "Raw figures vs derived calculations"); topic-card rows 34–40 added; LLM row 30 closed.

## Sources

All fetched directly on 2026-12-14. Quotes are verbatim.

| Short name | Document | URL | Page "last updated" |
|---|---|---|---|
| **Policies** | YouTube API Services: Developer Policies | developers.google.com/youtube/terms/developer-policies | 2026-11-06 |
| **Guide** | Developer Policies Guide | developers.google.com/youtube/terms/developer-policies-guide | 2026-09-14 |
| **Amendment** | Additional policies for derived metrics and data storage | developers.google.com/youtube/terms/derived-metrics-policy | 2026-09-14 |
| **Audit page** | Quota and Compliance Audits | developers.google.com/youtube/v3/guides/quota_and_compliance_audits | 2026-11-23 |
| **API ToS** | YouTube API Services Terms of Service | developers.google.com/youtube/terms/api-services-terms-of-service | 2026-11-06 |
| **YT ToS** | YouTube Terms of Service | youtube.com/static?template=terms | (no date shown) |
| **captions.download** | API reference | developers.google.com/youtube/v3/docs/captions/download | — |

**Clause numbering.** The Policies page renders its sub-clauses as lists. Its own cross-references ("section (III.E.4.b)", "(III.E.4.c)") show the scheme is section → number → letter. This review uses that scheme, for example III.E.4.h.

**Where documents differ.** The Guide is an explanatory companion to the Policies. Where the two read differently, this review treats the Policies as binding and flags the difference. That's my reading, not a statement from Google.

**Data type.** Everything this project collects uses an API key with no user login. That makes it **Non-Authorized Data**: "API Data accessible by an API Client without User Credentials" (Policies IV, Definitions). This includes the data about **your own** channels. **No personal-use exemption** appears in the Policies or the API ToS. "API Client" means "a website or software application … developed by you that accesses or uses the YouTube API Services" (Policies IV).

## The rules that decide most features

**R-METRICS: Policies III.E.4.h**
> "Your API Clients must not (i) replace API Data with similar, independently calculated data, or (ii) access or use API Data to create new or derived data or metrics. To the extent your API Clients display any information, data or metrics not based on API Data alongside API Data, your API Clients must include a clear and prominent disclosure there that such information, data and metrics are not from YouTube and are part of your own product."

**R-AMEND-ACCEPTABLE: Amendment, "Acceptable metrics"** (re-fetched 2026-12-14; page last updated 2026-09-14)
> "As a developer, you are generally prohibited from creating metrics that replace or modify the data returned by the YouTube API Services. However, subject to your acceptance of the amendment to the Developer Policies, to support advanced analytics and creator tools, YouTube permits the calculation of specific additional metrics …"
>
> "Acceptable metrics are those that use YouTube API Data for analytics purposes and created in compliance with the amendment to the Developer Policies."

**R-ACCEPTABLE: Guide, "Acceptable metrics"** (re-fetched 2026-12-14; page last updated 2026-09-14). **Not relied on; see the decision below.**
> "Acceptable metrics are those that use only YouTube API data and combine them via simple mathematical calculations (combine them via addition, subtraction, averages, multiplication, division). These metrics must not incorporate any other external data sources."

Examples given: "Average daily views in a month", "Average video duration", "Number of subscribers gained or lost", "Average number of new subscribers in a month", "Total views in a group of videos/channels", "Top viewed videos/channels sorted by views, likes/dislikes, subscribers", "Graphs visualizing raw metrics, e.g: increase in views, subscribers, likes/dislikes".

**R-PROHIBITED: Guide, "Don't use YouTube's API to:"** (selected bullets, verbatim)
- "Infer or estimate the content category/type of a video or channel; you may only use the content type returned by the YouTube API."
- "Gamify channel performance by ranking or tracking views between different channels, or generally stoking creator rivalries."
- "Calculate and assign custom "scores" to channels based on independently calculated averages or ratios -- for example, average view count, comment count, or overall brand suitability."
- "Infer or project financial performance of a YouTube channel."
- "Estimate the number of paid views, sponsored views, or average advertising CPM of a video."
- "Estimate the monetization status of a video or channel, or make claims on whether a video or channel should be monetized."
- "Estimate audience affinities, demographics, or audience composition of a channel or video."
- "Estimate viewer satisfaction or dissatisfaction with a particular YouTube channel."
- "Gain insights into the number of users, number of videos uploaded, watch time, financial performance, or any other aspect of YouTube's business."
- "Merge or combine YouTube API data with any other data."

**Raw figures vs derived calculations (decision 2026-12-14).** The documents disagree:
- The binding Policies text (III.E.4.h) forbids using API Data "to create new or derived data or metrics", and makes no exception for simple maths.
- The Amendment calls metrics acceptable only when "created in compliance with the amendment", which you accept through the Analytics & Reporting use case.
- Only the Guide, an explanatory companion, still lists addition, subtraction, averages, multiplication and division as acceptable. It also forbids scores "based on independently calculated averages".

An earlier version of this review relied on the Guide and classified averages and views per day as allowed. **That was the weaker reading, and it is withdrawn.** The project now follows this rule:

| Kind | Examples | Status until Google's approval is confirmed |
|---|---|---|
| **Raw API figures** | a video's `viewCount`, `likeCount`, `commentCount`, `publishedAt`; a channel's `subscriberCount` (or hidden), `videoCount`; comment text and `likeCount` | **Shown**, subject to the 30-day storage and refresh rules (R-STORE), with the fetch time |
| **Derived calculations** | averages, sums and totals, counts of results, differences between snapshots, views per day, ratios, medians, scores, ranks, tiers, any cross-channel figure | **Off.** Not computed for display. Gated by `YTI_DERIVED_METRICS_APPROVED=false`. |

**Display order:** a list in the order the API returned it is raw. Re-sorting by a field is not a calculation, but the Guide lists sorting under "metrics". Until Google confirms, new features use the API's own order.

**Internal filters:** a filter or threshold on a raw value that decides what to show (for example, "comment text contains '?'") is my reading of not creating a metric, because nothing new is displayed. It is unconfirmed, so ask Google.

**R-AGGREGATE: Policies III.E.2**
> a. "Do not aggregate API Data except that you may only aggregate API Data relating to YouTube channels that are under the same content owner as recognized by YouTube pursuant to content licensing agreement(s) between YouTube and such content owner. Such aggregated API Data must only be viewable by that content owner."
>
> b. "Do not aggregate API Data or otherwise use API Data or YouTube API Services to gain insights into YouTube's usage, revenue, or any other aspects of YouTube's business."

The Guide words aggregation more narrowly ("Compile or aggregate **authorized** API data …"), and lists "Total views in a group of videos/channels" as acceptable. The Policies text says "API Data" with no qualifier. **This review treats III.E.2.a as covering our competitor data. Ask Google to confirm.**

**R-STORE: Policies III.E.4.b (last paragraph) and III.E.4.d**
> "To be clear, an API Client must not store statistics retrieved as Non-Authorized Data for more than 30 days."
>
> III.E.4.d: "API Clients may temporarily store limited amounts of Non-Authorized Data for as long as is necessary for the purposes of the API Client but not longer than 30 calendar days. … after 30 calendar days, the API Client must either delete or refresh the stored data."

**R-DISPLAY: Policies III.E.4.f**
> "API Clients must display the most updated API Data available in their user-facing presentations, including in user interfaces, although API Clients may display historical API Data provided that it is presented accurately in context of time."

**R-SCRAPE: Policies III.E.6**
> "You and your API Clients must not, and must not encourage, enable, or require others to, directly or indirectly, scrape YouTube Applications or Google Applications, or obtain scraped YouTube data or content."

**R-YTTOS: YouTube ToS** (permissions and restrictions)
> You may not "access the Service using any automated means (such as robots, botnets or scrapers) except (a) in the case of public search engines, in accordance with YouTube's robots.txt file; or (b) with YouTube's prior written permission;"

**R-AMEND: Policies III.L and the Amendment**
> III.L: "These policies are only applicable to audited developers with analytics use cases that have explicitly applied for permission to create additional metrics, store statistical data, or both, through the standard quota extension request from (starting June 01, 2026)."

("request from" is Google's typo for "form".)

> Amendment: "As a developer, you are generally prohibited from creating metrics that replace or modify the data returned by the YouTube API Services. However, subject to your acceptance of the amendment to the Developer Policies, to support advanced analytics and creator tools, YouTube permits the calculation of specific additional metrics … (select "Section 5: Use Cases, API Integration, and Feature Implementation" then "Analytics & Reporting" as your use case to accept these terms)."

The Amendment's approved categories:
1. Custom Channel Scores and Ratios
2. Financial Performance Projections
3. Content Categorization and Tagging
4. Viewer Sentiment Analysis
5. Gamification and Leaderboards
6. Brand Suitability & Safety Scoring

Storage: approved clients may keep "metrics (e.g., views, likes, subs count, comment counts) from statistical endpoints for up to 36 calendar months". However, "Other data (such as video titles, creator names, descriptions, and comment text) must still follow the 30-day refresh and deletion policy". It also requires: "You must distinguish these metrics from metrics sourced from API Data."

## Are quota extension and derived-metrics permission separate?

**Yes. They're two different permissions, requested through the same form, and both need a compliance audit first.**

| | Quota extension | Derived metrics / extended storage |
|---|---|---|
| What it grants | More than the default "100 search.list calls, 100 videos.insert calls, and 10,000 units per day" (Audit page) | Permission to compute the Amendment's metric categories, and to keep statistics up to 36 months (III.L, Amendment) |
| Rule | Policies III.D.3: "you can apply for a quota extension by completing an API Compliance Audit where you must specify the use case for which you need the extension." | Policies III.L: only for "audited developers with analytics use cases that have **explicitly applied for permission** to create additional metrics, store statistical data, or both" |
| Prerequisite | Audit page: "If you would like to request additional quota beyond the default allocation, you must first complete an audit" | "audited developers" (III.L) |
| How | "YouTube API Services - Audit and Quota Extension Form" (Audit page) | The same "standard quota extension request" form (III.L), choosing "Section 5 …" → "Analytics & Reporting" and accepting the amendment (Amendment) |
| Does one imply the other? | No. A quota increase alone doesn't grant derived-metric permission; III.L requires an **explicit** application for it. | No. It's about metrics and storage, not units. |

**What the pages don't say:**
- whether you can apply for derived-metrics permission without also requesting extra quota
- how long review takes
- whether a single-user, local tool qualifies as an "analytics use case"

The form itself may answer the first point. **Nothing has been submitted.**

**What the audit will likely check** (preparation, not submission). Policies III.A.1 requires API clients to "display a link to YouTube's Terms of Service" and to state users agree to it. III.A.2 requires a privacy policy that links to the Google Privacy Policy and explains what data is collected. The dashboard now shows the ToS link and the Google Privacy Policy link. **A full privacy policy page is still missing.**

## Feature-by-feature classification

Legend:
- **Allowed** without approval.
- **Requires approval** under III.L and the Amendment.
- **Not allowed** even with that approval, by my reading.
- **Unclear**: ask Google.
- **Alternative**: a compliant substitute.

### Phase 1 (built)

| # | Feature | Classification | Clauses | Status in code / alternative |
|---|---|---|---|---|
| 1 | Add own channels by URL; fetch public channel and video metadata with an API key | **Allowed** | III.D.1 (credentials); IV (Non-Authorized Data) | Implemented |
| 2 | Store snapshots of public statistics for up to 30 days | **Allowed** | R-STORE | Implemented: purged after 30 days |
| 3 | Store statistics for more than 30 days | **Requires approval** (up to 36 months) | R-STORE, R-AMEND storage | Not implemented. **Alternative:** add OAuth for your own channels. Their statistics then become Authorized Data, which III.E.4.b.3 allows "for as long as is necessary", with a re-check every 30 days. |
| 4 | Titles and descriptions kept for more than 30 days without refresh | **Not allowed** (even approved: "must still follow the 30-day refresh") | III.E.4.d; Amendment storage | **Fixed today:** videos not refreshed in 30 days are deleted. Stale channels have their API fields removed. Old job records and daily log files are deleted after 30 days. |
| 5 | Show raw counts, and history "in context of time" | **Allowed** | R-DISPLAY | Dashboard dates every snapshot |
| 6 | Views per 24 hours, channel average views | **Off until approval** (decision 2026-12-14). Derived: difference, division, average. | R-METRICS, R-AMEND-ACCEPTABLE | **Fixed 2026-12-14:** both now sit behind `YTI_DERIVED_METRICS_APPROVED` (default false). When false they are not computed, and their fields (with outlier ratio, baseline size and confidence) are removed from `/api/channels/{id}/performance` and from the channel page. Raw view counts and stored snapshots are unchanged. Set true only after Google's approval is confirmed. |
| 7 | Outlier ratio (video views ÷ channel median) | **Requires approval** (Amendment §1 "Custom Channel Scores and Ratios") | R-METRICS; R-PROHIBITED ("custom scores … ratios") | **Switched off by default today** (`YTI_DERIVED_METRICS_APPROVED=false`). **Alternative:** show raw view counts and publish dates only. (The earlier alternative, views next to the channel average, uses an average and is withdrawn.) |
| 8 | Sort a channel's videos by views | **Unclear.** Not a calculation, but the Guide lists sorting under "metrics". | R-ACCEPTABLE (not relied on) | **No longer used (2026-12-14).** With the switch off, videos are listed newest first, then by title. Ask Google before sorting by any YouTube figure again. |

### Phase 2: competitor intelligence

| # | Feature | Classification | Clauses | Alternative |
|---|---|---|---|---|
| 9 | Use `search.list` to find videos and channels for a topic; show what the API returned | **Allowed** | API function; quota per III.D.3 | — |
| 10 | Extract topics or keywords from your titles to decide what to search | **Allowed (my reading).** You're using your own titles to build queries, not labelling anyone's content. | — | Keep these query terms internal; don't present them as categories of other channels |
| 11 | Score competitors by "relevance" or topic overlap | **Requires approval** (Amendment §1, §3) | R-METRICS; R-PROHIBITED ("custom scores", "infer … content category") | List channels as the API returned them per query, with the query shown. You approve or ignore manually. |
| 12 | Sorted list of competitor channels by subscribers or views | **Unclear** (the Guide lists it; III.E.2.a and the 2026-12-14 decision don't rely on the Guide) | R-ACCEPTABLE ("Top viewed … channels sorted by … subscribers") vs R-AGGREGATE | Ask Google. Until then, show per-channel facts without cross-channel totals. |
| 13 | Rank or track competitors' views against each other over time, leaderboards | **Requires approval** (Amendment §5 "Gamification and Leaderboards") | R-PROHIBITED ("ranking or tracking views between different channels"); R-AGGREGATE | Per-channel pages without cross-channel ranking |
| 14 | Detect new uploads by tracked competitors | **Allowed** | Raw API data | — |
| 15 | "Breakout" detection by ratio to the channel's norm | **Requires approval** (§1) | R-METRICS | Filter on raw thresholds, for example: published in the last 14 days AND views ≥ X AND channel subscribers ≤ Y. These are filters on API values, not new metrics. |

### Phases 3–5

| # | Feature | Classification | Clauses | Alternative |
|---|---|---|---|---|
| 16 | Keyword clustering or niche categorization of other people's videos and channels | **Requires approval** (Amendment §3 "Content Categorization and Tagging": tags must be "additive and distinct from YouTube's video categories" and disclosed) | R-PROHIBITED ("Infer or estimate the content category/type") | Without approval, use only the API's own `categoryId`/topic fields and your search queries |
| 17 | Keyword "competition" or "opportunity" scores | **Requires approval** (§1) | R-METRICS | Show raw counts: number of results, view counts of top results, publish dates |
| 18 | Read comments (`commentThreads.list`), store the text for up to 30 days | **Allowed** | R-STORE | — |
| 19 | NLP on comments: question extraction, sentiment | **Requires approval** (Amendment §4, listed under "Allowed": "Using Natural Language Processing (NLP) on comments fetched via the Data API to publish a "Channel Happiness Report" or satisfaction rating"; under "Do not": "Infer or estimate sensitive protected attributes of the audience or creator") | R-PROHIBITED ("Estimate viewer satisfaction") | Show raw comments filtered by a literal "?" search. That's a filter, not inference. |
| 20 | Competitor transcripts through the API | **Not allowed for others' videos** | captions.download: "Calling this method requires permission to edit the video's captions." | Titles, descriptions, tags, comments |
| 21 | Transcripts or metadata via scraping, yt-dlp, or `youtube-transcript-api`-style tools | **Not allowed** | R-SCRAPE; R-YTTOS; III.E.1 (no downloading audiovisual content) | — |
| 22 | YouTube or Google autocomplete suggestions | **Not allowed** (scraping "Google Applications") | R-SCRAPE | Official Google Trends API, only if accepted to its alpha; separate terms not reviewed here |
| 23 | Merging Trends or other external data into YouTube metrics | **Not allowed** | R-PROHIBITED ("Merge or combine YouTube API data with any other data") | Display side by side with a clear "not from YouTube" label (III.E.4.h second sentence) |
| 24 | Using third-party research data (vidIQ, NexLev, etc.) inside this tool (Keyword Planner, Trends and vidIQ checked 2026-12-14 in KEYWORD_SOURCES_AND_AUDIENCE_QUESTIONS.md) | **Risk: avoid.** Can't merge (R-PROHIBITED). If a vendor's data is scraped, III.E.6 forbids obtaining it, and their sourcing is unverified. | R-SCRAPE, R-PROHIBITED | Keep vendor tools separate from this API client |
| 25 | Market-wide trend findings ("niche X is growing on YouTube") | **Unclear, high risk even with approval.** The Amendment doesn't mention III.E.2.b. | R-AGGREGATE b; R-PROHIBITED ("Gain insights … any other aspect of YouTube's business") | Frame findings as facts about specific channels and videos, not YouTube-wide statistics. Ask Google. |
| 26 | Per-market discovery: `search.list` with `regionCode`/`relevanceLanguage`; a channel's self-declared `country` | **Allowed** (raw API results and fields) | — | Built as `services/markets.py`: one owner-typed search per market (English-speaking and German-speaking sets), latest results shown side by side in API order, sorted by channel name, no counts or scores. The same view works for 2 to 5 saved searches the owner ticks (different wording or language); it reads stored results only and never writes its own queries. |
| 27 | Estimating which country or language a channel's **audience** is in | **Not allowed** (not among the Amendment's categories) | R-PROHIBITED ("Estimate audience … demographics, or audience composition") | Your own channels: YouTube Analytics API with OAuth (Authorized Data) |
| 28 | RPM, CPM or revenue estimates for other channels or videos | **Requires approval** (Amendment §2: "clearly presented as third-party estimates", with a disclaimer that they're "not approved by Google") | R-PROHIBITED ("average advertising CPM", "financial performance") | Show market-level ad context from **non-YouTube** sources, separately and labelled. Never compute it with API data. Your own revenue: YouTube Analytics API with OAuth. |
| 29 | Saying whether a channel is monetized, or should be | **Not allowed** (not among the Amendment's categories) | R-PROHIBITED ("Estimate the monetization status") | — |

### Topic cards (Stage B: designed, NOT built; blocked until Day 1, Day 2 and your policy review)

Full spec: `docs/TOPIC_CARDS.md`.

| # | Card element | Classification | Clauses | Design |
|---|---|---|---|---|
| 34 | Topic = a search query you type yourself | **Allowed** (my reading) | API function (`search.list`) | No automatic topic extraction, and no labelling of anyone's content |
| 35 | Videos and channels returned by that search, in the API's order | **Allowed** (raw results); III.E.2.a aggregation question still open (Google question 7) | III.E.2.a | No scores, ranks, totals or re-sorting |
| 36 | Raw figures per video and channel, with fetch time | **Allowed**, within R-STORE (30 days) | R-STORE, R-DISPLAY | Raw fields only |
| 37 | Averages, counts, views per day, ratios, cross-channel figures | **Off until approval** | R-METRICS, R-AMEND-ACCEPTABLE | Not computed. The card says "derived figures off pending YouTube approval". |
| 38 | Audience questions: comments whose text contains "?" (reviewed 2026-12-14 in KEYWORD_SOURCES_AND_AUDIENCE_QUESTIONS.md; **built 2026-12-15 on the owner's go-ahead**, `services/audience.py`, switch `YTI_AUDIENCE_QUESTIONS_ENABLED`) | **Unclear but low risk** (a filter, not a metric; Google question 6) | R-STORE (30-day text) | Literal filter only. No NLP, sentiment or AI. Comment text deleted after 30 days. |
| 39 | Evidence IDs and source links (youtube.com URL, endpoint, fetch time) | **Allowed** | III.E.4.h disclosure | Shown on every card |
| 40 | Limitations ("comments disabled", "data older than 7 days", "search results are a sample") | **Allowed** (my reading: statements about our own collection, not YouTube metrics). The count-based rules ("one channel", "fewer than three videos") are **unresolved** (Google question 8) and excluded. | — | Fixed sentences chosen by rules. No conclusions about YouTube. |

### Phases 6–7

| # | Feature | Classification | Clauses | Alternative |
|---|---|---|---|---|
| 30 | Local LLM writes video ideas and titles from API data | **Not used** (decision 2026-12-14). It was also unclear under III.E.4.h(ii). | R-METRICS | Removed from the architecture after 4 failed benchmarks. `YTI_LLM_ENABLED=false`. Replaced by topic cards (rows 34–40). |
| 31 | Daily reports containing API data | **Allowed for up to 30 days** | R-STORE | Archive older than 30 days must drop API fields, keeping only IDs and our own text, or be deleted. To design in Phase 7. |
| 32 | Daily scheduled collection with API key | **Allowed** | III.D.3 (quota) | — |
| 33 | Same API key in Codespaces and on the laptop | **Allowed**: one API Project per client; not shared with third parties | III.D.1.c, III.D.1.d | Don't give the key to any other service |

### Research platform (built 2026-12-14)

Built under the "no derived metrics" decision. Each row says what the code does, not what it might do later.

| # | Feature | Classification | Clauses | How it's built |
|---|---|---|---|---|
| 41 | Discovery: `search.list` for searches the owner typed (dashboard or CLI), results stored with query, position, time | **Allowed** (row 9) | API function; III.D.3 | Queries carry `created_by="user"`; the code never writes queries. This supersedes row 10: no queries are built from titles. |
| 41a | Search YouTube now (Video Research page, `cli search`): the owner's typed words with `search.list`'s own `videoDuration` (short/medium/long) and `order` (`relevance`, `date`, `viewCount`) parameters | **Allowed** (rows 9, 41) | API function; III.D.3 | The length buckets and the view-count order are YouTube's; the tool doesn't classify videos or re-sort them. Results are shown in the API's order with raw figures and their collection time. No Shorts label is made from durations. |
| 42 | New channel found by a search → stored as "discovered", unclassified, plus an in-app alert | **Allowed** (my reading): a record of what the API returned | R-STORE | Never labelled a competitor automatically; the owner classifies. Alert wording is fixed and says growth is not confirmed. |
| 43 | Daily raw observation of discovered channels (`channels.list`) | **Allowed within 30 days** | III.E.4.c–d | Snapshots older than 30 days are deleted; unrefreshed metadata is scrubbed. So "history" is a rolling 30 days, not long-term monitoring. |
| 44 | Emerging-channel status labels "recently created", "actively publishing", "growth suspected", "growth evidence available", "established" | **Not built**: each needs a threshold or a comparison of figures | R-METRICS (rows 15, 37, 40) | Replaced by filters on dates the owner picks ("created on/after", "has a video published on/after") and the raw dated observations. |
| 45 | Evidence sentence switching between "not yet sufficient" and "multiple dated public observations available" | **Unclear** (Google question 9) | — | Checks only whether more than one stored observation exists; no number is shown or computed from YouTube figures. Remove it if Google says no. |
| 46 | Number of dated observations per channel | **Not shown** (owner's instruction: only if counting is approved) | Google question 8 | The observations themselves are listed. |
| 47 | Competitor comparison table | **Allowed** as raw per-channel figures with collection times | R-DISPLAY | Ordered by title, never by a figure. No totals or ranks. |
| 47a | Side-by-side page (`/compare`): 2–5 owner-picked channels, raw channel fields and figures, latest stored uploads with raw figures, each with its collection time; optional "as of" date picks the newest stored value up to that day | **Allowed** (row 47) | III.E.4.h (nothing derived) | Columns stay in the owner's order. No differences, ratios, averages, upload frequency, stored-row counts or rankings. Not exposed through MCP while question 12 is open. |
| 48 | Research briefs and reports | **Allowed for up to 30 days** (row 31) | R-STORE | Built by code from stored records; facts, observed data, observations, hypotheses, recommendations and missing evidence in separate sections; deleted after 30 days because they quote API data. |
| 49 | "Changes since the previous report" | **Allowed** (my reading): lists records first stored after the previous report's date | — | Set difference on our own record dates; no figure is compared. |
| 50 | Ignored channels keep their channel ID (title and other API fields scrubbed after 30 days) so they aren't re-alerted | **Unclear** (Google question 10) | III.E.4.d | ID kept; everything else follows the 30-day rule. |
| 50a | Topic pages: several typed searches per topic, videos and channels the owner pins with a note, and "your coverage": the owner's own channels' stored uploads whose title or description contains every word of a search (also `/topics/gaps` for all open topics) | **Allowed** for the searches and the raw results (rows 9, 34–36). Coverage is **allowed (my reading)**: a literal text filter on stored records, like stored-video search, listed without counts. Pins keep the YouTube video or channel ID after 30 days, which is **unclear** in the same way as row 50 (Google question 10). | III.E.4.d, III.E.4.h | Every word must appear; nothing is scored, counted, ranked or labelled, and no query is generated from anyone's titles. Pins keep only the ID and the owner's note; their titles and figures come from stored records and follow the 30-day rule. |
| 51 | Local MCP server exposing stored data to Claude Code | **Unclear** (Google question 12). Correction 2026-12-14: an earlier version of this row said "no third party". That was wrong: Claude Code sends tool results to Anthropic's API as part of the conversation, so stored API data leaves the machine when the owner uses these tools. | III.A.2.e (disclosure); API Services Terms §7 (describe sharing with third parties) | Disclosed in the privacy policy. Read-only by default; no SQL; live searches only with the owner's stored queries. Claude is told not to compute derived figures from it (skill + server instructions). Don't register the server until you've decided on this. |
| 52 | Video thumbnails shown on Creative References | **Allowed** (thumbnail URLs from the API, displayed with a link to the video) | R-DISPLAY | Not downloaded or modified. |
| 53 | Recurring subjects across titles | **Not built**: Stage B, blocked | row 37 | Briefs list it under "Missing evidence". |
| 53a | Audience questions on topic and channel pages | **Built 2026-12-15** (row 38) | R-STORE, RMF comments | One `commentThreads.list` call per video on the owner's press (topic: pinned videos + top 10 results per search; channel: its 10 newest stored uploads; 25 per press); only comments containing ?, ？, ؟ or ¿ are stored, word for word, with like count and dates; no author name; shown with the video title, channel name and a link to the comment; newest fetch per video only; deleted after 30 days by retention; not copied into saved briefs; not exported; not exposed over MCP (correction 2026-12-16: the Phase E research brief did send question text to Claude; since then it is sent only if the owner sets `YTI_MCP_SHARE_AUDIENCE_QUESTIONS=true`, off by default, and Claude still may not group or count them). Comments disabled → "Comments are disabled on …". |
| 53b | Featured channels on channel pages | **Built 2026-12-15** | R-STORE (30 days), III.E.4.h (nothing derived) | One `channelSections.list` call (1 unit, `channelId`, no OAuth for public channels, per the official reference read 2026-12-15) on the owner's press; keeps only the channel IDs in `multipleChannels` sections, in page order; section titles are not stored; newest check per channel only; 20-hour re-check guard; deleted after 30 days by retention. New IDs go through the same `channels.list` path as search discovery (discovered, in-app alert, source text names the call). Presented as the owner's own choice, not similarity: no scoring, ranking or counts across channels. Not exported, not exposed over MCP. Not checked live: whether channels still publish these sections after YouTube's channel-page redesigns is unknown until the Day 1 run. |
| 53c | Upload calendar per channel (`/channels/{id}/calendar`) | **Built 2026-12-15** | III.E.4.h (nothing derived) | Stored `publishedAt` values placed on Monday-first month grids (3, 6 or 12 months), time shown in the owner's offset (`YTI_LOCAL_UTC_OFFSET_HOURS`). No API calls. No counts per day, week or month, no cadence, average gap, streak or "best day", no highlighting of any day. Reads only what retention has kept. |
| 53d | Suggestions list (`/suggestions`, `backend/app/suggestion_lists/suggestions_*.json`) | **Built 2026-12-15** | III.D.3 (no queries built by the tool); III.E.4.h | A static, hand-researched file of channel handles and search phrases, made outside the tool with web searches. The tool never fetches, scrapes or generates suggestions and never stores one on its own: each item becomes a tracked channel (`channels.list`, 1 unit) or a saved search (`created_by="user"`) only when the owner presses Add or Add all. Holds no numbers, rankings or scores. Hidden items are kept in `app_settings` as a list of ids. |
| 53e | Raw-count charts on channel pages (`services/charts.py`, `raw_chart` macro) | **Built 2026-12-15** | III.E.4 (derived metrics) | Plots only the raw `subscriber_count` and `view_count` values YouTube returned, one per collection day, from snapshots already kept under the retention rules. The only arithmetic is pixel placement. No growth, slope, rate, average or percentage is computed or labelled; the caption says so, and subscribers and views are never put on one shared axis. Hidden subscriber counts are left out. |
| 53f | Research groups, group links, labels and review history (`research_groups`, `channel_group_links`, `channel_labels`, `channel_review_events`) | **Built 2026-12-15 (Phase 2)** | III.E.4.h (nothing derived) | Hold only channel IDs, dates and the owner's own words (group names, link reasons, labels, candidate niches). No API text or figures. Kept beyond 30 days as user records, like profiles and notes. Size labels are set by the owner, never computed. |
| 53g | Discovery events (`discovery_events`) | **Built 2026-12-15 (Phase 2)** | III.E.4.d, Google question 10 | One row per time discovery met a channel: channel ID, video ID, the owner's query words, region, language, group, date. No titles or counts. Video IDs are kept beyond 30 days to preserve discovery history; this is the same open question as pinned video IDs (question 10) and should be asked in the same application. |
| 53h | Owner-recorded audience problems, word-match coverage and search-phrase ideas (topic page, `yti research`, research brief sections A/N) | **Built 2026-12-16** (my reading) | III.E.4.h, row 19, row 50a | The problem is the owner's own note (his words and his source link), not extracted from comments: no NLP or AI reads comments for him (row 19 stays blocked). Coverage is the same literal filter as row 50a: a stored video "covers" a problem when its title or description contains every one of up to 6 match words the owner chose. Results are listed with links, never counted, scored or ranked. Phrase ideas are fixed patterns applied to the owner's own words (topic title, match words); they are not demand data and nothing is searched until he saves one. Claude cannot record a problem over MCP. |
| 53i | Saved research briefs (`saved_briefs`, Saved Briefs page, MCP `save_research_brief`) | **Built 2026-12-16** (my reading; IDs kept beyond 30 days = Google question 10) | R-STORE, III.E.4.h, row 51 | A report and seven title ideas written by Claude in its own words at the owner's request, plus the cited evidence IDs with their youtube.com link and collection date. Kept beyond 30 days as the owner's record. Saving is refused if the report or a hook repeats a stored YouTube title of 20+ characters; the tool description tells Claude not to copy view, like or subscriber figures (not machine-checked, so a figure written in prose could slip through; review before keeping). Titles must cite evidence IDs that exist in the brief at save time. Write tool, off unless `YTI_MCP_ALLOW_WRITES=true`. The report is Claude's judgment, not a metric: it holds no score, rank or forecast. |
| 53j | Research providers registry (`yti providers`, MCP `list_research_providers`) | **Built 2026-12-16** | III.E.6 | A static list of sources and access status. Calls nothing. No connector exists for Trends API, Keyword Planner or vidIQ (docs/RESEARCH_PROVIDERS.md). |
| 53k | Emerging channels: search-language and creation-date range filters, MCP filters | **Built 2026-12-16** | III.E.4.h | Filters on raw stored values with ranges the owner types; no thresholds of ours. Every row says growth is unknown; a newly found channel is never described as growing. Observation history is described in words (none / one / more than one), not as a number. |
| 53l | Keyword evidence (`keyword_evidence` table, Keyword evidence page, `yti research keyword-add`, MCP read-only) | **Built 2026-12-16** | III.E.6, III.E.4.h | Rows are typed by the owner from a named source with a URL and a date. Source types stay separate and are never combined. A figure is stored only as text exactly as the source showed it; YouTube search results take none. Claude has no tool to record a row, so no figure in it comes from Claude or the app. |
| 53m | Opportunities (`opportunities` table, Opportunities page, MCP `propose_opportunity`) | **Built 2026-12-16** | III.E.4.h | A link from an audience problem to its evidence, competitor and owned coverage and an idea. No score or count. Facts, hypothesis and recommendation are stored apart. A gap or search alone is refused as evidence; raw figures in text are refused. Claude can only propose; the owner approves. |
| 53n | Competitor and niche research views (MCP `get_competitor_research`, `get_niche_research`) | **Built 2026-12-16** | III.E.4.h, rows 46/47 | Read-only views of stored data. No derived comparison or growth figure; every found channel is "newly discovered", growth not assessed. Owned channels are refused as competitors. |
| 54 | Database backups (`database/backups`, 14 kept) | **Fixed 2026-12-14**. Before this, `run_daily.ps1` copied the whole database and kept 14 copies, so API data could stay on disk for about 30 + 14 days. That broke the 30-day limit. | III.E.4.d | **Changed 2026-12-15 at the owner's request: cleaning is now explicit.** `cli backup` only adds a new snapshot and never changes older backups. The retention pass (14 kept, 30-day rule, VACUUM) runs only with `cli backup --prune-old --apply`. **Open risk:** until the owner runs it, backups can hold API data older than 30 days. |
| 55 | User-data exports (`database/exports`, 60 kept) | **Allowed**: they contain no API data | III.E.4.d | Added 2026-12-14. Only user-entered records are written: niches, queries, the user's labels on channels, profiles, relationships, topics, notes. Titles, handles, descriptions, statistics, videos, search hits, alerts, reports and job records are left out. Channels are identified by channel ID only, which the live database already keeps after the 30-day scrub (row 50; question 10 covers ignored channels). Channels nobody has reviewed are not exported. Import refuses a file that doesn't declare itself free of API data. Note bodies are the user's own text; if a user pastes an API title into a note, that text is theirs to manage. Version 2 (2026-12-16) adds saved briefs, keyword evidence and opportunities. A saved brief's evidence list is reduced to each ID's section and source URL and marked expired: the API-derived details (collected_at, video/channel keys, any figures) are never written, and an import strips them again even if someone edits them back into a file. The brief's report and titles are exported as written; they are text the owner reviewed or Claude wrote. Keyword evidence is the owner's own record of a named source. Version 1 files still import. Records of a research group the target database doesn't have are skipped, never filed as global; a target channel is kept only if it is an owned channel of the same group there. |
| 55 | Deleted rows staying readable in SQLite free pages and the WAL | **Fixed 2026-12-14** (my reading: the rule says "delete", so deleted data shouldn't be recoverable from the file) | III.E.4.d | The daily run ends with a `compact` step (WAL checkpoint, VACUUM, checkpoint). A test checks that a deleted title's bytes are gone from the file. |

## What this means for Phase 2

**Without approval, Phase 2 can still deliver:**
- search-based discovery
- per-query competitor lists you approve by hand
- new-upload detection
- raw-threshold breakout filters
- raw API figures with their fetch time (no averages, view gains or other derived calculations; see the decision above)

**Every derived calculation (averages, sums, counts, views per day, ratios, scores, rankings, categorization, estimates) has to sit behind `YTI_DERIVED_METRICS_APPROVED`**, which defaults to false.

**Before relying on interpretation, ask Google directly in the application:**
1. Does III.E.2.a apply to Non-Authorized Data about competitors?
2. Does the Amendment's §5 approval override III.E.2.a?
3. Are niche-level findings an "insight into YouTube's business" under III.E.2.b?
4. Is LLM-generated ideation "derived data"? (No longer needed for this project, but kept for the record.)
5. Do simple averages, differences and views per day of **Non-Authorized** data need the amendment, as the Amendment page implies, or are they allowed without it, as the Guide says?
6. Is filtering raw comments by the literal character "?" a derived metric?
7. Is displaying search results in the API's returned order, with raw figures for each video and channel, a form of aggregation under III.E.2.a?
8. Is counting results internally to choose a limitation sentence (for example "fewer than three videos were returned"), with no number displayed, a derived metric?
9. Is choosing a fixed sentence based on whether more than one dated observation of a channel is stored (row 45), with no figure shown, a derived metric?
10. May an API client keep a channel ID beyond 30 days solely to remember that the user chose to ignore that channel (row 50)?
11. Is storing the position at which `search.list` returned a video (row 41) "API data" subject to the 30-day rule? (We treat it as such and delete it.)
12. May the owner pass stored API data (titles, raw figures) to an AI assistant (Claude, run by Anthropic) for their own research, if this is disclosed in the privacy policy (row 51)? Neither the Developer Policies nor the API Services Terms (both last updated 2026-11-06) mention AI assistants; I searched both for "artificial intelligence", "machine learning", "train" and "third part".

## Open compliance to-dos (not yet done)

0. ~~Phase 1 conflict (row 6)~~ and ~~"Age (d)"~~: both fixed 2026-12-14. The channel page shows the raw publish date (UTC). Age in days is computed and returned only when `YTI_DERIVED_METRICS_APPROVED=true`.

   **Leak audit, 2026-12-14, switch off.** What the API and dashboard show:
   - **Raw API fields:** titles, IDs, `publishedAt`, channel creation date, country, view, subscriber and video counts, and snapshot history with dates.
   - **The tool's own operational data:** quota units used, job status, and items processed.
   - **Nothing else.** The performance endpoint returns exactly `youtube_video_id`, `title`, `published_at`, `views` and `notes`. A test enforces this.

   **`videos.is_short_guess`: generation stopped 2026-12-14.** The collector used to set it to "duration ≤ 180 s" (an earlier version of this note wrongly said 60 s). That is a guess at the video's format, which falls under R-PROHIBITED ("Infer or estimate the content category/type"). Now:
   - `upsert_video` no longer computes or writes it. New rows get NULL; an existing row's old value is neither recomputed nor cleared. The `SHORTS_MAX_SECONDS` constant is gone.
   - The column and the old values are still in the database. Deleting them is your decision and hasn't been done.
   - The field was never in an API schema, template or `VideoPerformance`. A test now checks every GET endpoint and page that returns channel or video data (with a stored historical value present), in both switch states.

   **`videos.duration_seconds`: reviewed, unchanged.** The API's `contentDetails.duration` is an ISO 8601 string. The [videos resource page](https://developers.google.com/youtube/v3/docs/videos) (last updated 2026-12-03) says: "The length of the video. The value is an ISO 8601 duration", e.g. `PT15M51S`, or `P0D` for live broadcasts. `parse_duration` turns it into whole seconds (`days×86400 + hours×3600 + minutes×60 + seconds`). It adds nothing that isn't in the string, and it uses no other video, channel or time. My reading is that it's a representation of YouTube's raw value, not independently derived data. Google hasn't confirmed this. Two edge cases:
   - An unparseable string is stored as NULL, not guessed.
   - `P0D` becomes 0.

   It is stored but not shown anywhere. If Google says even a unit conversion counts, store the raw string instead (a schema change, needs your approval).

   **Display order (changed 2026-12-14):** with the switch off, the channel page and API now list videos newest first, then by title. They no longer order by view count, which your "no rankings" rule covers and Google's Guide lists among "metrics" (row 8).

   **Review fixes, 2026-12-14.**
   - The 30-day rule now runs even when the API work fails (quota, revoked key, network). `cli daily` applies it first, with no API call, and also runs without a key.
   - `YTI_SNAPSHOT_RETENTION_DAYS` can no longer be set above 30.
   - Log files are deleted on day 30, not day 31.
   - The MCP `create_research_note` tool tells Claude not to copy titles or YouTube figures into notes, because notes are user records kept past 30 days. The owner should still not paste API figures into notes.
   - Live-validation outputs (`day*.json`, `data/validation.db`) hold API data and are not cleaned by the tool: delete them within 30 days of the run.
1. Privacy policy page in the dashboard (III.A.2). Needed before any audit.
2. A data-deletion control (III.E.4.g) if the tool ever handles Authorized Data (OAuth). Not needed while it's API-key only.
3. Phase 7 report archive retention design (item 31).
