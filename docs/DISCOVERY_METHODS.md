# Discovery methods

Rewritten 2026-12-16 (Phase A5). Part 1 lists every way the app finds channels, videos and
questions, with its cost and what it keeps. Part 2 lists methods people often ask for that the
official YouTube Data API v3 cannot do, with the reason and the source. Every claim about the API
or Google's policies was checked on developers.google.com or support.google.com on 2026-12-15/16;
"not confirmed" marks what the current pages did not show.

Sources used below:
- [Q] Quota costs: https://developers.google.com/youtube/v3/determine_quota_cost
- [R] Data API reference index: https://developers.google.com/youtube/v3/docs
- [S] search.list: https://developers.google.com/youtube/v3/docs/search/list
- [V] videos.list: https://developers.google.com/youtube/v3/docs/videos/list
- [C] channels resource: https://developers.google.com/youtube/v3/docs/channels
- [H] Revision history: https://developers.google.com/youtube/v3/revision_history
- [P] Developer Policies: https://developers.google.com/youtube/terms/developer-policies
- [G] Complying with the Developer Policies: https://developers.google.com/youtube/terms/developer-policies-guide
- [A] Quota and compliance audits: https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits

## Part 1: what the app does

Each time a channel is found, one row goes into `discovery_events` (method, the owner's search
words, region, language, research group, date). Rows are never edited, so the first and every later
discovery stay readable (`/channels/{id}/history`, MCP `get_channel_discovery_history`).

### Channel discovery (`discovery_events.method`)

| Method | API call | Quota [Q] | Runs when | Kept as evidence | Limits |
|---|---|---|---|---|---|
| `search` | `search.list` (type=video) with words the owner typed, plus `regionCode`, `relevanceLanguage`, publish window, YouTube's `videoDuration`, `order`; up to 50 results, one page per run | 1 unit per call from the separate search bucket (100 calls/day by default), then `channels.list`/`videos.list` at 1 unit per call of up to 50 IDs | The owner presses Run or Search (Keyword Research, Video Research, Topic Research, `cli search`, `cli discover`), or the daily task runs a search scheduled daily/weekly (at most `YTI_DISCOVERY_MAX_QUERIES_PER_RUN`, default 20) | query text and id, region, language, the video that led to the channel, its position in the results, run time, research group of the query (or none = global research), first time seen or not | YouTube's own order for one run. Not search volume, demand or a ranking. `regionCode` means "display the content as seen by viewers in this country" [S], not where the audience lives |
| `featured` | `channelSections.list` of one stored channel, sections of type `multipleChannels` | 1 unit, plus `channels.list` for new channels | The owner presses "Check featured channels" on a channel page | the channel that featured it, its group | The featuring channel's own choice, not similarity. Lists deleted after 30 days |
| `suggestion` | `channels.list` | 1 unit per channel added | The owner presses Add on Suggestions | list name, research group | The lists in `backend/app/suggestion_lists/` were researched by hand outside the tool; they hold no figures |
| `manual` | `channels.list` | 1 unit | The owner pastes a URL, @handle or channel ID (dashboard or `cli add-channel`) | who added it | none |
| `legacy` | none | none | Once, by the Phase 2 migration | the old `discovery_source` text | Only the first discovery date is known |

Every discovered channel is stored once (unique channel ID), gets the labels **Newly Discovered**
and **Pending Review**, and is never made a competitor, reference or owned channel automatically.
Review path on the Emerging page: Discovered → Evidence stored → Duplicate check (by channel ID) →
Candidate niche (typed by the owner) → Human review → Approved (linked to a research group with a
role and a reason). The owner's three channels (Survival Pulse Zone and The Survival Legacy in
`firearms-survival`, FuturesTech in `technology`) can only ever be `owned`, never competitors or
references.

**Growth Status Unknown** applies to every channel: no growth figure is calculated (derived metrics
need Google's approval, see `docs/GOOGLE_DERIVED_METRICS_APPLICATION.md`). Size labels (Small
Channel, Established Channel, Potential Emerging Channel) are set by the owner, not computed.

### Other ways the app finds material (no channel event unless a search runs)

| Feature | API call | Quota [Q] | What it gives | Limits |
|---|---|---|---|---|
| Same search in several markets (`add-query --markets US,GB,CA,AU`, `compare-markets`) | one `search.list` per region | 1 search unit per region per run | each market's latest results side by side | Not demand per country |
| Compare 2 to 5 saved searches (`compare-queries`), Topic pages | none | 0 | stored results side by side | Stored data only (30 days) |
| Search stored videos (`search_public_videos`, dashboard search) | none | 0 | titles/descriptions already in the database | Only what was collected |
| Audience questions (topic and channel pages) | `commentThreads.list` per video | 1 unit per video, 25 videos per press | top-level comments that contain a question mark, word for word, with a link | No author names stored; nothing counted or scored; deleted after 30 days |
| Content gaps (`/topics/gaps`, MCP `get_content_gaps`) | none | 0 | which saved searches none of your uploads in the same group contain | Plain word match, not demand |
| Research brief (MCP `get_research_brief`) | none | 0 | one topic of one group: searches, top stored videos, competitors, questions, gaps, each with evidence ID, URL and date | Raw values only |
| Tracked channels' uploads (`collect`, daily run) | `channels.list`, `playlistItems.list`, `videos.list` | 1 unit per call (up to 50 IDs per call) | dated raw figures of tracked channels | 30-day history |

