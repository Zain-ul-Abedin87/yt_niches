# Full regression report, 18 Dec 2026

## 1. Environment, and what it isn't

| Item | Value |
|---|---|
| Branch | `claude/magical-ritchie-t8iy3l`, fast-forwarded to `claude/phase-a` at **a2faf1e**, plus this audit's fixes (one commit on top) |
| Where tests ran | Cloud Linux container (claude.ai/code). Python 3.13.18, headless Chromium 158 through Playwright 1.63 |
| Database | `backend/tests/live_shaped_data.py`: demo seed plus 6 saved searches run through the **real** discovery code against a fake YouTube API with realistic, messy shapes (110 channels: US 52, CA/DE/IN/AU/unknown 10 each, GB 8; mixed languages, ages, sizes; legacy escaped titles in discovery hits). e2e uses the stock demo DB |
| Keys | No YouTube key, AI off, no paid call. Quota used: 0. AI spend: $0 |
| **Not done** | The owner's Windows PC at http://127.0.0.1:8000 could not be reached from the cloud. His folder "yt_niches" on computer "Zack" is listed as not usable from a cloud session. No headed browser (no display). **No Windows browser test and no real-data test happened.** Nothing below is real-data verified |

Status words: PASS, FAIL, PARTIAL, BLOCKED, NOT TESTED, NOT IMPLEMENTED, POLICY RESTRICTED, DEFERRED. Evidence
types: **B** = clicked in the cloud browser (audit_browser.py or e2e_browser.py), **M** = pytest with mocks,
**P** = curl probe, **C** = code reading only.

## 2. Totals

| Suite | Checks | PASS | FAIL | Evidence |
|---|---|---|---|---|
| audit_browser.py (live-shaped DB) | 90 | 90 | 0 | B, `logs/audit_browser_final.md` |
| e2e_browser.py (demo DB) | 250 | 250 | 0 | B, `logs/e2e_final.md` |
| pytest | 1021 | 1020 | 0 (1 skipped: the real-DPAPI token test, Windows only) | M, `logs/pytest_final.txt` |
| Security probes | 18 | 16 PASS + 2 fixed | 0 open | P, SECURITY_AUDIT.md |
| Real-data, Windows | 0 | 0 | 0 | not run |

Baseline before fixes: audit 47 checks with 9 real failures (plus 3 checker errors), e2e 250/250, pytest 1002 passed.
The e2e suite passed on the broken code too, so it doesn't catch wrong-but-loading pages. That's why
audit_browser.py checks rows against the database.

## 3. Section results (9.1-9.24)

