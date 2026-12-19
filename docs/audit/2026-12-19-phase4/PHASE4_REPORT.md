# Phase 4: automated research and proactive creator intelligence (19 Dec 2026)

Three kinds of verification are kept apart in this report:

- **Cloud**: done in the Claude Duet cloud workspace on a throwaway database with a fake YouTube API (pytest), plus an
  HTTP crawl of a real dashboard server on the demo database. No quota, no AI, no access to your PC.
- **Windows browser**: visible clicks in your own Chrome on your PC. **Not done yet** (needs your setup run).
- **Real data**: checks on an isolated copy of your `data\yti.db`. **Not done yet** (same).

## 1. Branch and commit

- Branch `claude/phase-4`, made from `fe1fdcb` (includes 225e934, 488e662 and fe1fdcb). Pushed; not merged, not
  deployed to testers. Final tested code commit: `1e4a6c4` (later commits on the branch are documentation only).
- New migration `d8f0a2c4e6b8` (head after `c6e8a0b2d4f6`).

## 2. Features implemented

| Area | What you get | Where |
|---|---|---|
| Watchlist | Watch niches, sub-niches, competitor channels, keywords, topics and saved searches per research group. Status per item: last successful collection, next scheduled, new results of the last run, last failure, stored evidence, most quota units one run can use, freshness (fresh / days old / stale / never). Pause, resume, schedule (manual/daily/weekly), stop watching. Duplicates refused. | `/watchlist`, `services/watchlist.py` |
| Watch runs | **Run selected** with an allowance you type and a confirm box; items over the allowance or today's budgets are skipped before any call. **Scheduled watching** is off by default; on only with a daily allowance; runs through `cli watch-run`; no Windows task is registered. Lock against two runs, recovery after a crash (6 h), pause after 3 failures in a row, Stop between items, 20-hour repeat guard, never calls AI. | `services/watch_scheduler.py`, `cli watch-run` |
| Competitor uploads | Uploads of followed channels by publish window: 1 h, 6 h, 12 h, 24 h, 48 h, 7 d, 30 d. Each row: title, published time, views at collection, channel, niche, collected time, link, "new since you looked". Says plainly it is not real time. | `/watchlist/uploads` |
| Alerts centre | 8 kinds: new competitor uploads, new research results, research to review, failed or overdue collections, stale research, YouTube quota, AI budget, saved ideas waiting. Each appears once (dedupe key). Mark read, dismiss, filter, open the research, per-group preferences. Old alerts still show. In-app only. | `/alerts`, `services/alerts.py` |
| Daily Ideas | 3 rules-based recommendations a day per research group and channel, each with the 14 parts (topic, angle, fit, evidence, titles, hook, thumbnail, keywords, reference videos, structure, faceless production, overlap with your uploads, limitations, next action) plus a one-line "why chosen". Built from your channel, watched keywords/topics, profile niche and the group's shared wording. No repeat or near-repeat for 14 days; dismissed and saved ideas never return. Save as video idea, "Not for me", different recommendations. "Write with Claude" opens the existing budgeted page; nothing here spends. | `/daily-ideas`, `services/daily_ideas.py` |
| Keyword families | Suggestions for an input grouped into families; observed and generated phrases labelled apart; topic families of the whole group; families with several phrases offered as sub-niches; tick and save a family as a keyword list. | `/keyword-families`, `services/keyword_families.py` |
| Content gaps | Topics other channels in the group use: not covered by your stored uploads / touched once / covered; saved but unpublished ideas; series you could continue; "already saved" links; limitations shown. | `/content-gaps`, `services/content_gaps.py` |
| Today | One page per group and channel: today's recommendations, uploads of the last 48 h, unread alerts, research status and failures, keyword families your uploads don't use, saved ideas to act on. Loading it never uses quota or AI. | `/today` |
| Export | CSV or JSON per kind (keyword lists, saved ideas incl. saved Claude ideas, notes, briefs, watchlist, daily ideas), JSON of everything, print-friendly report. No secrets, no copied YouTube text (reference videos as id and link). Excel-safe CSV (UTF-8 BOM, formula cells neutralised). | `/export` |
| Windows dev environment | `scripts/phase4/setup_dev.ps1`: worktree `..\yt_niches_phase4`, read-only copy of your database, migrate the copy only, port 8040, no `.env`, no ngrok. | `docs/PHASE4_DEV_SETUP.md` |

Menu: Today, Watchlist, Alerts and Daily Ideas are in the main menu; Competitor Uploads, Content Gaps, Export and
Keyword Families are under More tools and linked from the Watchlist and Daily Ideas pages.

## 3. Existing features reused (not rebuilt)

