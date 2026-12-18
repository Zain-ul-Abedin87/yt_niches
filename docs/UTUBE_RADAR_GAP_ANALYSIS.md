# Stage 2 Milestone A: Utube Radar inventory and gap matrix

Written 17 Dec 2026 for the Stage 2 specification in
docs/NICHE_RADAR_AND_DISCOVERY_EXPANSION.md (sections 2, 3 and 26).

Utube Radar's public pages were read as data only: no code, text, branding or
datasets were copied, and no account, paid page or undocumented API was used.

## 1. Pages read

All pages were read on 17 Dec 2026 with a plain web fetch.

| URL | What it showed |
|---|---|
| https://utuberadar.com | Home: free "Explore niches", paid "Claude editing templates", premium membership, research standards link |
| https://utuberadar.com/niches/ | Niche record cards with search, category filter, sort |
| https://utuberadar.com/niches/technology-breakout-channels/ | One niche record page (table, sections, evidence labels) |
| https://utuberadar.com/templates/ | 11 editing templates, all marked "Demo" |
| https://utuberadar.com/about/ | Research standards and labelling rules |

A web search for independent write-ups about Utube Radar found nothing
reliable, so everything below rests on the five pages above.

## 2. Inventory: confirmed vs inferred

"Confirmed" means the page itself shows it. "Inferred" means we guessed from
what the page shows; treat those rows as unverified.

| Utube Radar feature | Status | Notes |
|---|---|---|
| 16 categories (Health, Fitness, True Crime, History, Celebrity, Automotive, Technology, Finance, Business, Science, Luxury, Documentary, Education, Lifestyle, Entertainment, Plants) | Confirmed | Luxury and Plants are marked "In research" with no records |
| Niche cards: category, research date, title "[Category]: Breakout Channels", channel count, "Updated weekly", View link | Confirmed | All cards dated 2026-11-26 on the day we read them |
| Card claim "N new channels pulling around X monthly views within months of launch" | Confirmed (as their claim) | Monthly views is a derived figure; we can't show it (section 5) |
| Card search box, category filter, Clear filters, sort by editor's order or A–Z | Confirmed | |
| Record page sections 01–07 (introduction, breakout channels, market overview, video examples, competition, evidence, template) | Confirmed | |
| Record table: rank, channel, approx. monthly views, subscribers, videos, median views, first video date, top video | Confirmed | No creation-date, language or country column; sorting by column header only |
| Evidence labels Verified / Estimate / Editorial / Pending with a tally | Confirmed | Technology page tally 5 / 3 / 2 / 0 |
| "Breakout" definition | Not stated | Pages only say channels are "a few months old" |
| How data is collected (API, scraping, manual) | Not stated | About page gives labelling rules, not a method |
| Refresh "weekly" actually runs weekly | Inferred | Every card showed the same date |
| Multilingual or country filters | Not seen | No language or country control on any page read |
| Sub-niches | Not seen | One record per category |
| Templates: Stick Story, Case File, Source Cards, Route Line, Archive Reel, Big Number, Level Climb, Blueprint, Data Pulse, Gallery Light, Caption Punch | Confirmed | Sold once at PKR 1,500 each; membership PKR 6,500 for 4 months (as listed) |
| Template technology | Only "Claude Code" named | No Remotion, React, FFmpeg or other tool named; don't assume one |

## 3. Gap matrix: Utube Radar vs this app

"Have" means it is in the code on claude/phase-a today. "Gap" means Stage 2
must build it. "Blocked" means policy keeps it off.

| Capability | Utube Radar | This app before Stage 2 | Stage 2 action |
|---|---|---|---|
| Browse niches with no keyword | Yes (cards) | No: every page needs a search, a niche or a group | Gap → Milestone B: /niches Explore Niches |
| Configurable categories | No (fixed list) | Niche table exists, no category library | Gap → Milestone B (add, edit, disable, reorder, custom) |
| Sub-niches with seed queries | No | candidate_subniche field on channels only | Gap → Milestone B |
| Research status and last research date per niche | Date only | DiscoveryQuery.last_run_at per query | Gap → Milestone B (rolled up per category) |
| Real channel and video examples per niche | Yes | DiscoveryHit + Channel rows exist | Gap → Milestone B (show from stored hits) |
| Empty niche shows "not researched" | "In research" | n/a | Gap → Milestone B |
| New-channel table with raw stats | Yes | /emerging: subs, views, videos, created, first and latest upload, language, country, found date, labels | Have (more columns than theirs) |
| Date presets 7/14/30/60/90/180/365 + custom | No | Created presets 30/90/365 and custom dates | Gap → Milestone C (add 7/14/60/180, uploads too) |
| Monthly views, median views, "breakout" label | Yes | Off | Blocked: derived metrics need Google approval (derived_metrics_approved=false) |
| Language filter | No | Channel default_language filter on /emerging | Have; Milestone D adds include/exclude and "unknown" |
| Country filter | No | region filter on /emerging | Have; Milestone D checks unknown and mixed |
| International markets | No | /keywords/markets compares search results per region | Have; Milestone D links it from niche pages |
| Niche detail page | Yes | /research one-input page | Implemented (mocked): /niches/{slug} (B) links /niches/{slug}/channels and /niches/{slug}/videos (E) |
| Video window 24h/7/14/30 + custom | No | Video Lab has these windows | Implemented (mocked): niche Video Lab /niches/{slug}/videos, 24h/7d/14d/30d/all/custom, publish date kept apart from the stats date, views labelled lifetime |
| Keyword suggestions with evidence | No | /keywords suggestions, observed vs generated | Implemented (mocked) in Milestone F: /niches/{slug}/ideas merges suggestions across the niche's seeds, each labelled observed or generated |
| Creative references | Template upsell | /creative | Implemented (mocked) in Milestone F: reference channels the niche's searches found, plus its most-viewed stored videos (lifetime views with their date) as titles and thumbnails to study |
| Evidence labels | Verified/Estimate/Editorial/Pending | Per-item evidence on opportunities; no common label set | Gap → Milestone F (one label set) |
| Scheduled refresh | "Updated weekly" | DiscoveryQuery.schedule daily/weekly + daily research command | Implemented (mocked) in Milestone G: /niches/{slug}/refresh shows each search's state, a quota estimate, run history and one schedule for all of the niche's searches; no Task Scheduler entry |
| Quota estimate before a run | Not shown | /quota and per-query search cost | Have; Milestone G shows it per category |
| MCP tools for niches | No | 41 MCP tools incl. research_from_input | Implemented (mocked) in Milestone G: list_niches, explore_niche, get_niche_channels, get_niche_videos, get_niche_ideas, get_niche_refresh_plan (read only) |
| Editing templates and video creation | Yes (paid) | None | Stage 3 roadmap only |

