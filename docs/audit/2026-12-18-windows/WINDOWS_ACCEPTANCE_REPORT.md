# Final Windows acceptance test and private-beta release report (18 Dec 2026)

Owner's PC: Windows 11 Home, Python 3.12 (.venv), Chromium through Playwright (headed) and the desktop app's
built-in browser pane. Repo `D:\!Zain\yt_niches`, branch `claude/magical-ritchie-t8iy3l`.

## 1. What was tested

| Item | Value |
|---|---|
| Audited base commit | `cb22e18` (Private beta audit: 13 bug fixes, browser audit script, reports) |
| Final code | `cb22e18` + the fixes in BUG_REPORT_WINDOWS.md, committed on the same branch (commit id in the commit message of this report) |
| Owner database | `data\yti.db`, never written by a test. SHA-256 before and after: `181A6019…D011C1` (identical); last write 17:44, before testing began |
| Backups | `data\backups\yti_backup_20261218_audit.db` (sqlite backup API, integrity ok, 183 channels) |
| Isolated copies (kept for review, not deleted) | `data\audit_copy.db` (my hands-on browser checks; holds evidence #1 and idea #1 I created), `data\audit_final_run1.db` (first final audit), `data\audit_final.db` (final audit) |
| Servers | 8000: owner's normal dashboard (his .env). 8010 and 8011: copies, started with no YouTube key, AI off, provider "rules", no Anthropic key, local LLM off, own analytics off, automation discovery off (`logs\windows_acceptance\start_*audit_server.ps1`) |
| Paid calls | None. No YouTube quota used, no AI credits used, no ngrok, no merge |

Real data shape: 2 research groups, 6 niches, 9 saved searches (Firearms: glock, pcp air rifle review, survival gear
review, crossbow hunting; Technology: amzaon, best smartwatch 2026, ai gadgets 2026, beste smartwatch 2026; no group:
walmart), 225 search hits, 367 videos, 183 channels, 0 topics.

## 2. Results

| Run | Result | Log |
|---|---|---|
| pytest at `cb22e18`, before any fix | **1021 passed**, 0 failed, 0 skipped (884 s) | logs\windows_acceptance\pytest_initial.txt |
| pytest mid-run (fixes up to the opportunity form) | **1059 passed** (802 s) | pytest_midrun.txt |
| pytest at the final code | **1062 passed**, 0 failed, 0 skipped (696 s) | pytest_final.txt |
| New tests added | 32 (test_windows_acceptance_2026_12_18.py) + 9 (test_ai_provider_failures.py) | |
| `scripts\e2e_browser.py --headed` (demo DB, own port) | run 1: 239/241; run 2: 240/241; **run 3: 250 passed, 0 failed** | data\e2e_windows_final\report.md |
| `scripts\audit_browser.py --headed` on the real-data copy | run 1 (cb22e18): 55 PASS / 34 FAIL / 1 PARTIAL; run 2 (checker fixed): 87 / 2 / 1; final run 1: 88 / 1 / 1; **final: 89 PASS, 0 FAIL, 1 PARTIAL** | data\audit_final\report.md, 89 screenshots |
| Hands-on checks in the visible browser pane | country filter, one-input research, keyword side by side, keyword evidence, video idea, group isolation, sidebar, Ideas, refresh history, did you mean | screenshots in this folder |

### What the e2e failures were (all in the test script, none in the app)
- `/research` logged a 404: the app had **no favicon**, so every first visit logged a console error. Fixed in the app
  (inline icon) with a test.
- Tester mode, no password and wrong password: headed Chromium aborts a rejected Basic login with
  `ERR_INVALID_AUTH_CREDENTIALS` instead of showing the 401 page (headless shows it). The script now reads the status
  through Playwright's request API; all 10 tester checks pass (401, 401, 200, five 403s, path hidden, save blocked).

### The remaining PARTIAL
NC-17 "Technology channels language=de": 0 rows, 0 wrong. Correct: in the real data 175 of 183 channels declare no
language (7 en, 1 hi), so a German-language filter has nothing to return. A data limit, not a bug.

## 3. Retest of earlier bugs on real data (Technology and Firearms / Survival)

| Bug | Real-data result | Evidence |
|---|---|---|
| Video Lab server errors | PASS: 27 window/group/invalid-input combinations per niche, no 500 | BUG-VL ×2, VL-W7…VL-W365 (every row inside its window) |
| BUG-04 / OPEN-02 country filters | PASS: Discover Channels, niche Channels and now Video Lab return only the chosen country; `unknown` returns only blank-country channels | NC-10, NC-11, NC-FORM-US, DC-COUNTRY2; pane: Technology Video Lab 66 → 30 rows for US, all 25 channels US in the DB |
| BUG-01 one-input research uses discovered channels | PASS: "ai gadgets 2026" lists 15 channels and 23 videos from the stored search | OI-AIG (now data-driven), OI-AIG-V |
| F11 Ideas uses existing evidence | PASS: Technology 3 of 3 searches, 67 videos from 58 channels; Firearms 3 of 3, 75 videos from 56 channels; 21 observed keywords | F11-technology, F11-firearms-survival |
| F12 sub-niche status | PASS: every status matches the group's saved searches (Gadget reviews researched; Future tech, Smart home not; Airguns, Crossbows, Survival gear researched; Firearms reviews not, by design) | F12 |
| F13 HTML entities | PASS: no `&amp;`, `&#39;` or `&quot;` in rendered text | F13 |
| BUG-05 / GI research groups isolated | PASS after fix W-01 (remembered input crossed groups) and W-11 (Topics empty-state example said "PCP air rifle" under Technology) | GI-tech, GI-gun |
| BUG-02 navigation keeps the group | PASS | GN-* (4) |
| F14 refresh history per niche | PASS: per-niche result counts match the database | F14-counts and both refresh pages |
| BUG-06 quota wording, BUG-12 live-search offer | PASS ("ai gadgets 2026" offered as typed) | BUG-12 |
| BUG-03 / OPEN-01 niche researched elsewhere | PASS | OPEN-01 |
| BUG-09, BUG-11, BUG-13, UX1 | PASS in pytest and e2e (tester checks) | |

## 4. Creator-facing fixes (Section 5)

All in BUG_REPORT_WINDOWS.md with proof. In short: Video Lab country filter (OPEN-02); clean keyword phrases and
sub-niche wording (OPEN-04); input panels open when empty (OPEN-05); one toggle form per channel (OPEN-06); a
plain five-field idea form with no command line (OPEN-08); a grouped sidebar that keeps all 15 creator pages and
folds 8 extra tools and 3 owner-admin pages; forms that keep what was typed after an error (ideas, keyword
evidence); spelling help ("smartwach" → smartwatch, "crosbow" → crossbow).

Phrase quality on real data, before → after (Technology "ai gadgets 2026" and smartwatch searches): removed "ai
gadgets can", "gadgets can actually", "can actually buy", "actually buy 2026", "gadgets feel", "skills smart idea",
"smart idea useful", "im vergleich", "worth buying", lone "actually", "feel", "cool", "genius", "killer", "buy 2026",
"under". Kept: tech, amazon, gifts, ai amazon gadgets, amazon gadgets, smartwatches 2026, cool tech, tech gadgets,
smartwatches. Still weak: "smart idea", "pcp air", "crossbow hunt", "72 caliber" (P3, W-06).

AI provider errors and network failures: 9 tests with the real `anthropic` 2.22 exception classes (connection error,
timeout, 500, 401, 403, OSError, 429 with retries, client creation failure, and the page itself). Every case falls
back to the free rules brief with 7 titles and evidence, says what happened in plain words, never shows the key,
writes exactly one usage row, releases the budget reservation, charges worst case only for ambiguous errors and $0
for rejected ones, and caches nothing. No real API call was made.

Keyword side by side: "best smartwatch 2026" (US) against "beste smartwatch 2026" (DE) shows 23 and 21 channels,
matching the 25 stored hits of each search (23 and 21 distinct channels in the database); CNET, Mike O'Brien and
3 others appear in both. Keyword evidence: saved a Google Trends record in the copy, shown under its source type,
never added to other types. Report export: `export-user-data` wrote a 13 KB JSON of the owner's own records from the
copy, with no YouTube API data; there is no export button in the dashboard (W-10).

## 5. Feature counts

Baseline: the 110-entry table in docs/audit/2026-12-18/FINAL_EXECUTIVE_SUMMARY.md (B). One status moved in this
run: C8 keyword suggestions went from PARTIAL (junk phrases, OPEN-04) to implemented. The Video Lab country filter
completes U18, which was already counted as implemented.

| Group | Total | Implemented | Partial | Missing | Policy restricted | Deferred |
|---|---|---|---|---|---|---|
| Custom (owner's own) | 13 | 12 | 1 | 0 | 0 | 0 |
| UTubeRadar (original 23) | 23 | 15 | 6 | 0 | 1 | 1 |
| NexLev (original 9) | 9 | 6 | 0 | 0 | 3 | 0 |
| vidIQ (catalogue) | 24 | 6 | 5 | 3 | 4 | 6 |
| Other app pages | 24 | 24 | 0 | 0 | 0 | 0 |
| AI | 4 | 3 | 1 | 0 | 0 | 0 |
| Local ML | 3 | 1 | 0 | 0 | 1 | 1 |
| Admin and operations | 4 | 3 | 1 | 0 | 0 | 0 |
| Future SaaS | 6 | 1 | 0 | 0 | 0 | 5 |
| **All** | **110** | **71** | **14** | **3** | **9** | **13** |

Not counted as features: the dashboard export button (export exists as a command only, W-10).

## 6. Competitor parity

COMPETITOR_PARITY_WINDOWS.md. Implemented / browser-verified / real-data-verified (weighted):
UTubeRadar 78% / 78% / 76% (in scope 86% / 86% / 83%); NexLev 67% / 56% / 50% (in scope 100% / 83% / 75%);
vidIQ 35% / 31% / 31% (research scope 62% / 54% / 54%). Before this run, real-data-verified was 0% for all three.

## 7. Ratings (1-10)

| Area | Rating | Why |
|---|---|---|
| Creator usefulness | 6.5 | Real research from the owner's own searches: who is winning in a niche, what they publish, shared wording, ideas with evidence. Missing the numbers creators expect (volume, outlier scores) on purpose, and a new niche needs quota first |
| UX | 7 | Plain wording, filters that do what they say, forms that keep input, grouped sidebar. Still text-heavy and dry; some long pages |
| Data honesty / policy | 9 | No invented metrics, every source labelled, derived metrics refused, AI optional and budgeted |
| Stability | 8.5 | 1059+ tests, 250/250 e2e, 89/90 real-data checks, no 500s |
| Private-beta readiness, read-only demo | 8 | |
| Private-beta readiness, interactive testers | 5 | Needs per-tester copies with a save allowlist (TESTER_MODE_ASSESSMENT.md) |

## 8. Remaining effort

| Work | Effort |
|---|---|
| Interactive tester copies (save allowlist, per-tester DB, tests) | 0.5 day |
| P3 polish (W-05…W-10) | 0.5-1 day |
| Comment insights (permitted API) | 1-2 days |
| Dashboard export button | 0.5 day |
| Owner's own checks: look at the pages on his data, decide tester setup | 1-2 hours |

A guided read-only demo can start now. Interactive internal testing: about 1 working day of development plus the
owner's setup, so realistically within 2-3 days.

## 9. Release decisions

1. **Protected read-only demo: GO.** Run it on a copy (never `data\yti.db`), with a 12+ character tester password,
   no YouTube key and AI off in the copy. All tester protections were verified in a headed browser on Windows.
   Exposing it outside this PC (a tunnel) stays the owner's own decision; this audit did not do it.
2. **Interactive internal creator testing: NO-GO for now (CONDITIONAL GO after the tester-copy work).** Testers
   cannot save research in today's tester mode. The smallest safe fix is in TESTER_MODE_ASSESSMENT.md.
