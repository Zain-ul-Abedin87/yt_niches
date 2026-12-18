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

## Stage 3: future development only (roadmap, not built now)

Plan: docs/STAGE3_PRODUCTION_ROADMAP.md (documentation only).

Template Studio, editing templates, Claude skills and scene libraries, Video
Creation Studio, long-form automation, multilingual production, automated
editing, rendering and QA.
