# Development tracker (from 17 Dec 2026)

This file keeps the owner's current scope in the repository so it survives
long sessions. Status words: Done (verified on the owner's PC), Done here
(tests pass in the build container, not yet run on the owner's PC), In
progress, Pending, Blocked, Deferred.

## Stage 1: finish the original master prompt

| Item | What | Status |
|---|---|---|
| F5 | Relevance check: Juliano Peretti labelled off topic, Jack toy gun passes. Fix with evidence, add tests. No label change in the owner's database without his approval. | Implemented (aa27a14), verified here 857 passed on 3.12/3.13; his PC check pending. Juliano = unsure (never auto-labelled, his existing label kept), Jack toy gun = off topic. |
| F10 | Unanswered-question matching is a crude word match. Improve it, add regression tests. | Implemented, verified here 866 passed on 3.12/3.13; his PC check pending. Titles + tags, word endings, one-letter typos, filler words dropped, no-topic-word questions never listed as unmatched. Still a word match. |
| F8 | Titles in rules mode are templates. Make them useful and based on evidence, without paid Claude. | Implemented: rules titles now come first from your recorded audience problems, saved searches your uploads don't match, and wording 2+ other channels use (keyword suggestions engine); each title shows "Based on: ..."; templates only fill the rest and are marked. 6 new tests (all fail on the old code). 872 passed, 3 skipped on 3.12 and 3.13 here; his PC check pending. |
| F6 | The "amzaon" saved search (typo) still brings unrelated results. This is the owner's step: fix the spelling or turn it off. The app will not change his saved search. | Owner step, unchanged: not confirmed fixed on his PC. The app matches "amzaon" to "amazon" in research (text_match.near_word) but never edits a saved search. |
| F9 | Dashboard runs 93 SQL statements per load. Constant, not slow. Left by choice. | Confirmed 2026-12-17: 94 statements for one load of / on test data (in-process measurement). The count does not change between loads; how it changes with a much larger database was not measured. Not slow on test data; left by choice. |
| Repos | 3 of 18 reference repos not yet reviewed: NesDevr, cartcodes, uphillbill. Try access; if blocked, record repo, method tried, blocker, what would resolve it. | Done 2026-12-17: GitHub API refused (403, no GitHub access in this session), so all 3 were read by anonymous shallow git clone. NesDevr: no licence, reference only. cartcodes: MIT but yt-dlp scraping, blocked by policy. uphillbill: AGPL-3.0 + yt-dlp + embeddings, blocked. No code copied; details in docs/DISCOVERY_ENGINE_AUDIT_2026-12-17.md. |
| Re-audit | Re-check every master prompt requirement: missing, partial, blocked, unverified. Fix the policy-compliant gaps. | Done 2026-12-17. Built: saved filters on Discover Channels (was missing; save, reopen, delete; 4 tests; e2e steps added, not yet run in a real browser). Already built: Next-Level Ideas, /start onboarding, keyword suggestions, feedback buttons. Partial: daily research has no per-item evidence links yet; filters not yet tried on his real data. Blocked by policy or his approval: growth/outlier/breakout scores, stored embeddings, multi-user (restricted read-only demo only), live quota runs, ngrok, Task Scheduler. 876 passed, 3 skipped on 3.12 and 3.13 here. |

Rules for every milestone: full suite on Python 3.12 and 3.13; browser E2E
steps for new pages; commit and push to claude/phase-a; staged Windows
commands; report implemented, verified, partial, pending, blocked and
deferred separately. Mocked tests and page loads are never proof of research
quality or live API validation.

## Stage 2: Utube Radar research expansion (implement in this cycle)

Owner's covering note, 17 Dec 2026 23:46 PKT (his words, summarised):

- Start Stage 2 automatically once the Stage 1 findings are completed and
  tested. Approval is already given for all policy-compliant research
  features in this scope.
- Implement now: niche discovery, automatic channel discovery, breakout
  channel exploration, multilingual research, international markets,
  sub-niches, detailed niche intelligence pages.
- Breakout exploration uses permitted raw-data filters only.
- Restricted derived metrics, stored embeddings and unapproved automated
  classifications stay off until Google approval.
- Reuse the existing architecture; no duplicate functionality.
- Do not stop at a roadmap: implement, test, commit and push.
- Restrictions on production data, paid AI calls, live API quota, ngrok and
  Task Scheduler stay unchanged.

Feature list from his earlier message (18:45 UTC): zero-input niche
discovery; ready-to-explore niche collections; Global Niche Radar; automatic,
recently created and recently active channel discovery; breakout exploration
(raw-data filters); configurable niche and sub-niche exploration;
multilingual and international discovery with language and country filters;
cross-language keyword research; niche intelligence pages with channel and
video tables; evidence and freshness indicators; quota-efficient automatic
refresh; integration with Research Groups, Video Lab, Next-Level Ideas,
Keyword Suggestions, Content Opportunities, feedback and saved research.
Reference: the public pages at utuberadar.com/niches/ (read as data only).

**Full Stage 2 specification:** Part 1 received 17 Dec 2026 23:49 PKT and saved
word for word in docs/NICHE_RADAR_AND_DISCOVERY_EXPANSION.md (sections 1 to 10:
competitor investigation, gap matrix, Global Niche Radar, automatic channel
discovery, new and breakout channel exploration with raw-data filters,
multilingual and international discovery, market exploration, sub-niches,
Part 1 acceptance criteria). Part 2 (sections 11 to 27: niche pages, channel
tables, Video Lab, keywords, creative refs, evidence labels, refresh, quota, AI
cost, UX, MCP, policy, tests, production notes, milestones A to I, tracker
rules) received 18 Dec 2026 00:36 PKT and saved word for word in the same file
(a1e8790).

### Stage 2 milestone status

Statuses follow §26: Implemented, Independently verified, Partial, Pending,
Blocked, Deferred, Future. "Implemented" here means built with mocked tests
passing on 3.12 and 3.13 in the build environment; it becomes "Independently
verified" only after the owner's own pytest and browser run.

| Milestone | Status | Evidence |
|---|---|---|
| A gap analysis | Implemented | docs/UTUBE_RADAR_GAP_ANALYSIS.md (public pages read 17 Dec 2026) |
| B Niche Radar (/niches, categories, sub-niches, detail page) | Independently verified on his PC at 6bc5e30 (pytest 907 passed; browser e2e 237/237, report data\e2e\20261218-055319) | backend/app/services/niche_radar.py, test_niche_radar.py (12 tests), e2e step "explore niches" |
| C discovery presets | Independently verified on his PC at 6bc5e30 (pytest 907 passed; browser e2e 237/237, report data\e2e\20261218-055319) | /emerging created and upload presets 7/14/30/60/90/180/365, test_discovery_presets.py (5 tests) |
| D multilingual include/exclude, unknown, RTL | Independently verified on his PC at 6bc5e30 (pytest 907 passed; browser e2e 237/237, report data\e2e\20261218-055319) | languages.py, /emerging channel_language and exclude_language, language badge, test_languages.py (6 tests: en/es/de/ar/unknown, Unicode, RTL) |
| E niche pages, channel tables, Video Lab per niche | Independently verified on his PC at 6bc5e30 (pytest 907 passed; browser e2e 237/237, report data\e2e\20261218-055319) | services/niche_tables.py, /niches/{slug}/channels, /niches/{slug}/videos, tests/test_niche_tables.py (5). His PC e131c49: pytest 907 passed; e2e 235 passed, 2 failed (Video Lab phone width 13px sideways; a thumbnail address built from the video id contacted i.ytimg.com). Both fixed in 6bc5e30 (no built thumbnail address; phone form fields capped to screen width, shorter sort labels) and passed in his re-run. No YouTube call, no migration. |
| F keywords, opportunities, creative, evidence labels | Independently verified on his PC at e74d996 (pytest 938 passed; browser e2e 242/242, report data\e2e\20261218-073215); also 921 passed and e2e 239/239 at 13d34aa | services/niche_ideas.py, /niches/{slug}/ideas (linked from the niche page and its Video Lab), tests/test_niche_ideas.py (14), e2e step "niche ideas" (desktop and phone). Reuses keyword_suggestions.suggest per seed (first 8 seeds), topics.own_uploads_matching/related inside the chosen research group only, niche_tables for counts and lifetime views. Every keyword is labelled observed or generated; openings say "no match in your uploads", never "uncovered" or "trending"; packaging shows lifetime views with the date YouTube reported them. No volume, difficulty, CPC, RPM, viral or outlier figure. No YouTube or AI call, no migration. |
| G refresh (no Task Scheduler), quota estimates, MCP | Independently verified on his PC at e74d996 (pytest 938 passed; browser e2e 242/242, report data\e2e\20261218-073215); also 933 passed at c97fb8b | services/niche_refresh.py, /niches/{slug}/refresh (linked from the niche page): each saved search's state (never run, can run now, due by schedule, ran in the last 20 h, turned off), last run, next due and results of its last run; an upper-bound quota estimate from the configured unit costs against what is left today (Pacific day); bulk schedule (manual/daily/weekly, no quota); run history from the discovery job record; retention note (30 days). Run button refuses when nothing is runnable, when the estimate does not fit, or when the confirmation box is not ticked, then runs only the listed searches through run_discovery (20 h repeat guard kept). No Windows Task Scheduler entry is created: daily/weekly searches run only through the existing daily job. MCP read tools list_niches, explore_niche, get_niche_channels, get_niche_videos, get_niche_ideas, get_niche_refresh_plan (none runs a search; get_niche_research kept for one phrase); skill youtube-niche-research-expert updated. Tests: tests/test_niche_refresh.py (10), 2 in test_mcp_server.py; full suite 930 passed, 3 skipped on Python 3.12 and 3.13 (cloud, mocked); e2e step "niche refresh" (desktop and phone; never presses Run, puts the schedule back). No live quota, no migration. |
| H regression and release audit | Independently verified on his PC at e74d996 (pytest 938 passed; browser e2e 242/242, report data\e2e\20261218-073215); cloud 935 passed, 3 skipped on 3.12 and 3.13 | docs/STAGE2_RELEASE_READINESS.md (milestone status, §18 quota review, Milestone I live validation plan awaiting his approval); tests/test_stage2_regression.py (5: every niche page in both groups, no API call on page load, owned channels never shown, German/Arabic round-trip, misspelled seed kept as typed, not-researched niche, no invented-metric words). Defect fixed: seven places said a search costs 100 quota units; the official quota page says 1 call from a separate 100-a-day bucket, which the quota tracker already counted. |
| I live validation | Partial: LIVE run on his PC 18 Dec 07:43 PKT (job 8 succeeded, 6 searches, 0 errors, 150 hits, 142 videos, 113 new channels; quota search +6 to 7/100, other +6 to 17/9000; backup yti-20261218-074316.db). Then on his PC at 47e7c8c (09:48 PKT): pytest 945 passed, e2e 242/242 (report data\e2e\20261218-094429); link-query linked #4-#6 to Technology and #7-#9 to Firearms and survival, each reported its category; list-queries confirmed nothing else changed; no quota. 09:52 PKT in his browser: both niche main pages show their own stored results only; one defect (search-hit titles showed "&amp;"), fixed in 17f1163, 945 passed on 3.12/3.13; his PC at 17f1163 (10:18 PKT): pytest 948 passed, e2e 242/242 (report data\e2e\20261218-101447); browser recheck of the firearms title and the sub-pages pending | Live run showed saved searches without a niche never reach an Explore Niches category; fixed with `link-query` (backend/tests/test_link_query.py, mocked). His browser check showed search.list titles stored HTML-escaped; fixed with a decoding column type (backend/tests/test_search_snippet_titles.py, mocked). Details in docs/STAGE2_RELEASE_READINESS.md, Milestone I results |

Milestone B notes: categories live in app_settings (key
niche_radar:categories), so no migration. The 23 suggested categories are
editorial starting points. Cards show only stored rows: saved searches, their
results and the newest stored channel statistics; nothing is fetched on page
load. "Save search" stores a manual search and runs nothing (running it costs
1 of the 100 daily searches in your YouTube quota; corrected 18 Dec 2026). Owned, ignored and
not-relevant channels are left out; research groups stay apart. Languages
come from YouTube's defaultLanguage or read "unknown".

Owner's PC on fef553f (18 Dec 2026 00:47 PKT): pytest 879 passed; browser
suite 214 of 215. The one failure ("a saved filter can be deleted after the
confirm dialog") was the test step: it read the page before the confirm
button's page load finished. The step now waits for that page load and says
so when no delete button is found. Needs his next browser run to confirm.

Working notes for Stage 2:
- Live discovery runs use YouTube quota: build and test on demo or fake data;
  ask the owner before any live run, with the quota estimate.
- Storing an automatically detected language for competitor videos may count
  as a derived classification. Check the policy before persisting it; until
  then show YouTube's own language fields (defaultLanguage,
  defaultAudioLanguage) and "unknown".

## Stage 3: future development only (roadmap, not built now)

Plan: docs/STAGE3_PRODUCTION_ROADMAP.md (documentation only).

Template Studio, editing templates, Claude skills and scene libraries, Video
Creation Studio, long-form automation, multilingual production, automated
editing, rendering and QA.
