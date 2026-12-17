# Master execution tracker

Requirement-by-requirement status, with file, commit and evidence for each: `docs/TRACEABILITY_MATRIX.md` (17 Dec review, section 6).

Source: `docs/MASTER_EXECUTION_PROMPT_2026-12-16.md` (your 16 Dec prompt, saved word for word).
Branch `claude/phase-a`. Updated after each milestone. The capability matrix in `REQUIREMENTS_MATRIX.md`
and the owner steps in `REMAINING_WORK_PLAN.md` are kept; this file is the requirement inventory.

## Statuses (from section P0 of the prompt)
- **VERIFIED**: implemented and verified on your Windows PC (your output).
- **BUILT**: implemented, covered by mocked tests in the cloud, not yet run live on your PC.
- **PARTIAL**: some of the requirement exists; what is missing is named.
- **NOT BUILT**: nothing yet.
- **MANUAL**: works when you record the evidence yourself; never labelled automated.
- **EXTERNAL**: blocked by an outside approval (Google, a paid provider).
- **OWNER**: blocked by a step only you can take.
- **DEFERRED**: deliberately not built now (local LLM, by your section 17).

## Scoring method (section E)
Every row below counts once. No weights, no estimates.
- *Built share* = (VERIFIED + BUILT + MANUAL) ÷ (all rows − DEFERRED). PARTIAL counts 0.5.
- Mapping to the 16 Dec (b) prompt's classes: VERIFIED = complete and tested (live); BUILT and MANUAL =
  implemented, verified only by automated mocked tests; PARTIAL = partial; NOT BUILT = missing;
  EXTERNAL = blocked externally; OWNER and DEFERRED = deferred or waiting on you.
- *Live share* = VERIFIED ÷ (all rows − DEFERRED − EXTERNAL).
- Adding tests or fixing defects does not change either share; only a row changing status does.
- Final acceptance (section 13) is a separate yes/no per scenario A–H, never a percentage.

## Inventory

