# Master requirement matrix

Updated 16 Dec 2026 on `claude/phase-a`. This file replaces the feature matrix in PROJECT_STATUS.md and the
phase lists in ROADMAP.md and PHASE_B_VALIDATION.md, which are kept only as history.

What each column means:
- **Built**: the code is on the branch and covered by mocked tests (in-memory databases, a fake YouTube API).
- **Manual**: works today when you record the evidence yourself (a note, a keyword observation with its
  source link, an opportunity). The app labels these "manual" everywhere and never calls them discovered.
- **Automated**: the app gets it from an API on its own (a search run, a collection, the daily run).
- **Blocked outside**: needs access, approval or money from someone else (Google, vidIQ) or a step only you
  can take (signing in, publishing a page, submitting an application).
- **Live on your PC**: you ran it on your Windows PC and sent the output. Nothing else counts here.

"yes" in Automated means the code path exists and is tested with a fake API. It is not live until the last
column says so.

## Your PC so far (from the output you sent)
- 16 Dec, commit 6afbfe8, Python 3.12.10: packages and doctor PASS; pytest 429 passed, 1 skipped; backup then
  migration to `c2e4a6b8d0f1`; restore-test PASS; acceptance on a copy: technology stages 0-2 PASS,
  firearms-survival stages 0-1 PASS, the rest NOT YET; `providers` OK.
- 16 Dec, `validate.ps1` read-only runs on 6830138, 0294bbe and 5dcf255: setup and flags, restore-test,
  migration rehearsal on a copy, export v2, dry-run import, 24 pages, database unchanged all PASS. pytest went
  from 22 failed (6830138) to 1 failed (5dcf255, a test-helper encoding issue fixed after it). Zero failures
  on Windows: **not yet shown**. The table in REMAINING_WORK_PLAN.md section 2 has each run.
- 16 Dec, 61b654f: full `validate.ps1` 534 passed, 1 skipped, 0 failed; `-SkipTests -Migrate` moved your
  database to `f1b3d5e7a9c2` after a backup, restore-test PASS. `-SkipTests -LiveCheck` gave 14 PASS, 1 FAIL
  (check timing, fixed in b4fdc6a; rerun after midnight).
- Live check Day 1 (15 Dec) and Day 2 (17 Dec 11:57 PKT on db0e47a, 24 passed, 0 failed) both passed on your PC.
- 17 Dec 15:09 PKT on 055fc2a: manual daily run passed (backup first, 20 PASS, 0 FAIL).
- **Not run yet:** pytest on the newest commit, Task
  Scheduler, MCP inside Claude on Windows, a look at the pages in your browser, own-analytics sign-in.

## Matrix