| § | Area | Status | Evidence | Notes |
|---|---|---|---|---|
| 9.1 | Dashboard | PASS | B: DB-1 (owned tile = DB count), e2e Overview | Alerts and recent activity load; their counts weren't compared with the DB row by row |
| 9.2 | Onboarding | PASS | B: ON-1, e2e Start here; M: test_onboarding | Adding an owned channel needs the API (mocked only) |
| 9.3 | Research groups | PASS after fixes | B: GN-*, GI-*, SC-C, NAV-BF, OPEN-01 | BUG-02, BUG-03, BUG-05 fixed. Refresh, Back and Forward keep the group |
| 9.4 | Explore Niches | PASS | B: U3, U4, U14-U15, U20, F12, F14, e2e niches | Custom niche create/edit: e2e and M only |
| 9.5 | Channel discovery | PASS after fixes | B: OI-* (11 inputs), DC-COUNTRY, DC-COUNTRY2, KW-1 duplicate | BUG-01, BUG-04 fixed. Live lookups not run (quota) |
| 9.6 | Competitor management | PASS | B: CM-1 classify, CM-2 compare, CD-1 notes | Removal and all classification kinds: M |
| 9.7 | Channel filters | PASS | B: NC-10..18, NC-FORM-US, NC-INV, U4 | Every returned row checked against the DB |
| 9.8 | Channel details | PASS | B: CD-1, CD-2 (all tabs 200) | Strategy profile fields: M only |
| 9.9 | Video Research and Video Lab | PASS after fixes | B: VL-W7..365, VL-LEN, VL-VIEWS, BUG-VL (56 loads), GI | Length filter is YouTube's duration band, labelled "not Shorts". No country filter (OPEN-02) |
| 9.10 | Keyword Research | PASS | B: KW-1 (duplicate prevented), KW-2 (bad region refused), KW-3, KW-4, SR-1, U18 | Scheduling: M |
| 9.11 | One-input research | PASS after fixes | B: OI-* incl. invalid URL, empty, script-like; BUG-12 | BUG-01, BUG-06, BUG-07, BUG-12 fixed |
| 9.12 | Video Ideas and Next-Level Ideas | PARTIAL | B: F11 both niches, PG-opportunities | Labels honest; phrase quality weak (OPEN-04). Hooks and thumbnail concepts come from the AI path, mocked only |
| 9.13 | Topic Research | PASS after fix | B: TP-1 (duplicate refused), TP-2 | BUG-08 fixed. Exact/close/partial matching: M (test_text_match) |
| 9.14 | Audience Research | PARTIAL | B: AU-1 page loads; M: test_unanswered_questions | Comment-question extraction needs his own analytics (OAuth). Not run with data here |
| 9.15 | Content Opportunities | PASS | B: CO-1; M: test_opportunity_evidence | Page states "a topic missing from your channels is not proof that people want it" |
| 9.16 | AI Research Assistant | PARTIAL | B: AI-1 rules mode; M: test_ai_routing (11), test_ai_assistant (31), test_budget_alerts (9), test_ai_review_fixes (30) | Covered: Haiku/Sonnet routing, Opus never without the premium switch and budget, atomic budget reservations, cache keys, single flight, key never shown, testers can't make briefs. **Not covered by any test: provider error and network failure.** The code falls back to rules (C). No paid call made |
| 9.17 | Local intelligence and ML | PASS (as approved) | C + M: semantic.py lexical backend, test_text_match | Lexical (stems + RapidFuzz), nothing stored. Embeddings: interface only (POLICY RESTRICTED). Ollama installed, unused (DEFERRED). SQLite FTS5: not used anywhere in the app code (no `fts5` in backend/app) |
| 9.18 | Saved Research | PASS | B: SR-1, PG-saved, PG-briefs | Edit and remove: M |
| 9.19 | Creative References | PARTIAL | B: PG-creative loads | Saving a reference: M only |
| 9.20 | Trends | PASS | B: TR-1 (no prediction words), PG-trends | Shows stored recent activity, not predictions |
| 9.21 | Automation and Refresh | PARTIAL | B: F14 (per-niche history and counts), PG-automation; M: test_niche_refresh | Scheduled execution: Task Scheduler not registered (owner's approval). Quota exhaustion: M |
| 9.22 | Reports and Alerts | PASS | B: RP-1, PG-reports; M: test_budget_alerts | Export: not checked |
| 9.23 | Settings and Administration | PASS | B: PG-settings, PG-quota, PG-ai-admin; M: test_backup, test_doctor | Backup and restore: M; not run on his DB |
| 9.24 | Security and private beta | PASS after fixes | P: S1-S18; B: e2e tester steps | BUG-11, BUG-13 and UX1 (no API-key banner for testers) fixed. **Testers share one owner workspace, read-only. There are no isolated accounts** |

Section score (PASS = 1, PARTIAL = 0.5): 19 PASS + 5 PARTIAL = 21.5 of 24 = **90%**. Real-data verified: 0 of 24.

## 4. Earlier defects re-checked

| Defect | Status |
|---|---|
| F11 Ideas evidence mismatch | Reproduced as a banner contradiction (BUG-10); fixed |
| F12 sub-niche detection | Not reproduced |
| F13 HTML entities | Not reproduced (23 pages) |
| F14 refresh history counts | Not reproduced (counts match the DB per niche) |
| F15 filters | Not reproduced (every row checked) |
| Video Lab crash | Not reproduced (56 loads) |
| Country filter (US returns CA/DE/IN) | Reproduced; cause was a missing filter, not a broken one (BUG-04); fixed |
| Group navigation (56 vs 0) | Reproduced (BUG-02, BUG-03); fixed |
| One-input "ai gadgets 2026" shows 0 | Reproduced (BUG-01); fixed |

## 5. Bugs

13 fixed (BUG-01…BUG-13), OPEN-01 and UX1 fixed, 7 open (OPEN-02…OPEN-08). No P0. Details: BUG_REPORT.md,
BUG_FIX_VERIFICATION.md.

## 6. Checker honesty

My own audit script raised 7 false alarms over the runs (F12, F13 seed, F14 regex; U3, U4, U12-U13 later). Each was
traced to the checker or the seed, fixed there, and is listed in BUG_REPORT.md. None was counted against the app,
and none was "fixed" in the app.

## 7. Files added for repeatability

- `scripts/audit_browser.py`: the 90-check audit. `--headed` shows the browser on a PC with a display.
- `backend/tests/live_shaped_data.py`: builds the live-shaped DB.
- `backend/tests/test_beta_audit_2026_12_18.py`: 18 regression tests.

## 8. What the owner must run on his Windows PC (the step this audit couldn't do)

All commands in PowerShell, in `D:\!Zain\yt_niches`, after `git pull` on this branch and a dashboard restart.

1. Tests:
   ```
   .\.venv\Scripts\python.exe -m pytest -q
   ```
   Expect 1021 collected, with the DPAPI test running instead of skipping; Windows may skip others; Windows-only tests may add or skip a few.
2. Browser suite on demo data (watch it):
   ```
   .\.venv\Scripts\python.exe scripts\e2e_browser.py --headed
   ```
3. The audit on **a copy** of his real database (it saves one search, one topic, one note and one keyword list, and marks
   one channel as a direct competitor, in whatever database it points at, so never point it at `data\yti.db` itself):
   ```
   Copy-Item data\yti.db data\audit_copy.db
   $env:YTI_DATABASE_URL="sqlite:///data/audit_copy.db"
   .\.venv\Scripts\python.exe -m backend.app.cli serve --port 8010
   ```
   In a second window:
   ```
   .\.venv\Scripts\python.exe scripts\audit_browser.py --base http://127.0.0.1:8010 --db data\audit_copy.db --out data\audit_real --headed
   ```
   Some checks assume the live-shaped searches ("ai gadgets 2026", the Technology and Firearms niches). On his data,
   read any FAIL before calling it a bug, and send me `data\audit_real\report.md`.
4. Delete `data\audit_copy.db` afterwards.
