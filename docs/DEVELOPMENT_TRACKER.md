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
| I live validation | Partial: LIVE run on his PC 18 Dec 07:43 PKT (job 8 succeeded, 6 searches, 0 errors, 150 hits, 142 videos, 113 new channels; quota search +6 to 7/100, other +6 to 17/9000; backup yti-20261218-074316.db). Then on his PC at 47e7c8c (09:48 PKT): pytest 945 passed, e2e 242/242 (report data\e2e\20261218-094429); link-query linked #4-#6 to Technology and #7-#9 to Firearms and survival, each reported its category; list-queries confirmed nothing else changed; no quota. 09:52 PKT in his browser: both niche main pages show their own stored results only; one defect (search-hit titles showed "&amp;"), fixed in 17f1163, 945 passed on 3.12/3.13; his PC at 17f1163 (10:18 PKT): pytest 948 passed, e2e 242/242 (report data\e2e\20261218-101447); browser recheck of the firearms title and the sub-pages pending. 18 Dec ~11:30 PKT an independent browser audit of the 8 sub-pages (his request, ChatGPT) reported F11-F15; all five checked against the source and fixed in the Milestone I audit commit (see docs/STAGE2_RELEASE_READINESS.md, Milestone I audit F11-F15); his PC run and browser recheck on that commit pending. **Milestone I stays open.** | Live run showed saved searches without a niche never reach an Explore Niches category; fixed with `link-query` (backend/tests/test_link_query.py, mocked). His browser check showed search.list titles stored HTML-escaped; fixed with a decoding column type (backend/tests/test_search_snippet_titles.py, mocked). Details in docs/STAGE2_RELEASE_READINESS.md, Milestone I results |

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

## Final reconciliation against the master prompts (18 Dec 2026, 11:00 PKT)

Requested by the owner 18 Dec 2026 10:33 PKT. Checked against
docs/MASTER_EXECUTION_PROMPT_2026-12-16.md (phases 0 to 14),
docs/MASTER_EXECUTION_PROMPT_2026-12-16b.md, the 17 Dec 13:51 "final product
execution" prompt (audit section 13), and the Stage 2 spec
(docs/NICHE_RADAR_AND_DISCOVERY_EXPANSION.md). Latest code commit 17f1163;
his PC on 17f1163: pytest 948 passed, browser suite 242/242
(data\e2e\20261218-101447).

The project is **not complete**. Passing tests prove the code does what the
tests check on fake data; they do not prove research quality on his data.

### How the five columns are judged

- **Built:** code exists on claude/phase-a.
- **Auto tests:** covered by the pytest suite, which passed on his PC at
  17f1163 (948). All of it uses fakes; none of it is live evidence.
- **Real browser:** Playwright Chromium on his PC (242 steps, demo
  database), or pages he opened himself on his own data (marked "his data").
- **Live API:** a real YouTube call on his PC, with the run named.
- **Ready:** "owner, local" means fit for his own daily use on his laptop.
  Nothing is ready for testers or public use until the deployment plan below
  is done. Nothing is a multi-user product.

### Requirement status