| # | Requirement (prompt section) | Implementation | Status | Missing / next |
|---|---|---|---|---|
| 1 | Owned channels fixed: Survival Pulse Zone, The Survival Legacy, FuturesTech; never competitors (P1) | `channel_profiles.json`, ownership lock in `add-channel`, classification refuses owned IDs | VERIFIED | — |
| 2 | Groups separate: firearms-survival vs technology unless you ask (P1) | group isolation in compare, opportunities, keyword lists, briefs, export | BUILT | live check per group |
| 3 | Database, migrations, backup first, restore-test (P1) | `backup`, `restore-test`, migrations to `f1b3d5e7a9c2` | VERIFIED on your PC to `f1b3d5e7a9c2` (16 Dec 23:21, backup first, restore-test of the new backup PASS) | — |
| 4 | Independent niche research without an owned channel (P2) | `research workflow`, `/research-workflow`, MCP `get_research_workflow` | BUILT | — |
| 5 | Emerging channels found by saved searches with created date, ranges (P2) | discovery + filters (language, created range, subscriber/video ranges) | BUILT | — |
| 6 | Emerging-channel categories: newly discovered, recently created, small, recently active, verified growing, insufficient growth evidence (P2) | six categories per channel with windows you choose (page, MCP); "not set" is never "no"; "verified growing" always unavailable while derived metrics are off | BUILT | your look on real discoveries |
| 7 | Growth figures / "fast-growing" (P2) | refused by design | EXTERNAL | Google derived-metrics approval |
| 8 | Competitor research per group: compare, uploads, review history (P3) | compare within group, uploads collected | BUILT | — |
| 9 | Competitor notes, tags, profile, history (P3) | notes, profile, classification history (existing), your tags per group with filter, logged in history, exported; owned channels refused | BUILT | your use on real competitors |
| 10 | "Competitor not covering a topic is not proof of demand" (P3) | opportunity support label returns "hypothesis" for coverage-only evidence; since the Bug A fix, evidence must resolve to stored records of the group, or it counts for nothing | BUILT | — |
| 11 | Keyword workspace: seeds, related, long-tail, clusters, intent, saved lists, compare lists (P4) | keyword lists (milestone 1): kinds, cluster, intent, compare, CLI, page, MCP read | BUILT | — |
| 12 | Keyword search results per market, dated (P4) | YouTube search runs per market | VERIFIED on your PC | Day 1 15 Dec; Day 2 passed 17 Dec 11:57 PKT on db0e47a (24 passed, 0 failed, 46 units). Query #1 has dated results from 2 separate runs, but its second run was 16 Dec 16:18 PKT in an earlier Day 2 try; on 17 Dec no query was due, so no search ran that day |
| 13 | Markets US, UK, CA, AU, NZ, IE, DE, AT, CH (P4) | market list | BUILT | — |
| 14 | Search volume, difficulty (P4) | not built; you may record what a tool showed, with source | EXTERNAL | Google Ads API Basic |
| 15 | Trends with evidence (P4) | manual Trends readings with source | MANUAL | Trends API alpha |
| 16 | Provider status: configured, authorized, connected, last verified call, observed/estimated/relative/unavailable (P4) | configured / authorized / connection / last verified call / data kind, source, markets, limits; your own recorded readings shown apart; each Google connector's state and the reason it is off (page, CLI, MCP) | BUILT | your PC shows real call dates |
| 17 | Audience problems with source links; a question mark is not proof (P5) | owner-recorded problems, Claude can't record | MANUAL | — |
| 18 | Viewer questions from comments (P5) | switch, off by default | BUILT | — |
| 19 | Opportunities with 12 parts (P6) | milestone 1: audience, intent, gap, angle, market relevance, limitations, evidence, brief link | BUILT | — |
| 20 | Opportunity create/compare/save/review/accept/reject/used/history/evidence updates/link to brief (P6) | milestone 1 | BUILT | — |
| 21 | Claude MCP research expert, 10-section brief (P7) | MCP tools + skill, `report_sections` | BUILT | MCP inside Claude on Windows |
| 22 | 7 titles each with hook, angle, problem, audience, evidence, reason, differentiation, structure, limitations; fewer than 7 = incomplete (P7) | milestone 1 adds the detail fields and a missing-detail list | BUILT | — |
| 23 | Saved research: review, approve/reject, mark titles used, feedback, published-video link, export (P7) | milestone 1 per-title review (owner only) + export v3 | BUILT | — |
| 24 | Own analytics via OAuth, DPAPI, off by default (P8) | Reporting API behind flag, DPAPI fail-closed | BUILT | your sign-in per channel |
| 25 | One owner setup guide for the three channels (P8) | `OWN_ANALYTICS_SETUP.md`: one staged list for all three channels, each step marked by kind (database write, your browser, your configuration, sign-in, quota) | BUILT | you follow it |
| 26 | Daily automation with retries (P9) | `run_daily`, retries 13:30 / 19:00 | VERIFIED on your PC (manual run; retries not exercised) | 055fc2a, 17 Dec 15:09 PKT: backup yti-20261217-150953.db first, daily run #4 succeeded, 20 PASS, 0 FAIL; the Day 2 daily job on db0e47a also succeeded. Unattended runs need Task Scheduler (row 29) |
| 27 | Job statuses success / partial / failed / skipped (P9) | succeeded / partial / failed / skipped (skipped runs recorded with the reason, never counted toward the 3-a-day limit) | BUILT | your manual daily run |
| 28 | Daily report (P9) | "Daily run report" with all 12 sections, saved with each run, shown on Research Reports; next actions only from failures and missing evidence | VERIFIED on your PC (built and compared; content not yet read by you) | Day 2 on db0e47a: report #10 built 17 Dec 11:57 PKT and says what changed since Day 1 |
| 29 | Task Scheduler commands only, never registered by Claude (P9) | `register_task.ps1` | OWNER | manual daily run passed 17 Dec 15:10 PKT, so it is now unblocked; registering waits for your separate yes |
| 30 | Dashboard pages, empty states, help per page (P10) | 26 pages with help (topic comparison added 16 Dec) | BUILT | browser look on your PC |
| 31 | Functional browser tests (P10) | status-code checks; optional Playwright test file; the cloud cannot download a browser (tried 17 Dec: Playwright download refused, no browser package) | PARTIAL | your browser look on Windows, `docs/BROWSER_CHECKLIST.md` |
| 32 | Security: no keys/tokens exposed, MCP writes off by default, raw figures refused (P11) | `_writes_allowed`, `raw_figures`, redaction in logs | BUILT | — |
| 33 | Google derived-metrics application prepared, never submitted (P11) | `GOOGLE_DERIVED_METRICS_APPLICATION.md` | OWNER | you fill blanks and submit |
| 34 | Public privacy page (P11) | `public_site/` | OWNER | you publish it |
| 35 | Backup/export/import completeness (P12) | export v3: briefs + title reviews, keyword evidence, opportunities + history, keyword lists | BUILT | dry-run import of v3 on your PC |
| 36 | Acceptance scenarios A–H (P13) | `scripts/acceptance.py` prints A–H with the kind of proof each needs; F and H are never passed by the script | BUILT | your run; results go in `FINAL_ACCEPTANCE_REPORT.md` |
| 37 | Docs and handover (P14) | section 15 files plus USER_GUIDE, DAILY_AUTOMATION_GUIDE, BACKUP_GUIDE, SECURITY, KNOWN_LIMITATIONS, EXTERNAL_APPROVALS_CHECKLIST, TROUBLESHOOTING, WINDOWS_PROCEDURE | BUILT | you read them; correct anything that doesn't match your PC |
| 38 | Windows validation with zero failures | `validate.ps1` | VERIFIED on your PC | 61b654f, 16 Dec: 534 passed, 1 skipped, 0 FAIL; 055fc2a, 17 Dec 13:50: 628 passed, 1 skipped, 19 PASS, 0 FAIL |
| 41 | Compare two research topics of one group (original prompt) | `/topics/compare`, MCP `compare_research_topics`; refuses topics of different groups | BUILT | your look on real topics |
| 42 | Emerging channels by sub-niche; MCP upload-recency filter (P2) | `candidate_subniche` filter on page and MCP, `uploaded_on_or_after` in MCP | BUILT | — |
| 43 | Every MCP tool covered by a test; refused write over the real stdio transport (P7, P11) | 41 tools; a test found and fixed an owned channel listed as a reference channel | BUILT | MCP inside Claude on Windows |
| 44 | Audience questions no upload of yours answers yet (P5) | `/audience?unmatched=1`, MCP `list_unmatched_audience_questions`; word match only, labelled so | BUILT | your look on real comments |
| 45 | Provider-independent connector boundary for Trends and Keyword Planner (external connectors section) | `services/connectors.py`: validation, source labels, refusal of "YouTube search volume" labels; both connectors off, no endpoint calls | BUILT | access from Google, then a real connector |
| 46 | Briefs never promise views, virality or income; all 10 report headings checked (P7, section 7) | save refuses promise sentences; missing headings listed on the brief | BUILT | — |
| 47 | Outside testers through ngrok without owner rights (17 Dec release prompt, section 8) | tester mode: password (12+ characters), look-only, admin pages and API closed, own privacy acceptance, no database path shown, lockout after 10 wrong passwords; refuses to switch on while the dashboard uses your own `data/yti.db` (a separate tester database is needed); off unless `.env` turns it on; `docs/TESTER_ACCESS.md` | BUILT | not yet tried through a real tunnel; needs your approval to open one |
| 48 | Database safety in validation (17 Dec release prompt, section 4) | `validate.py`: SHA-256 of the database (+ -wal, -journal) before and after the read-only stages, read-only legacy niche check, 30-day rule preview on a throwaway copy, backup clean-up preview from file names only | VERIFIED on your PC | 055fc2a, 17 Dec 13:50: SHA-256 same before and after, legacy check read 4 niches from a copy, 30-day preview found nothing expired, backup preview: 0 to delete, 8 to clean |
| 49 | Dashboard menu with exactly 15 sections (17 Dec platform prompt) | Overview, My Channels, Competitors, Discover Channels, Video Research, Keyword Research, Topic Research, Audience Research, Content Opportunities, AI Research Assistant, Video Ideas, Saved Research, Reports, Automation, Settings; every other page under "More tools"; page titles renamed to match | BUILT | your look in a browser |
| 50 | Onboarding path: channel, proof it's yours, niche, audience and markets, competitors, research, recommendations | 7 steps on Start here, each read from stored data and linked to its page; Google sign-in stays optional and off | BUILT | your look in a browser |
| 51 | AI Research Assistant in the dashboard, provider-independent (17 Dec platform prompt) | `/assistant`; rules by default (no AI, no cost); Claude only when enabled in `.env` with a key, SDK installed, not paused and inside daily/monthly dollar limits checked before sending; structured output, server-side fallback, timeout, retries, plain errors, usage file; only your own words sent unless YouTube data sharing is turned on; every brief checked for 7 titles, promises and copied titles; `docs/AI_ASSISTANT.md` | BUILT | tested with a fake client only; no real Claude call until you add your key and turn it on |
| 52 | AI cost control and token use (17 Dec engineering directive) | `services/ai_finops.py`: no model call outside the assistant (tested on 14 pages), model tiers with Sonnet 5.5 as the default for briefs and step-down to Haiku 5.5 when the budget is short, Opus only when you allow it; input limit with fixed trimming order; worst-case reservations under a file lock, concurrency limit, stale-hold expiry, error breaker; brief cache with versioned key, 72 h life and single-flight; cache and token use recorded with a price version; MCP answers measured and capped at 120 KB; free benchmark `scripts/ai_benchmark.py` on a copy of the database; `docs/AI_COST_CONTROL.md` | BUILT | fake-client and fixture tests only; real token use, pass rate and timing need your key and briefs; benchmark on your own data |
| 39 | Local LLM (section 17) | exists, off | DEFERRED | — |
| 40 | RPM, revenue, demographics of other channels | refused, no public source | DEFERRED | — |

