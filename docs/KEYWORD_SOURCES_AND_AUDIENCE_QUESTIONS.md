# Keyword sources and audience questions: policy review

**Checked:** 2026-12-14, on the official pages linked below (each read that day; "last updated" dates are the pages' own). This is a review document, not legal advice. Quotes are short extracts; check the live page before relying on exact wording.

**Result in one line:** no keyword-volume source can go into this tool today without either breaking a provider's rules or an approval you don't have yet, so none does. Audience questions are buildable under a literal "?" filter, but that's your call (below).

## Part 1: keyword research sources

### What the tool shows today (official, from YouTube)
`search.list` results only: which videos and channels YouTube returned for your words, when, and in what order. No search volume. YouTube's Data API has no search-volume field, and the tool doesn't estimate one. The Keyword Research page says so at the top.

### Google Ads API keyword ideas (Keyword Planner)
Not usable for this tool.
- Explorer access, the level a new project gets, "restricts" `KeywordPlanIdeaService` and `KeywordPlanService`; using them needs Basic or Standard access, and Basic needs brand verification of the Google Cloud project. ([access levels](https://developers.google.com/google-ads/api/docs/api-policy/access-levels), updated 2026-12-02)
- The permissible use for those services is "only used by tools requiring suggestions to help facilitate the creation and management of Google Ads campaigns." (same page)
- Required Minimum Functionality: a client offering "any functionality related to KeywordPlanIdeaService or KeywordPlanService … must fully implement the required Creation Functionality, Management Functionality and Reporting Functionality." ([RMF](https://developers.google.com/google-ads/api/docs/api-policy/rmf), updated 2026-12-02)
- The volumes are Google Search volumes: the network setting is `GOOGLE_SEARCH` or `GOOGLE_SEARCH_AND_PARTNERS`, not YouTube. ([generate keyword ideas](https://developers.google.com/google-ads/api/docs/keyword-planning/generate-keyword-ideas), updated 2026-12-02)

A research-only tool doesn't fit that permissible use. You can still open Keyword Planner yourself in your Google Ads account; nothing from it goes into this tool.

### Google Trends API
Possible later, only if Google accepts you.
- "Google Trends API Alpha … Get early access": Google says it is "prioritizing developers that know what they want to do, that can start doing it soon, and that are willing to provide feedback." ([Trends API](https://developers.google.com/search/apis/trends))
- The docs are open only to the email address that was invited. ([access help](https://developers.google.com/search/apis/trends/help/cant-access-docs), updated 2025-12-10)
- **Not verified:** whether it covers YouTube Search (the public pages don't say; the docs are gated) and its API-specific terms.

Applying is your decision (it's your Google account). If accepted, its figures would go in a separate, labelled "Google Trends, not YouTube" section, never mixed into YouTube results (see the YouTube rules below).

### vidIQ
Usable in our Claude chat for your own research, at a credit cost; not stored in this tool.
- vidIQ has no general public data API; it offers an MCP server, and "Every vidIQ tool your AI uses is charged to your vidIQ credit balance." ([vidIQ MCP](https://support.vidiq.com/en/articles/15082430-vidiq-mcp))
- Its search volume is an estimate: "vidIQ estimates the monthly searches on that keyword on YouTube", over a 30-day rolling period. ([keyword research](https://support.vidiq.com/en/articles/9421214-keywords-research), dated 2026-08-28)
- Terms ([vidiq.com/terms](https://vidiq.com/terms/), effective 2026-10-19): Materials may not be used "to incorporate the Materials in any data base or other compilation", and item (l) bars systematically retrieving data "to create or compile … a collection, compilation, database, or directory without written permission". The MCP carve-out says "Clauses (l), (q), and (y) above, and the data-extraction restriction in the Intellectual Property section, do not apply to your use of the vidIQ MCP server or other programmatic interfaces vidIQ provides, when used as documented." Whether that carve-out also covers the separate "incorporate the Materials in any data base" wording is **not clear** from the text.

So vidIQ figures are not written into this tool's database. When you want them, I can pull them in chat (only with your yes on the credits) and label them "vidIQ estimate".

### YouTube's rules that apply to any outside source
From the [Developer Policies](https://developers.google.com/youtube/terms/developer-policies) (updated 2026-11-06):
- III.E.4.h: when a client displays "information, data or metrics not based on API Data alongside API Data", it "must include a clear and prominent disclosure there that such information, data and metrics are not from YouTube and are part of your own product."
- III.C.5: a client "must not merge or intermix results from sources other than YouTube and present them as YouTube search results."

These are why any future outside figure would sit in its own labelled section.

## Part 2: audience questions from comments

### What the official pages allow
- `commentThreads.list` costs 1 unit per call, 1 to 100 results per page. ([quota costs](https://developers.google.com/youtube/data/determine_quota_cost), [reference](https://developers.google.com/youtube/v3/docs/commentThreads/list))
- Comments disabled: error 403 `commentsDisabled`. ([errors](https://developers.google.com/youtube/v3/docs/errors))
- Storage: Non-Authorized Data (everything fetched with an API key) may be stored "not longer than 30 calendar days" (III.E.4.d). Comment text is deleted on the same schedule as titles.
- Display ([Required Minimum Functionality](https://developers.google.com/youtube/terms/required-minimum-functionality), updated 2026-12-03): show the comment's full text, or truncate it "and provide a way for the viewer to easily access the full text"; show the uploading channel's name and the video title; show a "held for review" style status if that's requested. No author name or avatar is required in this section.
- Analysis: the [derived-metrics amendment](https://developers.google.com/youtube/terms/derived-metrics-policy) (updated 2026-09-14) lists "Using Natural Language Processing (NLP) on comments fetched via the Data API" as acceptable **only** "subject to your acceptance of the amendment". Without it, III.E.4.h's ban on "new or derived data or metrics" applies.

### What that means for the planned feature
The design in `TOPIC_CARDS.md` is: fetch top-level comments on a topic's result videos, keep those whose text contains a literal "?", show each one verbatim with the channel name, video title and a link to the video, delete after 30 days. No counting, grouping, ranking, sentiment or AI.

- Fetching, storing for 30 days and displaying: **allowed** by the pages above.
- The literal "?" filter: **my reading is allowed**. It selects which raw comments to show and creates no figure or label. Google hasn't answered this directly (open question 6 in `POLICY_COMPLIANCE.md`), so it stays "unclear but low risk".
- Anything beyond that (grouping questions by subject, counting them, sentiment, AI summaries): **needs the amendment**, so not built.

Cost: one search's top 10 videos at 100 comments each is 10 units a run, out of 10,000 a day.

### Decision needed from you
Your master spec keeps Stage B features (this one included) until Day 1, Day 2 and your policy review. The review is above. Two options:
1. **Build it now** with the literal "?" filter only, as described, accepting the "unclear but low risk" reading.
2. **Wait** until Day 1 and Day 2 are done, or until Google answers question 6.

Nothing in this part is built until you choose.

**Decision (2026-12-15):** you said to start, so option 1 is built: `backend/app/services/audience.py`, the "Audience questions" section of each topic page. Turn it off with `YTI_AUDIENCE_QUESTIONS_ENABLED=false` if Google answers question 6 with a no. Two choices made while building it: author names aren't stored (they add nothing to the research, so data minimisation wins), and the filter also matches the full-width, Arabic/Urdu and inverted question marks (？ ؟ ¿), still a literal character match. A "?" inside a link counts too; that's the cost of keeping the filter literal.