| Requirement (source) | Built | Auto tests | Real browser | Live API | Ready | Why open / what closes it |
|---|---|---|---|---|---|---|
| Own channels never competitors, groups kept apart (P1, 16b G) | yes | yes | demo | yes: DailyRun 055fc2a, Milestone I (none of his 3 found as competitors) | owner, local | — |
| YouTube collection, quota tracking (P1, P9) | yes | yes | — | yes: Day 1 check, DailyRun, Milestone I (search 7/100, other 17/9000) | owner, local | — |
| Niche Radar: categories, sub-niches, niche page (P2.1, spec A-B) | yes | yes | demo + his data (both main pages, 09:52 PKT) | yes: Milestone I, 6 searches | owner, local after Milestone I closes | His recheck of the firearms title and 8 sub-pages |
| Niche channel tables, niche Video Lab (spec E) | yes; F15 added 60/90/180/365-day ranges, country, view and video-count ranges, minutes and a length filter | yes (test_milestone_i_audit.py) | demo | data from Milestone I | pending | Same recheck (Channels, Videos pages). Limits: the API can't say which videos are Shorts (filter is by length only); stored search results last 30 days, so a 365-day range only shows older videos a recent search found |
| Niche ideas page: observed/generated keywords, openings, packaging (spec F) | yes; F11 fixed (it ignored the niche's linked searches and channels found by search), F12 fixed (related searches now count for their sub-niche, labelled as related) | yes (test_milestone_i_audit.py, live-shaped fixture) | demo | built from stored data only | pending | Same recheck (Ideas page); quality on his data not yet judged |
| Niche refresh page, quota estimate, MCP niche tools (spec G) | yes; F14 fixed (per-niche counts beside labelled whole-run totals) | yes | demo | his runs were CLI, not the page's Run button | pending | Same recheck (Refresh page); one confirmed Run from the page later, with his yes and a quota estimate |
| Emerging and small channels, date presets, languages incl. RTL (P2.2, spec C-D) | yes | yes | demo | yes: Day 1/2, Milestone I (incl. German DE/de search) | owner, local | Off-topic hits still appear until the relevance check runs (F5/F7) |
| Fast-growing channels, growth, outlier, breakout scores (P2.3) | refused by design | yes (refusal tested) | — | — | blocked | Google derived-metrics approval; application prepared, his to submit |
| Niche opportunity research, research workflow (P2.4, P6) | yes | yes | demo | not on his data | no | Run one research workflow on his data and look at it |
| Competitor management, tracking, compare 2-5 (P3) | yes | yes | demo | tracking yes (DailyRun); compare not on his data | partly | Open Compare on his data once |
| Keyword results per market, suggestions (P4.1) | yes | yes | demo | yes: Day 1 check, Milestone I | owner, local | — |
| Search volume, difficulty, CPC (P4.1) | no, by design | refusal tested | — | — | blocked | Google Ads API Basic access (his application) |
| Trending topics / Google Trends data (P4.2) | manual readings only | yes | demo | — | blocked | Trends API alpha (his application). App never says "trending" |
| Markets and languages (P4.3) | yes | yes | demo | yes: US/en and DE/de | owner, local | Other markets not run live |
| Provider registry and status (P4.4) | yes | yes | demo | `providers` command on his PC | owner, local | — |
| Audience problems (owner notes), comment questions (P5) | yes; comments off | yes | demo | no | no | Comment questions wait on Google question 6; problems need his entries |
| Content gaps, unanswered questions (P6, F10) | yes | yes | demo | not on his data | no | Still a word match by design (no embeddings); look on his data |
| Opportunity engine, supported vs hypothesis, bugs A-C (16b) | yes | yes (bugs A-C regression tests) | demo | not on his data | no | Same look on his data |
| Research expert brief + 7 titles, rules mode (P7, F8) | yes | yes | demo | rules mode needs no API; not judged on his data | no | He reads one rules brief from his data and judges the titles |
| Claude briefs (P7) | yes, spend-capped | yes (fake provider) | — | one $0.014056 smoke call (4e3fdab) | no | His yes for daily use; he matches the cost on the Console |
| AI budget alerts, Opus locked (audit F3, F4) | yes (3fe32e7, 6e855e2) | yes | — | — | owner, local | — |
| MCP server (48 tools incl. 6 niche tools) and skill (P7.1) | yes | yes (incl. real subprocess) | — | — | no | Not tried in his own Claude Code yet |
| One-input research, Video Lab, Next-Level Ideas (13:51 §2, §5) | yes (6e855e2) | yes | demo | not on his data | no | Guided onboarding that detects his niches and asks him to confirm is only partly there (one input, no confirm step) |
| Own-channel analytics (P8) | yes, off | yes | — | — | blocked | His Google sign-in per channel, his separate yes |
| Daily automation with retries, daily report with per-item links (P9) | yes | yes | — | manual run 17 Dec on 055fc2a (retries not exercised) | owner, local (manual) | Task Scheduler not registered: his separate yes |
| Dashboard pages, phone width, dark mode (P10) | yes | yes | 242/242 demo on his PC | — | owner, local | Shorts vs long-form filter: only a length filter (no reliable API field) |
| Saved filters (13:51 §4) | yes | yes | demo (delete step fixed after fef553f run) | — | owner, local | Not tried on his data |
| Security: keys server-side, log redaction, DPAPI tokens, ownership lock (P11) | yes | yes | — | — | owner, local | Independent security review before any tunnel |
| Google application, public privacy page (P11) | prepared | — | — | — | blocked | His to fill, publish and submit |
| Backup, restore test, migration with backup (P12) | yes | yes | — | yes: 16 Dec migration + restore PASS; backups 17 and 18 Dec | owner, local | — |
| Export / import v3 (P12) | yes | yes | — | not on his PC | no | One export and dry-run import on his PC |
| Tester mode, read-only demo, ngrok (13:51 §10-11) | yes | yes | — | — | no | Deployment plan below; his yes for the tunnel |
| Multi-user accounts (13:51 §10) | no | — | — | — | on hold | His decision; app is single-owner |
| Local LLM (P7) | yes, off | yes | — | failed 0/33 benchmark | off | Stays off |

Acceptance scenarios (phase 13): A independent niche, B firearms, C technology:
live data collected (Milestone I), browser look on his data half done. D own
analytics: blocked on his sign-in. E daily automation: manual run passed,
scheduler not registered. F recovery: restore test passed 16 Dec. G security:
tests only. H browser and MCP: browser yes (demo), MCP in his Claude Code no.

### Stage 1 findings: exact status

| Item | Code | Tests on his PC | Checked on his data | Status |
|---|---|---|---|---|
| F5 relevance (Juliano unsure, Jack toy gun off topic) | aa27a14 | yes (948 at 17f1163) | no: needs a read-only `relevance-check` (no `--apply`) on his PC | Built and tested; real-data check pending |
| F6 "amzaon" saved search | app never edits his search | — | no | His step, open |
| F8 rules-mode titles from evidence | 3d42864 | yes | no: needs one rules brief on his data | Built and tested; quality not yet judged |
| F9 dashboard SQL count (94) | none, by choice | — | — | Closed by choice; only measured on test data |
| F10 unanswered-question matching | c501865 | yes | no | Built and tested; still a word match by design |

### Reference repositories (3 remaining)

NesDevr/youtube-content-analyzer, cartcodes/youtube-researcher-skill and
uphillbill/YTtools were read on 17 Dec by anonymous shallow git clone (the
GitHub API refused this session): licence, data sources, architecture and
features checked; no code copied. Result in
docs/DISCOVERY_ENGINE_AUDIT_2026-12-17.md: NesDevr has no licence (reference
only); cartcodes is MIT but every data path uses yt-dlp scraping (blocked by
policy); uphillbill is AGPL-3.0 with yt-dlp and stored embeddings (blocked).
This was a licence, policy and design review, not a line-by-line code audit;
a deeper read would not change any decision, because none of the three can be
used.

### Remaining work, why, and order

1. **Close Milestone I** (waits on him): pull the F11-F15 fixes, restart the
   dashboard, run pytest and e2e, then recheck the 8 sub-pages of both niches
   (Ideas shows its searches and keywords, sub-niches researched, Refresh shows
   per-niche counts, title "Unboxing & Test", new filters). Read-only.
2. **Read-only checks on his data** (no quota, no DB write): `relevance-check`
   without `--apply` (F5), one rules brief (F8), Compare, research workflow,
   gaps (F10), export plus dry-run import. Each closes a "not on his data" row.
3. **His own steps:** fix or turn off "amzaon" (F6); match $0.014056 on the
   Anthropic Console; try the MCP server in his Claude Code.
4. **Separate approvals, one at a time:** Task Scheduler registration; Claude
   for daily use; own-analytics sign-in; ngrok tester demo; merge of
   claude/phase-a. None is done without his yes.
5. **External applications (his to submit):** Google derived metrics, Trends
   API alpha, Google Ads API Basic. Until approved those rows stay blocked.
6. **Stage 3:** only after he approves it (plan below).

### Deployment and tester (UAT) plan (not started; needs his yes at step 4)

1. A separate demo database built from demo data only. His personal database,
   private analytics, API keys and admin pages are never reachable.
2. Tester mode on: read-only, password protected, no writes, no YouTube or
   AI calls from tester pages.
3. Security checks run first: `validate.ps1` on the latest commit, the
   browser suite, and a check that every admin and write route refuses a
   tester.
4. His yes for one ngrok tunnel, then he opens it from another device
   himself.
5. Non-technical testers get a one-page guide (docs/TESTER_ACCESS.md) with
   four tasks: open Explore Niches, open one niche page, filter the channel
   table, read the ideas page. They answer: what was confusing, what was
   missing, what was wrong. Answers are collected through the feedback
   buttons, not by email.
6. The tunnel is closed after the session. The result is described as a
   "restricted read-only demo", never as a production or multi-user product.

Public hosting is out of scope until multi-user is decided.

### Stage 3 milestone plan (roadmap only, nothing built)

From docs/STAGE3_PRODUCTION_ROADMAP.md, each milestone with its own approval:

| Milestone | Deliverable | Tests | Needs his yes for |
|---|---|---|---|
| S3-A | Template Studio folder layout, one original template (source cards), preview render | render runs headless, safe-area check | library licences |
| S3-B | Word alignment and storyboard from an imported voiceover | alignment on a sample file | local model download |
| S3-C | Automated edit of one 60-second sample | frame rate, length, audio level | nothing beyond S3-A/B |
| S3-D | "Start a production" link from the niche ideas page (read-only hand-off) | route and browser step | nothing |
| S3-E | Quality checks and export | clipped captions, loudness, safe area | nothing |

No rendering tool is chosen yet; no paid provider and no local LLM.

## UTubeRadar Feature Parity (audit 18 Dec 2026, code at 38952ea)

Read-only audit. No new features, no API quota, no database change. This
section is the single source of truth for how far the UTubeRadar-inspired
part of the vision works today.

### Where the original requirements come from

- The owner's Stage 2 spec Part 1 §2 in docs/NICHE_RADAR_AND_DISCOVERY_EXPANSION.md
  (17 Dec 2026) lists the 23 UTubeRadar items to investigate. That list is the
  requirement baseline below. What we agreed to build is in §4-§17 of the same file.
- docs/UTUBE_RADAR_GAP_ANALYSIS.md (de2a2e8) records what was read on
  utuberadar.com: home, /niches/, /niches/technology-breakout-channels/,
  /templates/, /about/.
- Missing: the /faq/ and /access/ pages named in the spec were never read, so
  anything only those pages describe is unknown, not assumed. No UTubeRadar
  discussion exists before the 17 Dec spec (session search found none).
- Not stated by UTubeRadar on the pages read: its "breakout" definition, its data
  method, any language or country filter, any sub-niche list.

### How the status is judged

- Fully implemented and live verified: the owner's real browser on his own
  data showed it working, and the code for that behaviour has not changed since.
- Implemented but not live verified: built and covered by automated tests and
  by the browser E2E run on demo data on his PC, but never checked on his data,
  or changed after his last check.
- Partially implemented, Not implemented, Blocked by YouTube API policy,
  Deferred to a future stage: as named.
- Live evidence used: his PC on 17f1163 (pytest 948, e2e 242/242 on demo data);
  his live run job 8 (searches #4-#9, 150 hits, 113 new channels, quota search
  7/100); his screenshots of /niches/technology and /niches/firearms-and-survival
  (58 and 56 channels, groups separate); the independent browser audit of the 8
  niche sub-pages he relayed (06:33 UTC), which found F11-F15.
- 38952ea changed the niche mapping, Ideas, Refresh, the channel and video
  tables and their filters, so every page he saw before it needs a recheck.
- Mocked tests and demo-data E2E are never counted as live verification.

### UTubeRadar-inspired features (23)

| # | UTubeRadar feature | What we agreed (spec) | What is built | Page | Status | Live evidence | Missing, bugs, limits | Remaining work | Source, commits |
|---|---|---|---|---|---|---|---|---|---|
| U1 | Niche library organization | §4: 24 configurable categories, not-researched state | 24 suggested categories, add, edit, turn off, reorder, delete, restore | /niches | Implemented but not live verified | Demo E2E only | Library page itself not seen on his data | His look at /niches | niche_radar.py, niches.html; de2a2e8 |
| U2 | Category navigation | §4, §11 | Card to niche page to Channels, Video Lab, Ideas, Refresh | /niches/{slug} and sub-pages | Fully implemented and live verified | His screenshots of both niche pages; all 8 sub-pages loaded in the relayed audit, groups separate | Recheck at 38952ea | Recheck | ui.py; de2a2e8, e131c49 |
| U3 | Search | §4 | Search box over names, descriptions, seeds, sub-niches | /niches?q= | Implemented but not live verified | Demo E2E | None known | His check | niche_radar.explore; de2a2e8 |
| U4 | Category filters | §4 | Status filter (researched, saved not run, not researched) and research group; each card is itself a category | /niches | Partially implemented | Demo E2E | No grouping of categories into families like UTubeRadar's 16 | Decide if families are wanted (low) | niches.html; de2a2e8 |
| U5 | Sorting options | §4, §12, §13 | Cards: your order, A-Z, Z-A, recently researched. Channels: 7 orders. Videos: 4 orders | /niches, /niches/{slug}/channels, /videos | Implemented but not live verified | Demo E2E | No sort by views growth (blocked) | His check | niche_tables.CHANNEL_SORTS, VIDEO_SORTS |
| U6 | Niche cards | §4: name, description, sub-niches, status, date, examples, languages | All of these | /niches | Partially implemented | Demo E2E | UTubeRadar's monthly-views claim and "updated weekly" are not shown: monthly views is a derived metric (blocked); weekly updates need Task Scheduler (his approval) | See U21 | build_card; de2a2e8 |
| U7 | Channel discovery tables | §12 | Name, link, subscribers (hidden shown as hidden), total views, videos, created, earliest and latest stored upload, language, country, found and collected dates, review status; 50 per page | /niches/{slug}/channels | Implemented but not live verified | Loaded on his data (56, 58 channels) but showed "&amp;" (F13) | F13 not reproduced on current code; avatar not shown | His recheck after restart | niche_tables.py, niche_channels.html; e131c49, 38952ea |
| U8 | Recently launched channels | §6 | Channel creation-date filter and newest-channel sort; /emerging date presets 7-365 days and custom | /niches/{slug}/channels, /emerging | Implemented but not live verified | Demo E2E | Creation date shown only for channels whose details were collected | His check | ee3844a, 38952ea |
| U9 | Breakout channel selection | §6: raw filters only, no breakout score | Raw filters built; no breakout label or score | /emerging | Blocked by YouTube API policy | n/a | A breakout label needs derived metrics (derived_metrics_approved=false) | Google approval, then a separate build | Gap analysis §5 |
| U10 | Subscriber and view filters | §6, §12 | Min and max subscribers and total views | /niches/{slug}/channels, /emerging | Implemented but not live verified | Relayed audit said views filters were missing; added in 38952ea | Not checked since | His check | 38952ea |
| U11 | Video count filters | §6, §12 | Min and max public video count | same | Implemented but not live verified | Demo E2E | None known | His check | e131c49 |
| U12 | First observed upload date | §12 | Earliest stored upload per channel | /niches/{slug}/channels | Partially implemented | Demo E2E | It is the earliest upload we stored, not the channel's real first video; the real one needs a full uploads-list read (quota, not approved) | Optional quota-costed backfill with his approval (medium) | niche_tables.earliest_upload |
| U13 | Top video examples | §11, §13 | Video examples per niche; Video Lab sorted by lifetime views | /niches/{slug}, /niches/{slug}/videos | Partially implemented | Video examples seen on his niche pages | No "top video" column per channel row | Add a per-channel best stored video (low, no quota) | niche.html, niche_videos.html |
| U14 | Market overview | §11, §16 | Stored counts, languages, last research date, method line | /niches/{slug} | Partially implemented | His screenshots (58, 56) | Monthly and median views are derived metrics (blocked); no written overview | Qualitative overview from stored evidence (medium) | niche.html |
| U15 | Competition assessment | §16: qualitative only, no numeric scores | Nothing | none | Not implemented | n/a | Numeric competition scores are not allowed; a qualitative written assessment was allowed but not built | Rules-based assessment with evidence links (medium) | spec §16 |
| U16 | Research evidence labels | §16: verified, user, editorial, generated, estimate, unavailable, pending, stale | Source links, collection times, "observed" vs "generated" on Ideas, "not collected" and "hidden" states | niche pages | Partially implemented | Partly seen on his pages | No single label set like UTubeRadar's Verified / Estimate / Editorial / Pending across every page | Shared label component (medium) | niche_ideas.py |
| U17 | Research dates and freshness | §11, §17 | Last researched, found, last collected, figures collected (UTC) | niche pages | Implemented but not live verified | Demo E2E | None known | His check | niche.html, niche_videos.html |
| U18 | International channels | §8 | Country on saved searches, country filter in tables, market comparison | /keywords/markets, tables | Implemented but not live verified | German search #6 ran live; its page not checked; country filter added in 38952ea | Country is the channel's own setting, often empty | His check | markets.py; 38952ea |
| U19 | Multilingual content | §7: 19 languages, include, exclude, RTL, unknown | Filters accept any language code YouTube returns (so the 19 in the spec are covered), include, exclude, right-to-left display, unknown | /emerging, tables | Implemented but not live verified | Demo E2E | Language is the channel's own setting; videos without it are "unknown" | His check | languages.py; ee3844a |
| U20 | Research methodology | §11, §16 | One "Method" line per niche page | /niches/{slug} | Partially implemented | Seen on his pages | No methodology page like UTubeRadar's | Short methodology page (low) | niche.html |
| U21 | Update frequency | §17 | Daily or weekly schedule per saved search, quota estimate, confirmed manual run | /niches/{slug}/refresh | Partially implemented | Relayed audit: same totals on both niches (F14), fixed 38952ea, not rechecked | Nothing runs by itself until Task Scheduler is registered (his separate yes) | His approval for Task Scheduler, then a watched first run | niche_refresh.py; c97fb8b, 38952ea |
| U22 | Channel and video links | §12, §13 | Direct YouTube links on every row | tables | Implemented but not live verified | Demo E2E checks links | None known | His click-check | templates |
| U23 | Editing style templates | §15: research references only now | Saving creative references exists; no templates | /creative | Deferred to a future stage | n/a | Template rendering and production are Stage 3 | Stage 3 S3 plan | docs/STAGE3_PRODUCTION_ROADMAP.md |

Counts (23): Fully implemented and live verified 1; Implemented but not live
verified 11; Partially implemented 8; Not implemented 1; Blocked by YouTube API
policy 1; Deferred to a future stage 1.

Method: a fully built item counts 1, a partial item 0.5, the rest 0.

- Live verified today: 1 of 23 = 4% (1 of 21 in scope without blocked and deferred = 5%).
- Built, live or not: 12 of 23 = 52%; with partials at half, 16 of 23 = 70% (16 of 21 in scope = 76%).
- So most of the UTubeRadar-inspired work is built and tested, but almost none of it
  has been checked on his own data at the current commit.

### Phase B and C build (4602dec, 18 Dec 2026)

Built from the owner's 11:52 UTC plan. 1000 passed, 3 skipped on Python 3.12 and
3.13 here (mocked data). Nothing below is live verified until his PC check. No
API call, no database write, no derived metric: only counts of stored rows and
published rules.

| # | Original requirement | Implementation status | Live verification | Acceptance criteria on his data | Remaining work | Source files | Commit | Policy limits |
|---|---|---|---|---|---|---|---|---|
| U4 | Category filtering | Implemented: family (6 editorial families plus "Your own categories"), channel language, freshness (fresh, stale over 30 days, never) | Not yet | /niches?family=Tech and science shows Technology and not Firearms; language=de shows only niches with a German-declared channel; fresh=fresh shows both researched niches | His check | niche_radar.py, niches.html, ui.py | 4602dec | Families are editorial, not data |
| U6 | Niche cards | Implemented: "Videos found" (all stored, not only 5 examples), "Updates" row (scheduled searches or "by hand only"), stale badge, family badge | Not yet | Technology and Firearms cards show videos found above 5, "by hand only" for searches #4-#9 | His check | niche_radar.build_card, niches.html | 4602dec | No monthly views (derived metric); no "updated weekly" until Task Scheduler |
| U12 | First upload date | Implemented as labelled: "first upload" only when stored videos reach the channel's public video count, otherwise "earliest stored, X of Y stored" | Not yet | A channel with more public videos than stored shows "earliest stored", never "first upload" | Optional quota-costed backfill, his approval only | niche_tables.py, niche_channels.html | 4602dec | True first video needs an uploads read (quota) |
| U13 | Top video | Implemented: per channel, the stored video with most views in its newest snapshot, "among N stored video(s) only" | Not yet | Each row's top video link opens on YouTube and its views match the Video Lab row | His check | niche_tables.top_videos | 4602dec | Not the channel's most viewed video on YouTube |
| U14 | Market overview | Implemented: subscriber bands, new channels (12 months), recent uploads (30 days), languages, countries, sub-niche coverage; each line labelled; Unavailable list with reasons | Not yet | Overview channel count matches the Channels table total (58 tech, 56 firearms, or newer) | His check | niche_insights.overview, niche.html | 4602dec | No monthly or median views, search volume, RPM, demographics |
| U15 | Competition assessment | Implemented: one of 4 written levels by published thresholds (10 channels minimum, 1M large, 100K small, more than half) | Not yet | Page shows a level and its reasons; the counts in the reasons match the overview bands | His check | niche_insights.assess_competition | 4602dec | Not a score, not a ranking, not a forecast |
| U16 | Evidence labels | Implemented: one set of 8 (YouTube data, your input, editorial, generated by rules, estimate, unavailable, pending, stale) on overview, cards and methodology | Not yet | Every overview line carries a label; methodology lists all 8 | Extend labels to Video Lab and Ideas (low) | niche_insights.LABELS | 4602dec | none |
| U20 | Research methodology | Implemented: /niches/methodology with sources, search-to-niche mapping, labels, freshness, competition rules, unavailable items | Not yet | Link on /niches opens it; the competition rules match the niche page reasons | His check | niche_methodology.html, ui.py | 4602dec | none |
| U21 | Update frequency | Implemented as far as allowed: card shows each niche's schedule and stale state | Not yet | Cards show "by hand only" until a search is set daily or weekly | Task Scheduler registration, his separate yes | niches.html, niche_refresh.py | 4602dec | Nothing runs by itself without Task Scheduler |

Counts if his check passes (23): live verified 1 plus 11 plus 8 = 20 of 21 in
scope, with U21 still needing Task Scheduler for automatic runs. Until then the
earlier counts stand: live 1 of 21.

### Newly found on UTubeRadar /faq and /access (kept apart from the 23)

Read on 18 Dec 2026. Not part of the baseline; none built.

- Per-niche sections UTubeRadar promises: target audience, content
  opportunities, format recommendations, demand indicators, monetisation
  considerations. Content opportunities exist on /ideas; audience, demand and
  monetisation need data the app has no source for (owner-only analytics, Trends
  or Keyword Planner access), so they would be "Unavailable" or editorial.
- Its evidence labels are verified, estimate, editorial assessment, pending; ours
  cover all four.
- It says it invents no statistics and that research ages, which matches our
  stale label.
- Premium is editing templates (PKR 6,500 for 4 months); niche research is free.
  Templates are Stage 3 and stay out.
- Not stated on either page: data sources, update frequency, method. They point
  to an About standards section.

### Other parts of the vision, kept separate

NexLev-inspired (9): niche finder by topic (/niches, /research), new and emerging
channels (/emerging), similar channels and competitors (/competitors), video idea
engine (/niches/{slug}/ideas, Next-Level Ideas), creative references (/creative)
and own-channel analytics (built, off by default) are Implemented but not live
verified (6). Faceless-channel detection, outlier and viral videos, and RPM or
revenue estimates are Blocked (3): the API gives no faceless field, and automated
labels, outlier scores and revenue estimates need approval that is not given.
Live verified 0 of 9 = 0%; built 6 of 9 = 67%.

Custom (13): live verified (6): saved searches and discovery runs (job 8),
link-query niche mapping (09:48 PKT), quota tracking, backup before writes,
own channels never listed as competitors (113 new channels, none his), and the
Claude brief smoke test ($0.014056). Implemented but not live verified (6):
relevance rules after F5, one-input research, keyword suggestions, content
opportunities and rules titles (F8), feedback buttons, MCP read tools. Partially
implemented (1): daily research runs only by hand until Task Scheduler is
approved. Live verified 6 of 13 = 46%; built with partial at half 12.5 of 13 = 96%.

Future SaaS (6): tester mode for a read-only demo (055fc2a) is Implemented but
not live verified (1). Multi-user accounts, public exposure through ngrok, hosted
deployment, billing and video production are Deferred to a future stage (5).
Live verified 0 of 6 = 0%; built 1 of 6 = 17%.

### What a non-technical creator gets today

- Niche and sub-niche discovery: yes, from stored searches only. A niche shows
  results only after a saved search for it has been run; sub-niche matching
  (exact or related) was fixed in 38952ea and is unchecked on his data.
- Emerging channels: yes with raw filters and dates; no "breakout" label (blocked).
- Faceless channels: no.
- Channel and video research: yes (tables, Video Lab, links, dates).
- Breakout videos: no score; Video Lab can sort recent uploads by lifetime views,
  which is not views gained in the window.
- Advanced filters and sorting: yes; most added or changed in 38952ea, unchecked.
- Keyword research: observed and generated keywords, no search volume (none
  is available without Keyword Planner Basic access, his step).
- Content opportunities and niche video ideas: yes, rules-based, no paid AI.
  The Ideas page was wrong on his data before 38952ea (F11).
- Competitor discovery: yes, /competitors and /emerging.
- Creative references: saving yes; templates no (Stage 3).
- Automated research and monitoring: schedules are stored; nothing runs on its
  own until he approves Task Scheduler.

### Roadmap for incomplete UTubeRadar items

| Item | What remains | Priority | Depends on | Effort |
|---|---|---|---|---|
| All "not live verified" (U1, U3, U5, U7, U8, U10, U11, U17-U19, U22) | His browser check on his data at 38952ea | High | His PC: pull, restart, pytest, e2e | His time, about 30 minutes |
| U21 Update frequency | Register Task Scheduler, watch one run | High | His separate approval; Milestone I closed | Small |
| U15 Competition assessment | Qualitative written assessment from stored evidence, with links | Medium | None | Medium |
| U14 Market overview | Written overview from stored counts and examples | Medium | None | Medium |
| U16 Evidence labels | One label set on every research page | Medium | None | Medium |
| U13 Top video | Best stored video per channel row | Low | None | Small |
| U20 Methodology | Short methodology page | Low | None | Small |
| U4 Category families | Optional family grouping | Low | His decision | Small |
| U12 First upload | Optional backfill of the real first video | Low | His quota approval | Medium |
| U6, U9, U14 numeric parts | Monthly views, median views, breakout | Blocked | Google derived-metrics approval | Unknown |
| U23 Templates | Production features | Deferred | Stage 3 | Large |

### Pages for his live check (after git pull and dashboard restart)

1. /niches: cards, search, status filter, sort (U1, U3-U6).
2. /niches/technology?group=technology and /niches/firearms-and-survival?group=firearms-survival (U2, U14, U17, U20).
3. Each niche's /channels: subscriber, view, video-count, created-date, country and language filters, sorts, the "&" title (U7, U8, U10-U12, U18, U19, U22).
4. Each niche's /videos with 60, 90, 180 and 365 days, length and views filters (U5, U13, U17).
5. Each niche's /ideas: keywords present, no "no search ran" message (F11).
6. Each niche's /refresh: different run counts per niche (U21, F14).
7. /keywords/markets for "beste smartwatch 2026" (U18).

## Private beta audit (18 Dec 2026, code at a2faf1e plus fixes)

Full reports: docs/audit/2026-12-18/ (start with FINAL_EXECUTIVE_SUMMARY.md). Decision: **CONDITIONAL GO** for a
read-only, owner-hosted private beta; NO-GO for anything with tester accounts or public exposure.

Where it ran: cloud container, headless Chromium, live-shaped synthetic DB (backend/tests/live_shaped_data.py).
**Not** his Windows PC, **not** his data. Status of every item below is "Done here", not "Done".

| Item | What | Status |
|---|---|---|
| BUG-01 (P1) | One-input research ignored every channel a search found (`is_enabled` filter) | Done here, test + browser |
| BUG-02 (P1) | `?group=` lost on the next click (overview 49, its Channels link 0) | Done here |
| BUG-03 (P2) | Niche researched in another group said only "Not researched yet" | Done here (notice + link; seed forms folded, OPEN-01) |
| BUG-04 (P1) | No channel-country filter on Discover Channels; "Search region" read as country | Done here (filter added, field relabelled "Search market") |
| BUG-05 (P2) | /videos recent searches and stored results crossed groups | Done here |
| BUG-06 (P2) | "would cost 100 units" for a search; Google's quota page says 1 per call from its own 100/day bucket | Done here |
| BUG-07 (P3) | Phrases shown as stems | Done here |
| BUG-08 (P2) | Same topic could be created twice | Done here |
| BUG-09 (P2) | JS error submitting /emerging filters (field named "method") | Done here |
| BUG-10 (P2) | Ideas banner "Too little stored evidence" above observed keywords (F11 residue) | Done here |
| BUG-11 (P2) | No security headers | Done here |
| BUG-12 (P2) | Live-search offer used a scrap phrase ("2026 can buy") instead of the typed keyword | Done here |
| BUG-13 (P2) | Tester lockout dodged with a new X-Forwarded-For per guess | Done here |
| UX1 | "No YouTube API key" banner shown to testers on every page | Done here (hidden for testers) |
| F12, F13, F14, F15, Video Lab crash | Earlier reports | Not reproduced at a2faf1e |
| OPEN-02…08 | Video Lab country filter, tester isolation, junk n-gram phrases, folded inputs, duplicate toggle forms, CLI hint on /opportunities | Done in the Windows run except OPEN-03 (tester isolation) |
| His Windows run | pytest, e2e --headed, scripts/audit_browser.py on a copy of data\yti.db | Done 18 Dec 2026, see Windows acceptance below |

Results here: pytest 1020 passed, 1 skipped (Windows-only), e2e 250/250, audit_browser 90/90,
security probes 18/18 after fixes. UTubeRadar parity (cloud browser): 15 PASS, 6 PARTIAL, 1 policy, 1 deferred;
weighted 18 of 21 in scope (86%). Live verified on his data at this commit: 0 of 23. U2's earlier live check
no longer counts, because its code changed (BUG-02, BUG-03).

## Windows acceptance (18 Dec 2026, owner's PC, base cb22e18 plus fixes)

Full reports: docs/audit/2026-12-18-windows/ (start with WINDOWS_ACCEPTANCE_REPORT.md). Ran on his Windows 11 PC,
headed Chromium, on isolated copies of his real database (`data\audit_copy.db`, `data\audit_final*.db`, kept for
review). `data\yti.db` unchanged (same SHA-256 before and after). No quota, AI credits, ngrok or merges used.

| Item | What | Status |
|---|---|---|
| His Windows run | pytest, e2e --headed, audit_browser --headed on a copy of his data | **Done**: pytest 1021/1021 at cb22e18, 1062/1062 at the final code; e2e 250/250; real-data audit 89 PASS, 1 PARTIAL (no German-language channels in his data), 0 FAIL |
| OPEN-02 | Video Lab channel-country filter, with `unknown` | Done, browser-checked on his data |
| OPEN-04 | Junk keyword and sub-niche phrases | Done (helper-word edges, title segments, did-you-mean); a few weak real phrases remain (W-06) |
| OPEN-05, 06, 08 | Folded inputs, duplicate toggle forms, CLI hint and long idea form | Done |
| W-01 (P1) | Remembered research input crossed research groups | Done |
| W-02 (P1) | Video idea form failed on references typed on one line and wiped the form | Done |
| W-03, W-04 | Keyword evidence form wording and lost input; did-you-mean missing after a partial match | Done |
| W-11, W-12 | Topics example in the wrong group; missing favicon | Done |
| Sidebar | 15 creator pages in 5 groups; "More tools" and "Owner admin" fold | Done |
| AI failures | 9 tests on real anthropic error classes (fallback, plain note, no key shown, ledger, budget released) | Done (mocked; no paid call) |
| OPEN-03 | Testers can't save their own research | Done 18 Dec: per-tester database copies (see below) |
| W-05…W-10 | P3 polish (wording, timestamps, a11y label, export button) | W-05 to W-09 done 18 Dec; W-10 (export UI) open, low priority |

Parity (implemented / browser / real data, weighted): UTubeRadar 78 / 78 / 76% (in scope 86 / 86 / 83%), NexLev
67 / 56 / 50%, vidIQ 35 / 31 / 31%. Release: protected read-only demo **GO**; interactive tester testing
**NO-GO until the tester-copy work is done**.

## Faceless-first research and interactive private beta (18 Dec 2026)

Report: docs/audit/2026-12-18-faceless/FACELESS_BETA_REPORT.md. Headed, Windows 11, isolated copies of the real data;
`data/yti.db` unchanged. No quota, AI credits, ngrok or merges.

| Item | What | Status |
|---|---|---|
| F-1 | Format preference (Faceless default) on Research and Video Ideas | Done, browser-checked |
| F-2 | Manual channel format with provenance (who, when, note), history event, no auto-detection | Done |
| F-3 | Format filters: niche Channels, niche + one-input Video Lab, Channel Discovery, Competitors | Done |
| F-4 | One-input workflow strip (8 steps, links to existing services) | Done |
| F-5 | Next-Level Ideas: facts vs rule suggestions, titles/hook/thumbnail/faceless production, save as video idea | Done |
| T-1 | Tester copies: `tester-create/serve/list/remove`, scrubbed per-tester DB, saves allowed, quota/AI/admin blocked, max 5 | Done, 2 copies browser-checked incl. isolation |
| W-05…W-09 | Wording, fragments, timestamps, cross-group hint, a11y label | Done |
| Owner step | `init-db --apply` on yti.db (adds channel_formats; backup automatic) before port 8000 runs this code | Pending owner |

Regression: pytest 1078/1078, e2e headed 250/250, real-data audit 89 PASS / 1 PARTIAL, faceless + tester 61/61.
Usefulness for faceless creators: 6.5 → 8/10. Interactive private beta: **GO** (access route is the owner's call).

## Phase 1: stable interactive private beta (19 Dec 2026)

Report: docs/audit/2026-12-19-phase1/PHASE1_REPORT.md.

| Item | Status |
|---|---|
| Owner DB backup (online backup, integrity ok), dry-run and real migration to a2c4e6f8b0d1, data intact | Done |
| Port 8000 restarted on new code; running version on Settings | Done (owner must agree to privacy policy 2026-12-19.1) |
| Tester privacy policy, accurate owner cookie and tester-sharing text | Done |
| 30-day retention in tester copies (start + every 12 h) | Done |
| Tester-facing pages: no CLI, paths, settings or admin; dead buttons hidden; welcome and feedback page | Done (crawl: 160 pages each, 0 findings) |
| Safe local actions allowed for testers (niche library, competitor marks, rules brief) | Done |
| Claude budget $5/day, $20/month effective; models verified; Opus off | Done |
| Owner guide docs/TESTER_ONBOARDING.md | Done |

Regression: pytest 1083 (1 test updated for the corrected policy text), e2e 250/250, real-data audit 89/1/0,
tester + faceless browser acceptance 81/81. Protected interactive private beta: **GO**.

## Stage 3: future development only (roadmap, not built now)

Plan: docs/STAGE3_PRODUCTION_ROADMAP.md (documentation only).

Template Studio, editing templates, Claude skills and scene libraries, Video
Creation Studio, long-form automation, multilingual production, automated
editing, rendering and QA.

## Phase 2: Creator Intelligence (19 Dec 2026)

Report: `docs/audit/2026-12-19-phase2/PHASE2_REPORT.md`.

| Item | Status | Evidence |
|---|---|---|
| Creator profile per research group, no leakage | Done | browser P2-profile-* |
| Windows 1h/6h/12h/48h, collected-age column | Done | tests + browser |
| AI Next-Level Ideas (Sonnet, checked answers, budget/cache/ledger) | Done | 10 live calls, $0.2818 |
| Group leak through unclaimed channels / saved searches | Fixed | browser P2-no-leak |
| Spanish stopwords | Done | tests |
| Competitor public-page study | Done (externally unverified paywalls) | report table |
| AI clustering of sub-niches; saving AI text with an idea | Not done | follow-up |

## Phase 3: Analytics and Algorithm Coach (19 Dec 2026)

Report: `docs/audit/2026-12-19-phase3/PHASE3_REPORT.md`.

| Item | Status | Evidence |
|---|---|---|
| Algorithm Coach (fact / observation / hypothesis / recommendation, official sources) | Done | 18 tests, browser 18/18 |
| Idea-to-published-video feedback loop | Done | migration b4d6f8a0c2e3 |
| OAuth analytics, live | BLOCKED: owner console setup and consent | code ready, mocked tests |
| Full regression | 1126 passed | `logs/phase2/pytest_full_2.txt` |

## Quality pass: creator intelligence (18 Dec 2026)

Report: `docs/audit/2026-12-19-quality/QUALITY_REPORT.md`.

| Item | Status | Evidence |
|---|---|---|
| Evidence gate: vague, fragment, off-topic, thin, overlapping packs left out with reasons; Claude not called without a pack | Done | tests, 9 real-data scenarios |
| Multilingual function words (PT, FR, IT, DE, romanized Hindi/Urdu) | Done | tests |
| Unrelated-niche checks (home workout, vegetable gardening) | Done | 2 YouTube searches on the copy |
| Save complete AI idea (titles, hook, thumbnail, structure, production, keyword suggestions, evidence, references, limitations, next action, provenance); reopen with no call | Done | migration c6e8a0b2d4f6, browser Q-save-ai / Q-reopen-free |
| Per-channel creator profiles inside one group | Done | browser Q-profile-no-overwrite |
| Observed sub-niches confirmed before saving | Done | browser Q-subniche-* |
| OAuth owner guide | Done; live analytics still BLOCKED on your consent | docs/OAUTH_OWNER_GUIDE.md |

## Protected internal private beta (19 Dec 2026)

Report: `docs/audit/2026-12-19-release/RELEASE_REPORT.md`. Operations: `docs/RELEASE_OPERATIONS.md`. Tester guide:
`docs/TESTER_GUIDE.md`.

| Item | Status | Evidence |
|---|---|---|
| Owner DB backup, migration to c6e8a0b2d4f6, counts unchanged | Done | report section 2 |
| Owner dashboard on 127.0.0.1:8000, latest code | Done | visible smoke 13 pages |
| tester1–3 workspaces (both groups, 18 sample AI ideas, no secrets) | Done | secret scan, integrity |
| One protected ngrok endpoint (edge basic-auth) -> local router -> per-tester copy | Done | external 37/37 twice |
| Separate-network test | Not possible from this PC | noted |

## Phase 4: proactive creator intelligence (19 Dec 2026)

Branch `claude/phase-4` from fe1fdcb. Report: `docs/audit/2026-12-19-phase4/PHASE4_REPORT.md`. Built in the Claude
Duet cloud workspace; Windows visible-browser acceptance and the real-data audit on an isolated copy are pending
(setup: `docs/PHASE4_DEV_SETUP.md`). Not merged, not deployed to testers.

| Item | Status | Evidence |
|---|---|---|
| Migration d8f0a2c4e6b8 (watch_items, daily_idea_picks, alert scope/dedupe columns); old alerts kept; downgrade | Done here | test_phase4_watch_alerts (migration test), schema drift test |
| Watchlist + status (last success, next due, new results, failures, evidence, cost, freshness) | Done here | tests; HTTP crawl |
| Watch runs: allowance before spend, opt-in schedule, lock, crash recovery, 3-failure pause, Stop, no AI | Done here | 11 scheduler tests with the fake API |
| Competitor uploads (1h to 30d windows, published vs collected) | Done here | tests |
| Alerts centre (8 kinds, dedupe, read, dismiss, filter, preferences, group isolation) | Done here | tests |
| Daily Ideas (rules, 3/day, no repeats, save/dismiss/refresh, Claude only via the existing budgeted page) | Done here | tests on 7 unrelated niches |
| Keyword families, group topic families, related sub-niches, confirm as list | Done here | tests |
| Content gaps (not covered / touched once / covered, unpublished ideas, series) | Done here | tests |
| Today page, nav (Today, Watchlist, Alerts, Daily Ideas in the main menu) | Done here | tests; HTTP crawl 120 pages, 0 errors |
| Research export (CSV/JSON/print; no secrets or copied YouTube text) | Done here | tests |
| Tester copies: local Phase 4 saves allowed; run, schedule and stop closed | Done here | tests |
| E2E browser step "phase 4" | Written | needs Chromium: cloud can't download it; run on your PC |
| Windows dev environment script (worktree, DB copy, port 8040, no .env, no ngrok) | Written | pending your run |
| Windows visible-browser acceptance (Claude in Chrome) and real-data audit on the copy | Pending | after your setup run |
| Live API or AI checks | Not run | none authorized; no quota or AI spent |