| Capability | Built | Manual | Automated | Blocked outside | Live on your PC |
|---|---|---|---|---|---|
| Own channels: profile, uploads, raw figures, 30-day retention | yes | profile text | daily collection | — | Day 1 only |
| Ownership lock (only your 3 channels can be owned, never competitors) | yes | — | — | — | yes: acceptance on a copy of your database found your three channels owned and none listed as a competitor (16 Dec) |
| Research groups kept apart (firearms-survival, technology) | yes | links with a reason | — | — | acceptance ran per group on a copy |
| Competitor research per group (compare, uploads, review history) | yes | you classify a channel as competitor | uploads collected daily | — | no |
| Emerging channels (created date, subscriber and video ranges, hidden counts) | yes | review labels | found by your saved searches | — | no |
| "Fast-growing" channels and growth figures | **no, by design** | — | — | Google derived-metrics approval | — |
| Global niche research without an owned channel or competitor (`research workflow`, `/research-workflow`, MCP `get_research_workflow`) | yes (16 Dec) | problems, keyword evidence, opportunities | search runs and discovery | — | no |
| Missing-evidence list and next research actions | yes | — | computed from what is stored | — | no |
| Keyword research: YouTube search results per market, dated | yes | — | yes (1 call from the separate 100-call search bucket; corrected 18 Dec 2026) | — | only inside the Day 1 check |
| Keyword research: related phrases | yes | — | words from your own stored searches (no volume) | — | no |
| Keyword research: market evidence with source and date | yes | yes (Trends website reading, Keyword Planner screen, your notes) | — | — | no |
| Search volume and keyword difficulty | **no** | you may record what a tool showed, labelled with its source | — | Google Ads API Basic access; vidIQ credits (your yes) | — |
| Google Trends as data | **no** | Trends website reading, recorded by you | — | Trends API alpha application | — |
| Provider status on the Keyword Research page | yes (16 Dec) | — | — | — | `providers` command yes |
| Audience problems | yes | yes: you record them (Claude can't) | — | — | no |
| Viewer questions from comments | yes, switch on | — | comment questions on your press | Google question 6 still open | no |
| Content gaps (searches with no upload of yours) | yes | — | word match on stored data | — | no |
| Opportunities (proposed, researching, approved, rejected, produced) | yes | you or Claude propose; you decide | — | — | no |
| AI research expert: brief with evidence IDs, 7 titles with hook and angle | yes | — | brief built from stored data | Claude in your session | no |
| Each title names the audience problem it answers + other support (16 Dec) | yes | — | checked on save | — | no |
| "IDs exist" and "words overlap" labelled as not fact-checked | yes (16 Dec) | you read the sources | — | — | no |
| Incomplete report when evidence is thin (fewer or zero titles + reason) | yes (16 Dec) | — | — | — | no |
| Saved briefs and review status | yes | you review | — | — | no |
| Countries and languages (US, GB, CA, AU, NZ, IE; DE, AT, CH) | yes | — | per-market search runs | — | no |
| RPM, revenue, demographics of other channels | **no, by design** | — | — | no public source | — |
| Your own analytics (impressions, CTR) | yes, off | — | Reporting API after sign-in | your sign-in for each channel | no |
| Daily run with retries | yes | — | yes | — | yes: manual run 17 Dec on 055fc2a (retries not exercised) |
| Task Scheduler | yes | — | yes | your yes (manual run has passed) | **no** |
| Backup, restore-test, migration with backup first | yes | — | before every migration | — | yes (to `c2e4a6b8d0f1`) |
| User-data export/import v2: briefs, keyword evidence, opportunities (16 Dec) | yes | — | `backup` writes an export | — | no |
| Dashboard pages | yes (24 pages) | — | — | — | status codes only on the copy, via `validate.ps1`; no browser look yet |
| MCP server for Claude | yes | — | — | — | no (Windows) |
| Local LLM | yes, **off** | — | — | failed 0/33 benchmark; stays off | — |
| Google derived-metrics application | prepared | you fill blanks | — | you submit; Google decides | — |
| Public privacy page | prepared (`public_site/`) | — | — | you publish it | — |
| vidIQ | not in the app | Claude connector on your yes | — | paid credits | — |
| Idea evidence gate: vague, fragment, off-topic, thin and overlapping packs left out with a reason (18 Dec, quality pass) | yes | — | rules, no AI | — | browser on a copy; 9 real-data scenarios incl. 2 unrelated niches |
| Function words of PT/FR/IT/DE and romanized Hindi/Urdu dropped from phrases (18 Dec) | yes | — | yes | — | tests + real-data dry run |
| Creator profile per channel inside a group (inherits the group's until saved) | yes | you write it | — | — | browser on a copy |
| Observed sub-niches confirmed by tick before saving to a profile | yes | your tick | — | — | browser on a copy |
| Save a complete Claude idea with evidence and provenance; reopen at no cost | yes | your click | — | Claude budget for the first answer | browser on a copy; ledger unchanged on save and reopen |
| Own-channel OAuth analytics, live | built | your Google consent | — | **owner console setup and consent** | **no** (see OAUTH_OWNER_GUIDE.md) |

| **Phase 4 (19 Dec 2026, branch `claude/phase-4`)** | | | | | |
| Watchlist: niches, sub-niches, competitor channels, keywords, topics, saved searches; duplicates refused per group | yes | your words | — | — | cloud tests + HTTP crawl; **Windows browser: pending** |
| Watch status: last success, next scheduled, new results, failures, evidence, most units a run can use, freshness | yes | — | — | — | cloud tests |
| Pause, resume, schedule, stop watching; Run selected with a typed quota allowance and a confirm box | yes | your press | yes (fake API) | quota on each press | cloud tests; **live: not run** |
| Scheduled watching: opt-in with a daily allowance, lock, 6-hour crash recovery, 3-failure pause, Stop, no AI | yes | your switch | yes (fake API) | a Windows task you add yourself (none registered) | cloud tests |
| Competitor uploads by publish window (1h/6h/12h/24h/48h/7d/30d), published vs collected kept apart, views at collection | yes | — | from collection | — | cloud tests |
| Alerts centre: 8 kinds, once each (dedupe key), read, dismiss, filter, per-group preferences, links to the research | yes | your clicks | from stored rows | — | cloud tests |
| Daily Ideas: 3 a day per group and channel, 14-part recommendation, no repeats for 14 days, save, dismiss, refresh | yes | your clicks | rules, no AI | Claude only on the existing budgeted page | cloud tests on 7 unrelated niches |
| Keyword families: observed vs generated kept apart, group topic families, related sub-niches, confirm as keyword list | yes | your tick | rules, local | — | cloud tests |
| Content gaps: not covered / touched once / covered, saved-but-unpublished ideas, series to continue | yes | — | rules | — | cloud tests |
| Today page: channel context, recommendations, uploads, alerts, research status, keyword families, saved ideas | yes | — | — | — | cloud tests + HTTP crawl |
| Research export: CSV/JSON per kind, JSON of all, print report; no secrets, no copied YouTube text | yes | your click | — | — | cloud tests |
| Phase 4 dev environment on Windows: worktree, isolated DB copy, port 8040, no .env, no ngrok | script | you run it | — | — | **pending your run** |

## Rules every row follows
- No invented figures: no search volume, difficulty, RPM, demographics, revenue or growth unless a provider
  you have access to returns it, stored with its source and date.
- Manual records are labelled manual; automated finds are labelled automated. Owner decisions on automated
  finds (a competitor classification) are labelled as your decision.
- An evidence ID existing in a brief, or a word shared with it, is never called verification.
- Flags stay off: `derived_metrics_approved`, `llm_enabled`, `own_analytics_enabled`.
- Owned channels are never competitors. Groups are never mixed unless you ask for a cross-niche analysis.
