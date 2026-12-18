# NexLev parity, 18 Dec 2026

## Evidence and its limits

- nexlev.io was **not reachable** from this container (network allowlist, DNS ENOTFOUND). No page was read.
- What I used instead: NexLev's own MCP server catalogue, available in this session. It lists tool names and the
  vendor's description of each (for example `search_niche_finder_channels`, `faceless_outliers_videos`,
  `get_video_rpm`). That's vendor-published capability evidence. It is **not** proof the feature works or is
  accurate, and I didn't call any tool: calls need a NexLev account and may cost credits.
- NexLev's own description claims "a curated database of 50,000+ YouTube channels" with revenue estimates, outlier
  scores and faceless classification. **Externally unverified.** I can't check the size or the accuracy.
- Paywalled behaviour: all of it, as far as I can tell. Marked externally unverified.

## A. Original scope: the 9 NexLev-inspired items (from the tracker)

| # | NexLev capability (catalogue) | Ours | This audit | Evidence |
|---|---|---|---|---|
| N1 | Niche finder by topic (`search_niche_finder_channels`, semantic search over their database) | /niches, /research. Searches only what the owner's own saved searches stored, using wording match, not meaning | PASS (cloud browser), narrower by design | U3, OI-*, SC-A |
| N2 | New and emerging channels (numeric filters) | /emerging, niche Channels table | PASS (cloud browser) | DC-COUNTRY2, NC-*, 22 e2e filter steps |
| N3 | Similar channels, competitors (`get_similar_channels`) | /competitors (channels that share search results), classification | PASS (cloud browser) | CM-1, CM-2 |
| N4 | Video idea engine (`video_lab_idea_engine`) | /niches/{slug}/ideas, /opportunities, rules-based | PASS (cloud browser) | F11, CO-1 |
| N5 | Creative references, swipe file (`save_to_swipefile`) | /creative, /saved | PASS (page loads only) | PG-creative, PG-saved |
| N6 | Own-channel analytics (`get_my_*`) | /audience, own_analytics (owner's OAuth, off by default) | PASS (mocked only) | pytest |
| N7 | Faceless detection (`check_faceless_channel`, `latest_discovered_faceless_niches`) | none | POLICY RESTRICTED | The API has no faceless field. Guessing one from thumbnails or audio would be an automated classification that isn't approved |
| N8 | Outlier and viral videos (`youtube_channel_outliers`, `search_viral_videos_small_channels`) | Video Lab sorts recent uploads by lifetime views; no score | POLICY RESTRICTED | Derived metric |
| N9 | RPM and revenue (`get_video_rpm`, `get_geography_revenue`) | none | POLICY RESTRICTED | Not available for other people's channels from permitted data. Any figure would be invented |

| Measure | Numerator | Denominator | Result |
|---|---|---|---|
| Built (PASS of any kind) | 6 | 9 | 67% |
| Browser-checked this audit (cloud) | 5 | 9 | 56% |
| Built, in scope (without the 3 policy items) | 6 | 6 | 100% |
| Live verified on owner's data at this commit | 0 | 9 | 0% |

## B. Newly found in NexLev's catalogue (not in scope; for awareness)

| NexLev capability | Ours | Classification |
|---|---|---|
| Shorts-only niche finder | Video Lab length filter "short" (YouTube's under-4-minutes band, not Shorts) | PARTIAL |
| Daily views and subscribers of any channel (`get_daily_analytics`) | Our own stored snapshots only (channel history) | PARTIAL |
| Shorts vs long-form split | none | NOT IMPLEMENTED |
| Transcripts, subtitles (`get_video_transcript`) | none | POLICY RESTRICTED (captions of others' videos aren't downloadable through the API; scraping is excluded) |
| Comments (`youtube_video_comments`) | none | NOT IMPLEMENTED (commentThreads.list is a permitted API; never built) |
| Monetization check | none | POLICY RESTRICTED (no permitted source) |
| Sponsors and promotions (`get_channel_promotions`) | none | NOT IMPLEMENTED (needs description parsing; would be derived) |
| CMS / MCN networks | none | NOT IMPLEMENTED (no permitted source) |
| Thumbnail generation and editing | none | DEFERRED (Stage 3 production) |
| Similar thumbnails | none | POLICY RESTRICTED (image embeddings = stored derived data) |
| "Watch a video and ask" (AI over video) | none | POLICY RESTRICTED (no downloading) |

## Honest comparison

NexLev sells answers: "this niche earns $X, these faceless channels are outliers". This app sells evidence: "here
are the channels your searches found, with YouTube's own numbers and the date we read them". For a creator choosing
a niche, NexLev's answers are faster and more tempting. Ours are slower but can be checked. The app can't close
that gap without breaking the rules it was built on (no invented revenue, no unapproved derived scores). Don't
market it against NexLev on "finding profitable niches". You'll lose that, and you'd be making claims you can't
support.