## Counts after your Day 2 and manual daily run (17 Dec)
Your evidence, each tied to the commit it ran on: Day 2 live check on db0e47a (17 Dec 11:57 PKT, 24 passed,
0 failed), `-SkipTests -LiveCheck` and `-SkipTests -DailyRun` on 055fc2a (17 Dec 15:05 and 15:09 PKT, 18 and
20 PASS, 0 FAIL, database SHA-256 unchanged by the read-only stages). Rows 26 and 28 became VERIFIED; row 12
lost "(Day 1 only)". VERIFIED 7, BUILT 35, MANUAL 2, PARTIAL 1, EXTERNAL 2, OWNER 3, DEFERRED 2. Total 52.

- Built share = (7 + 35 + 2 + 0.5) ÷ 50 = 89% (unchanged; this was built already).
- Automated validation: 44 of 50 rows (88%).
- Live share = 7 ÷ 48 = 15%.
- Business vision: unchanged at 15%. Day 2 discovery had no query due, so "daily discovery" stays at Day 1
  only, and the daily run is not unattended until Task Scheduler is registered.

## Counts after AI cost control (17 Dec)
Row 52 added, BUILT (fake-client and fixture tests only). VERIFIED 5, BUILT 37, MANUAL 2, PARTIAL 1,
EXTERNAL 2, OWNER 3, DEFERRED 2. Total 52.