Collection (`collect_tracked_channels`), discovery (`run_discovery` with its 20-hour guard), the research job lock
(`_start_job`), quota buckets (`niche_refresh`), research context and Next-Level Ideas blueprints with the evidence
gate, keyword suggestions, creator profiles per channel, formats preference, opportunities (`create_opportunity` and
its evidence checks), the user-data export's brief format, niche radar categories, group scoping and the tester
allowlist. The old Overview alert list and `/ui/alerts/read` still work.

## 4. Bugs found and fixed during the build

- Daily ideas would have all opened with the same title pattern (each idea came first in its own research): titles,
  hooks and thumbnails now rotate by rank.
- Topics cut by the phrase engine ("action rifle scope") are completed from the reference titles ("Lever action
  rifle scope"), and Spanish topics keep their joining words ("Tortilla de patatas", not "Tortilla patatas").
- Rule-written titles used the placeholder "what nobody tests" when no second topic existed ("Rifle scope mount vs
  What nobody tests"). This was an existing Next-Level Ideas defect; the placeholder is gone in both places.
- Alert dedupe keys at minute resolution merged three quick failures into one notice; keys now carry seconds and the
  failure count.
- An alert link is accepted only as an app path (`//host` or backslashes refused).

## 5. Remaining limitations (honest list)

- **Rule-written titles and hooks still read like templates** ("X: What Most Videos Get Wrong", "The X Question
  Nobody Answers"). They are labelled suggestions. Better wording needs the Claude button (paid, on press only).
- **Rule titles are English** even for Spanish or German research; the topic and references stay in their language.
- **Ties in the phrase engine aren't fully deterministic**: two runs on the same demo data can choose "Lever action
  rifle suppressor" or "... suppressor height". Both are real shared wording; the day's list is stored, so a
  creator sees one stable list per day.
- **Two channels in the same group can get the same recommendations** when their uploads don't differ enough.
- Monitoring is pressed or scheduled collection, never real time. Scheduled watching needs a Windows task you add.
- Content gaps and daily ideas match words, not meaning; a gap is a lead, not demand. No embeddings stored.
- OAuth own-channel analytics: unchanged, still waiting for your Google consent; not used by Phase 4 yet.
- Cloud browser E2E could not run: this workspace can't download Chromium (blocked by the environment). The new
  e2e step "phase 4" is written in `scripts/e2e_browser.py` for your PC.
- `backend/tests/test_ai_provider_failures.py` was not run in the cloud (it needs the optional `anthropic` package,
  which I didn't install here). It runs on your PC with the full suite.

## 6. Regression results (cloud)

| Run | Result |
|---|---|
| Baseline before Phase 4 at fe1fdcb, Python 3.13 | 1143 passed, 3 skipped |
| Final, Python 3.13.18 | **1196 passed, 3 skipped**, 0 failed |
| Final, Python 3.12 | **1196 passed, 3 skipped**, 0 failed |
| Phase 4 tests | 3 new files, 53 tests (all in the totals above): scheduler (11), alerts (4), watchlist (3), uploads (1), migration and CLI (2), daily ideas on 7 unrelated niches incl. Spanish and a new channel, keyword families, content gaps, export, pages, tester limits |
| HTTP crawl, real uvicorn server, demo database | 120 page loads (40 pages x no group / firearms / technology), 0 errors, 0 server errors |
| Schema drift (models = migrations) | pass |

One existing test was changed on purpose: the main menu now has 19 sections instead of 15
(`test_nav_has_exactly_the_main_sections_and_keeps_every_page`).

## 7. Windows browser acceptance

**Not done.** It needs your PC: make the worktree and run `..\yt_niches_phase4\scripts\phase4\setup_dev.ps1` (docs/PHASE4_DEV_SETUP.md), then I drive your Chrome (Claude in Chrome) on
http://127.0.0.1:8040 against the isolated copy. Checklist prepared: configure a watchlist, pick a channel, switch
creator profiles, set schedules, review competitor uploads, open daily recommendations and their evidence, save an
idea, open alerts and mark read, export, refresh, Back/Forward, phone width, console and network errors.

## 8. Screenshots

None from the cloud (no browser). Screenshots come from the Windows run and the e2e step.

## 9. Scheduler verification (cloud, fake API)

Off by default (`cli watch-run --check` exits 3, "scheduled watching: off"); refuses to switch on with 0 units or more
than your daily budget; allowance checked before any call (0 API calls when it doesn't fit); today's budgets checked;
second run refused while one runs; a run left running 7 h is marked failed and no longer blocks; 3 failures in a row
pause the item and add an alert; Stop ends after the current item; a search run within 20 h isn't repeated (0 calls);
another group's item is never run; no AI function is reachable (tests fail if one is called).

## 10-11. API and AI budget

- No YouTube quota and no Claude call was used in Phase 4. No live test was run.
- Your AI ledger is on your PC (`data\ai`), so I couldn't read it from the cloud. The last reported testing spend was
  $0.5054 of the $5 allowance; nothing was added. Read it on the AI settings page before any new paid test.
- Paid AI stays: Haiku economy, Sonnet standard, Opus off, $5/day, $20/month, no automatic escalation. Phase 4 adds no
  paid path; Daily Ideas link to the existing budgeted button.

## 12. Before and after for a creator

| Task | Before | After |
|---|---|---|
| "What should I make next?" | Type an input on Research, open Next-Level Ideas, read 5 ideas, judge repeats yourself | Open Today: 3 ideas that skip what you saved, dismissed or saw in the last two weeks |
| "Did my competitors post?" | Open each channel page after a collection | Competitor Uploads by window, with "new since you looked", and an alert per new upload |
| "Is my research still fresh?" | Check run dates on the niche refresh page | Watchlist freshness badges, stale alerts, failure alerts |
| "Which keywords belong together?" | Read one flat suggestion list | Families with observed and generated apart; save one as a list |
| "What haven't I covered?" | Content Opportunities per topic | Content Gaps for the whole group, plus series to continue and unpublished ideas |
| "Give me my work in a file" | `cli export` in a terminal | Download CSV/JSON or print, from the browser |

Time saved, estimated (not measured): the daily look moves from several page visits and manual repeat-checking to
one page; checking a few competitors moves from one page per channel to one list.

## 13. Daily idea samples (cloud, made-up test data; not your data)

Unrelated niches from `test_phase4_ideas_gaps_export.py` (each research group sees only its own):

- History: Roman legion · Roman empire · Medieval castle
- Travel: Japan rail pass · Solo female travel
- Business: Index fund investing · Personal finance · Email marketing
- Fitness: Home workout · Pull up progression · Mobility routine
- Gardening: Container gardening · Raised bed soil · Companion planting
- Spanish cooking: Receta de pollo · Tortilla de patatas · Paella de mariscos
- Brand-new channel with no uploads and no competitors: no recommendation (nothing to build on), and Content Gaps
  says so instead of inventing topics.

Demo database (`backend/tests/demo_data.py`), firearms group, Survival Pulse Zone:
"Lever action rifle suppressor" with the title suggestion "Lever action rifle suppressor: What Most Videos Get Wrong",
2 reference videos from 2 demo channels, overlap "Similar wording in your uploads: 'Lever action rifle for
beginners' (partial)". Technology, FuturesTech: one idea on drone night flights.

## 14. Monitoring and alert examples (message formats from the cloud tests; times are illustrative)

- Upload alert: "Rifle Bench published a video on 2026-12-19 10:12 UTC; it was collected on 2026-12-19 13:12 UTC."
- Research alert: "4 new stored result(s) for keyword "survival knife" (collected ...)."
- Failure alert after the third failure: "Collecting ... failed ...: ... It is paused now; resume it when the cause is
  fixed."
- Stale: "Research for "survival knife" is stale: 9 days old. Run it when you have quota to spare, or pause it."

## 15. Competitor comparison

Public-page benchmark: `COMPETITOR_BENCHMARK.md` in this folder (UTubeRadar, NexLev, vidIQ, TubeBuddy, Viewstats,
YouTube Studio; unreachable or sign-in features marked externally unverified). Parity update:
`docs/audit/2026-12-18-windows/COMPETITOR_PARITY_WINDOWS.md`, section "Update after Phase 4". Baselines unchanged
(UTubeRadar 23, NexLev 9, vidIQ 24); implemented percentages unchanged (78% / 67% / 35%) because Phase 4 deepens rows
that already counted; browser and real-data columns wait for the Windows run. TubeBuddy and Viewstats rows are
reported separately there.

## 16-17. Requirements matrix and tracker

`docs/REQUIREMENTS_MATRIX.md` (Phase 4 rows) and `docs/DEVELOPMENT_TRACKER.md` (section "Phase 4").

## 18. Private beta compatibility

- Tester copies: Phase 4 pages open; local saves allowed (watch items without saved searches, alerts read/dismiss,
  daily picks, families). Run, scheduled watching and Stop are refused (403) and hidden; "Write with Claude" is hidden.
- The private beta keeps running its own commit; nothing was deployed. Deploying Phase 4 later needs the migration
  `d8f0a2c4e6b8` on each tester copy (after a backup), which is why it waits for your approval.
- No change to the ngrok scripts, router, authentication or owner-only routes.

## 19. Deployment requirements (when you approve, not now)

1. Windows acceptance on the dev copy passes.
2. Back up `data\yti.db`, migrate to `d8f0a2c4e6b8`, restart port 8000.
3. Back up and migrate each tester copy, restart them (start_testers.ps1).
4. Optional: scheduled watching (switch on with an allowance) and a Windows task for `cli watch-run`.

## 20. GO / NO-GO

- **Cloud build and regression: GO** for your Windows acceptance.
- **Private beta deployment: NO-GO** until the Windows visible-browser acceptance and the real-data checks on the
  isolated copy pass, and you approve the merge.
