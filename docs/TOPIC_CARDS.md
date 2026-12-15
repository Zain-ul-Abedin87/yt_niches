# Topic cards: specification

**Status (2026-12-14):** design only. **Not built.** This is "Stage B", blocked until all three are complete:
1. Day 1 validation
2. Day 2 validation
3. your review of `docs/POLICY_COMPLIANCE.md`

Building it needs your separate approval.

**Update 2026-12-15:** item 4 below (audience questions) is built on your go-ahead, as a section of each topic page rather than a card: comments containing a question mark, word for word, with the video title, channel name and a link; no author name (data minimisation, a change from item 4's wording). The rest of the card is still design only.

Topic cards replace LLM-generated ideas and titles. The local LLM failed 4 benchmarks (`docs/LOCAL_AI_SETUP.md`), is installed but unused, and is switched off with `YTI_LLM_ENABLED=false`.

## What a card is

A card collects what YouTube's API returned for **one search query that you typed yourself**. It reports facts and where they came from. It does not tell you what to make.

The tool never:
- writes titles, ideas, angles or recommendations
- states causes ("bags fail because…"), trends ("growing", "rising"), demand or "opportunity" judgements
- scores, ranks, tiers or categorizes channels or videos
- computes any derived figure while `YTI_DERIVED_METRICS_APPROVED=false` (below)
- calls the local LLM

## Raw figures vs derived calculations

This follows the decision of 2026-12-14, recorded in `docs/POLICY_COMPLIANCE.md` under "Raw figures vs derived calculations".

| Shown on a card | Not shown until Google's approval is confirmed |
|---|---|
| Raw API fields, each with its fetch time: video `title`, `publishedAt`, `viewCount`, `likeCount` (or "hidden"), `commentCount` (or "comments disabled"); channel `title`, `subscriberCount` (or "hidden"), `videoCount`, `publishedAt`; comment text, `likeCount`, `publishedAt` | Averages, sums and totals, **counts** (including "N videos found"), differences between snapshots, views per day, ratios, medians, scores, ranks, any figure combining two channels |

Raw values are printed exactly as the API returned them; they are not re-scaled or rounded (for example, not "412K"). With derived figures off, the card states: "Derived figures (averages, views per day, ratios) are off pending YouTube approval."

## Card contents

1. **Topic:** the query text exactly as you typed it, plus `regionCode`, `relevanceLanguage`, the `publishedAfter` window if you set one, and the search time.
2. **Signals:** raw figures only (table above). Each line carries its evidence ID.
3. **Supporting competitor videos and channels:** in the order `search.list` returned them, each with a youtube.com link. No re-sorting, no totals.
4. **Audience questions:** comments on those videos whose text contains a literal `?`, shown verbatim with author display name and like count, as returned by `commentThreads.list`. No NLP, sentiment, grouping or AI. When comments are disabled or weren't fetched, the card says so.
5. **Evidence IDs and source references:** every fact links to its source:
   - `S:<queryId>@<fetchedAt>`: the search call
   - `V:<videoId>@<fetchedAt>`: video fields, link `https://www.youtube.com/watch?v=<videoId>`
   - `C:<channelId>@<fetchedAt>`: channel fields, link `https://www.youtube.com/channel/<channelId>`
   - `CM:<commentId>@<fetchedAt>`: comment

   Each reference also names its endpoint (`search.list`, `videos.list`, `channels.list`, `commentThreads.list`).
6. **Limitations:** fixed sentences chosen by rules. All are statements about our own collection, not about YouTube:

   | Rule | Sentence |
   |---|---|
   | always | "Search results are a sample of what YouTube returned for this query, not a measure of all videos on the topic." |
   | derived figures off | "Derived figures (averages, views per day, ratios) are off pending YouTube approval." |
   | every returned video is from one channel | **UNRESOLVED; do not implement.** "All evidence comes from one channel." |
   | fewer than 3 videos returned | **UNRESOLVED; do not implement.** "Very little evidence: fewer than three videos were returned." |
   | no comments containing "?" | "No audience questions found in the fetched comments." |
   | comments disabled on a video | "Comments are disabled on <video>." |
   | newest fetch older than 7 days | "This data is more than 7 days old." |
   | channel subscriber count hidden | "Subscriber count is hidden by the channel." |

   **Unresolved policy question (decision 2026-12-14):** the "one channel" and "fewer than 3" rules count results internally to choose a sentence. No count is displayed, but counting is still a calculation on API Data. **They stay out of Stage B until Google confirms they are compliant** (`docs/POLICY_COMPLIANCE.md`, Google question 8). Until then, the card shows the evidence list itself and the "always" sentence.

## Storage (R-STORE)

- Comment text, titles and descriptions are refreshed or deleted within 30 days.
- Statistics older than 30 days are deleted.
- **Cards are built on request and never stored**, so no derived record is kept.

## Planned implementation (Stage B; NOT started)

Listed so the scope is fixed in advance. Each item needs your approval after the gates:
- `collectors/youtube_client.py`: `search.list` and `commentThreads.list` calls
- `collectors/quota.py`: `commentThreads.list` unit cost
- `models.py` + one migration: `topic_queries`, `search_results`, `comments`
- `services/collection.py`: run saved queries within the 100-a-day search budget; extend 30-day retention to comments and search results
- `analyzers/topic_cards.py`: `build_topic_card()`, deterministic, fixed sentences only
- `schemas.py`, `api/routes.py`: `GET/POST /topics`, `GET /topics/{id}/card`
- `templates/topic_card.html` and a dashboard link
- tests, plus `scripts/validate_topic_cards.py` for a live check of 2 real cards by you

## Acceptance tests (Stage B)

1. Every figure on a card equals a stored raw API value, with matching evidence ID and fetch time.
2. With `YTI_DERIVED_METRICS_APPROVED=false`, no average, sum, count, difference, rate or ratio appears anywhere on the card or in the API response.
3. Card text consists only of the fixed sentence templates and verbatim API strings.
4. Each limitation rule fires on matching test data and not otherwise. The two unresolved rules are absent.
5. Audience questions contain only comments with a literal "?", verbatim.
6. Comments and search results older than 30 days are deleted.
7. No Ollama call is possible: `YTI_LLM_ENABLED=false`, and the card code imports no LLM client.
8. Live: you check 2 real cards against youtube.com by hand.
