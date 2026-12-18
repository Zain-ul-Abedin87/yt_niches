# vidIQ parity, 18 Dec 2026

## Evidence and its limits

- vidiq.com, support.vidiq.com and the Chrome Web Store listing were **not reachable** (network allowlist).
- Used instead: vidIQ's own MCP catalogue in this session (tool names and vendor descriptions, for example
  `vidiq_keyword_research`, `vidiq_outliers`, `vidiq_view_forecast`, `vidiq_score_title`). Vendor-published.
  **Not tested**: no tool was called. Calls need a vidIQ account, and several spend credits.
- vidIQ's figures (keyword search volume, competition score, view forecasts, earnings) are vidIQ's own estimates.
  Their method and accuracy are **externally unverified**.
- There was no vidIQ list in the original scope. Everything here is a comparison against a competitor's catalogue,
  kept apart from the agreed requirements.

## Capability comparison (24 vidIQ capability groups)

| # | vidIQ capability | Ours | Status |
|---|---|---|---|
| V1 | YouTube search (`vidiq_youtube_search`) | Saved searches run through the official API | PASS (cloud browser; run mocked) |
| V2 | Keyword research with search volume and competition (`vidiq_keyword_research`) | Observed and generated keywords, no volume | PARTIAL: volume POLICY RESTRICTED (no permitted source; Keyword Planner access is the owner's step) |
| V3 | Outlier videos (`vidiq_outliers`) | Lifetime-views sort, no score | POLICY RESTRICTED |
| V4 | Trending videos and categories | /trends from stored data only | PARTIAL |
| V5 | Similar channels | /competitors | PASS (cloud browser) |
| V6 | Competitor watchlist (`vidiq_list_competitors`) | Competitor classification | PASS (cloud browser) |
| V7 | Channel and video stats (public) | Channel profile, history, Video Lab | PASS (cloud browser) |
| V8 | Own-channel analytics | /audience, own_analytics (off by default) | PASS (mocked only) |
| V9 | Channel audit (`vidiq_youtube_channel_audit`) | /topics/gaps compares own uploads with the niche | PARTIAL |
| V10 | Video idea generation | /niches/{slug}/ideas, /opportunities | PASS (cloud browser) |
| V11 | Title generation | Rules titles; AI assistant (Claude API, budgeted) | PARTIAL (AI path mocked only) |
| V12 | Title score, thumbnail score | none | NOT IMPLEMENTED: no evidence base, and a score would be unsupported |
| V13 | View forecast | none | POLICY RESTRICTED (unsupported prediction) |
| V14 | Earnings estimate | none | POLICY RESTRICTED (unsupported revenue estimate) |
| V15 | Comment insights | none | NOT IMPLEMENTED |
| V16 | Transcripts | none | POLICY RESTRICTED (no downloading) |
| V17 | Sponsorship search | none | NOT IMPLEMENTED |
| V18 | Chapters | none | DEFERRED (production) |
| V19 | Update video metadata and thumbnail on YouTube | none | DEFERRED (would need write OAuth; out of scope) |
| V20 | A/B test reads | none | DEFERRED |
| V21 | Thumbnail generation | none | DEFERRED (Stage 3) |
| V22 | Voiceover, music, video generation, editing | none | DEFERRED (Stage 3) |
| V23 | Publishing to social networks | none | DEFERRED (out of scope) |
| V24 | AI coach chat | AI Research Assistant (rules free; Claude API budgeted) | PARTIAL (AI path mocked only) |

| Measure | Numerator | Denominator | Result |
|---|---|---|---|
| Full PASS, all 24 | 6 | 24 | 25% |
| Weighted (PARTIAL at half), all 24 | 6 + 5×0.5 = 8.5 | 24 | 35% |
| Weighted, research capabilities only (V1-V17, without the 4 policy items V3, V13, V14, V16) | 6 + 4×0.5 = 8 | 13 | 62% |
| Live verified on owner's data | 0 | 24 | 0% |

## Honest comparison

vidIQ is a creator's daily tool: keywords with volume, scores, forecasts, then make and publish. This app is a
research notebook for one owner's two niche groups. Against vidIQ it covers research and competitor tracking reasonably.
It has no volume, no scores and no production tools, and four of those gaps are rules, not missing work. Don't
let testers compare it with vidIQ. They'll judge it on the missing scores. Frame it as "evidence you can check".