Market fields are kept apart and never guessed from language: channel country (set by the
channel itself, "the country with which the channel is associated" [C], unverified), video location
(not collected), search regions that found it, and the owner's target markets.

## Part 2: what the official API cannot do (so the app doesn't)

| Wanted | Status | Reason and source |
|---|---|---|
| Search channels by subscriber count, view count or channel age ("channels with 1k–50k subs") | Not possible | `search.list` has no subscriber, view-count or creation-date filter for channels; `channelType` accepts only `any` or `show` [S]. The app can only show the raw `subscriberCount` of channels a search already returned; YouTube rounds it down to three significant figures, and a hidden count is returned only to the channel's owner [C]. Filtering stored results by those raw numbers is display, not a search |
| A "rising", "emerging", "trending channels" or "breakout" endpoint | Does not exist | The reference lists no such resource or method [R]. The only chart is `videos.list?chart=mostPopular`: most popular *videos* for a `regionCode` and `videoCategoryId`, 1 to 50 per page [V]. The app does not use it yet. Calling a channel "rising" would need a growth calculation, which is a derived metric (see below) |
| Related videos / "videos like this" (`relatedToVideoId`) | Removed | Deprecated on 2023-06-12, unsupported since 2023-08-07, and removed from the docs [H]. Featured channels (`channelSections.list`) are the channel owner's own picks, not a similarity list |
| Keyword search volume, "search demand", competition scores | Not in the API | No resource returns search volume [R]; search results come in YouTube's order with no volume field [S]. Google Ads Keyword Planner and Google Trends are separate Google products, not part of the YouTube Data API; they are the next planned integrations (owner decision D5) and are not used now |
| YouTube search autocomplete / suggestions | Not used | No suggest or autocomplete resource is in the official reference [R]. The app calls only documented YouTube Data API methods, so undocumented endpoints are not used |
| Scraping YouTube pages (search pages, channel About pages, Videos tabs) | Forbidden | Developer Policies III.E.6: clients may not scrape YouTube or obtain scraped YouTube data; only public search engines may scrape under robots.txt [P] |
| Unlimited searches | Limited | `search.list` has its own default allowance of 100 calls per day at 1 unit each; all other endpoints share 10,000 units per day; quotas reset at midnight Pacific time [Q]. More needs an audit through the Audit and Quota Extension Form [A]. (Older docs and our Phase 0 audit said 100 units per search call; the current Quota Calculator says 1 per call in a 100-call bucket, which is what the app counts.) |
| Every result for a query | Limited | Results come one page at a time (`pageToken`) [S]. A fixed cap on total results (often quoted as about 500) and a 0–50 range for `maxResults` are **not confirmed**: the current search.list page gives no range [S]. The app asks for at most 50 per call, one page per run |
| Growth rates, subscriber gains over N days, averages, ratios, rankings, scores | Off until approved | Developer Policies III.E.4.h: no "new or derived data or metrics" from API data [P]. III.L allows more only for audited developers with analytics use cases whose request was approved [P]. The policy guide lists simple-math examples (e.g. "number of subscribers gained or lost", averages) as acceptable [G]; the owner decided (D3) to keep all of them off until Google's written approval or clarification. See `docs/GOOGLE_DERIVED_METRICS_APPLICATION.md` |
| Keeping public statistics longer than 30 days | Not allowed now | III.E.4.b: statistics retrieved as non-authorized data may not be stored for more than 30 days [P]. Approved analytics developers may keep public statistics up to 36 calendar months under the derived-metrics amendment; titles, creator names, descriptions and comment text stay under the 30-day rule |
| Private analytics of other channels (watch time, CTR, impressions, retention, demographics, revenue) | Not available | Only a channel's owner can authorize YouTube Analytics for that channel. For the owner's own channels, a separate read-only OAuth integration (YouTube Analytics API) is being prepared behind a disabled flag; it is never mixed with public competitor data |
| Video location / where viewers are | Not collected | Channel `country` is self-declared [C]; `regionCode` is a result filter [S]; audience geography exists only in the channel owner's own Analytics |

## What to do instead

- Type more specific searches and run them in several markets; the evidence (query, position, date)
  is stored for each channel found.
- Press "Check featured channels" on strong competitors: 1 unit, and it shows whom they feature.
- Review discovered channels by hand and link the good ones to a research group with a reason.
- For your own channels' watch time, CTR, retention and search terms, use the own-channel
  Analytics integration once it is enabled (needs your Google sign-in for each channel).