- Built share = (5 + 37 + 2 + 0.5) ÷ 50 = 44.5 ÷ 50 = 89%.
- Automated validation: 44 of 50 rows (88%).
- Live share = 5 ÷ 48 = 10%. It went down from 11% only because a new row exists and hasn't run live.
- Business vision: unchanged at 15%.

## Counts after the AI assistant, menu and onboarding work (17 Dec, 0861ccc)
Rows 49, 50, 51 added, all BUILT (mocked or fake-client tests only). VERIFIED 5, BUILT 36, MANUAL 2,
PARTIAL 1, EXTERNAL 2, OWNER 3, DEFERRED 2. Total 51.

- Built share = (5 + 36 + 2 + 0.5) ÷ 49 = 43.5 ÷ 49 = 89%.
- Automated validation: 43 of 49 rows (88%). 646 tests pass on Python 3.12 (without the anthropic package)
  and 3.13.
- Live share = 5 ÷ 47 = 11%.
- Business vision: unchanged at 15%. The assistant moves "Claude briefs with 7 titles from real evidence" only
  after it runs on your data.

## Counts after your Windows run of 055fc2a (17 Dec 13:50)
Row 48 became VERIFIED. VERIFIED 5, BUILT 33, MANUAL 2, PARTIAL 1, EXTERNAL 2, OWNER 3, DEFERRED 2. Total 48.

- Built share = (5 + 33 + 2 + 0.5) ÷ 46 = 88%.
- Live share = 5 ÷ 44 = 11%.
- Business vision: unchanged at 15% (Technology discovery is on your data, but Day 2 and the daily run are not yet).

## Counts after the 17 Dec release work
Rows 47 and 48 added, both BUILT (mocked tests only). VERIFIED 4, BUILT 34, MANUAL 2, PARTIAL 1, EXTERNAL 2,
OWNER 3, DEFERRED 2. Total 48.

- Built share = (4 + 34 + 2 + 0.5) ÷ 46 = 40.5 ÷ 46 = 88%.
- Automated validation: 40 of 46 rows (87%).
- Live share = 4 ÷ 44 = 9%. It went down only because two new rows exist and neither has run live.
- Business vision: unchanged at 15%.

## Counts after the 16 Dec (b) gap audit
The earlier "after your Windows run" counts were wrong: the table itself had BUILT 26 and PARTIAL 1, not
BUILT 29 and PARTIAL 2, so that built share was 85.5%, not 95%. Corrected here, with rows 41–46 added
(the gap audit found them; they were requirements of the original prompt not listed before).