## 4. Algorithms, libraries and licences

No new library is needed for Milestones B–G. Matching keeps RapidFuzz (MIT,
already in requirements) and SQLite FTS5 (public domain). No embeddings, no
model downloads, no paid AI.

## 5. Blocked items and the approval each needs

| Item | Why it's off | What would turn it on |
|---|---|---|
| Monthly views, median views, views per day, growth | Derived metrics from YouTube API data | Google API Services derived-metrics approval, then the owner sets derived_metrics_approved=true |
| "Breakout" or outlier labels and scores | Derived classification and ranking | Same approval |
| Revenue, RPM, audience size, demographics | Not available from the Data API for other channels | Not possible with permitted data |
| Search volume, keyword difficulty, competition | No permitted source | Google Ads Keyword Planner Basic access (owner applies) |
| Stored embeddings or semantic clusters | Owner's 17 Dec decision | Owner's decision plus policy check |
| Auto-detected video language stored per competitor video | May count as a derived classification | Policy check; until then YouTube's own language fields or "unknown" |

## 6. DB, API and UI changes planned

- No migration. Category library goes into the existing app_settings table as
  JSON (key `niche_radar:categories`).
- New pages: /niches (B), /niches/{slug} (E). New POST routes for category
  edits and "research this" (reuses /ui/queries logic).
- Quota: nothing runs on page load. "Research this" saves searches; running
  one shows the search cost first (search.list: 1 call from its own 100-call daily bucket; corrected 18 Dec 2026 against the official quota cost page, which earlier text here gave as 100 units).

## 7. Requirement status (17 Dec 2026)

| Spec section | Status |
|---|---|
| §2 competitor investigation | Implemented (this document) |
| §3 gap matrix | Implemented (this document) |
| §4 Global Niche Radar | Implemented, mocked tests only (Milestone B: /niches and /niches/{slug}); browser steps written, not yet run in a real browser |
| §5 discovery workflow | Partially implemented (existing discovery, relevance, groups) |
| §6 raw-data filters | Implemented, mocked tests (/emerging: presets 7/14/30/60/90/180/365 for created and latest-upload dates, plus custom dates; Milestone C); browser steps written |
| §7 multilingual | Implemented, mocked tests (Milestone D: /emerging channel language include and leave-out lists, "unknown" when YouTube gives none, nothing guessed from titles, regional codes such as es-419, right-to-left label and dir="auto" titles, separate from country); browser steps written |
| §8 international markets | Partially implemented (/keywords/markets) |
| §9 sub-niches | Partially implemented (B: sub-niches with seeds and per-sub-niche status; no clusters stored) |
| §11–§15 niche pages, tables, Video Lab, keywords, creative | §11–§13 implemented (mocked) in Milestone E: channel table (search, subscriber and creation-date ranges, language, sort, 50 per page, hidden vs not collected), niche Video Lab, feedback buttons return to the table; verified on his PC at 6bc5e30 (e2e 237/237). §14–§15 implemented (mocked) in Milestone F at /niches/{slug}/ideas: keywords, content openings compared with his uploads in the chosen group only, creative references; browser steps written, his PC run pending |
| §16 evidence labels | Implemented for niche pages: every keyword, opening and figure on /niches/{slug}/ideas says whether it is observed, generated, compared with his uploads or a raw YouTube value with its date; market-size assessment stays unavailable (no permitted volume source) |
| §17 refresh | Implemented (mocked) in Milestone G: per-niche schedule, freshness, quota estimate before Run, run history, 30-day retention note; Task Scheduler not activated; his PC run pending |
| §18 quota | Implemented (mocked): reviewed in docs/STAGE2_RELEASE_READINESS.md section 4; per-niche estimate before Run (G); search cost wording corrected to 1 call from the 100-a-day search bucket |
| §19 AI cost | Implemented earlier (unchanged) |
| §21 MCP and skill | Implemented (mocked) in Milestone G: six read tools and the skill updated; no tool runs a search |
| §22 policy items | Blocked items listed in section 5 |
| §23 tests | Mocked and synthetic only so far; live validation needs the owner's quota approval |
| §24 production | Future development (Stage 3); roadmap in docs/STAGE3_PRODUCTION_ROADMAP.md |