VERIFIED 4, BUILT 32, MANUAL 2, PARTIAL 1, EXTERNAL 2, OWNER 3, DEFERRED 2. Total 46.

- Built share = (4 + 32 + 2 + 0.5) ÷ 44 = 38.5 ÷ 44 = 88%.
- Live share = 4 ÷ 42 = 10%. It went down from 11% only because six new rows exist and none has run live.

### The four separate numbers asked for on 16 Dec (b)
1. **Implementation**: 88% (built share above).
2. **Independent automated validation**: 38 of 44 rows (86%) have their implemented part covered by
   automated tests that pass on Python 3.12 and 3.13 in the cloud. These tests use in-memory databases and a
   fake YouTube API; they are not live. Row 31 (browser tests) is not covered.
3. **Live Windows and API validation**: 10% (live share above). Only rows 1, 3, 12 (Day 1) and 38 are proven
   by your output.
4. **Original business vision**: 15%, scored on ten capabilities you asked the product to deliver, each counted
   1 when proven on your real data, 0.5 when partly proven, 0 otherwise:

| Capability | Proven on your data? | Score |
|---|---|---|
| Your three channels kept owned, never competitors | yes (acceptance on a copy of your database) | 1 |
| Daily discovery of emerging channels per group | Day 1 only | 0.5 |
| Competitor research per group | no | 0 |
| Keyword demand (volume, difficulty) | blocked: Google Ads Basic access | 0 |
| Trends with evidence | manual only; Trends API alpha not granted | 0 |
| Verified growth of other channels | blocked: derived-metrics approval | 0 |
| Your own channel analytics | no (sign-in not done) | 0 |
| Audience problems from real comments | no | 0 |
| Claude briefs with 7 titles from real evidence | no | 0 |
| Daily automation running unattended | no (manual daily run, then Task Scheduler) | 0 |

1.5 ÷ 10 = 15%. This number moves only when you run things on your PC or Google grants access.

## Counts after your Windows run of 61b654f (as first written; corrected above)
VERIFIED 4, BUILT 29, MANUAL 2, PARTIAL 2, EXTERNAL 2, OWNER 3, DEFERRED 2. Total 40.

- Built share = (4 + 29 + 2 + 2×0.5) ÷ 38 = 36 ÷ 38 = 95%.
- Live share = 4 ÷ 36 = 11%.

Row 38 became VERIFIED: your PC ran the whole suite with zero failures. This proves the code runs on
Windows; it proves nothing yet about research results.

## Counts after milestone 3 (history)
VERIFIED 3, BUILT 29, MANUAL 2, PARTIAL 2, EXTERNAL 2, OWNER 4 (incl. row 38), DEFERRED 2. Total 40.

- Built share = (3 + 29 + 2 + 2×0.5) ÷ 38 = 35 ÷ 38 = 92%.
- Live share = 3 ÷ 36 = 8% (unchanged: nothing new has run on your PC or against a real API).

Rows 25, 36 and 37 became BUILT. Writing docs moves only the built share; it proves nothing about
research quality. The remaining PARTIAL rows are 3 (migration on your PC) and 31 (browser tests,
which can't run here).

## Counts after milestone 2 (history)
VERIFIED 3, BUILT 26, MANUAL 2, PARTIAL 5, EXTERNAL 2, OWNER 4 (incl. row 38), DEFERRED 2. Total 40.

- Built share = (3 + 26 + 2 + 5×0.5) ÷ 38 = 33.5 ÷ 38 = 88%.
- Live share = 3 ÷ 36 = 8% (unchanged: nothing new has been run on your PC or against a real API).

Milestone 1 was 82% built, 8% live. The built share rose because five requirements (rows 6, 9, 16, 27, 28) now
exist in the code, not because tests were added. Neither number is a promise of when work finishes.

## Counts after milestone 1 (history)
VERIFIED 3, BUILT 21, MANUAL 2, PARTIAL 10, EXTERNAL 2, OWNER 4 (incl. row 38), DEFERRED 2. Total 40 (rows 1–40; row 12 counted VERIFIED).

- Built share = (3 + 21 + 2 + 10×0.5) ÷ 38 = 31 ÷ 38 = 82%.
- Live share = 3 ÷ 36 = 8%.

These two numbers replace the earlier "technical ~88% / live ~25%" estimates, which used a different, less
strict method. Neither is a promise of when work finishes.
