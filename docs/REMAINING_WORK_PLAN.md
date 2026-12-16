# yt_niches: remaining work plan

Updated 16 Dec 2026 (commit after 5dcf255). What exists and how far it is verified is in
`docs/REQUIREMENTS_MATRIX.md`; this file is only what's left, in order. `scripts\validate.ps1` replaces the
older stage commands (PHASE_B_VALIDATION.md and the "Stage 3" / "Stage 5" lists sent in chat).

## 1. Repository
| Branch | Note |
|---|---|
| claude/kind-fermi-mkyyf2 | default branch; nothing merged into it |
| claude/user-data-export, claude/phase3-ui | earlier work, kept |
| claude/phase-a | all current work; pushed only, never merged without your yes |

## 2. Where Windows validation stands (your PC, real output)
| Commit | pytest | Notes |
|---|---|---|
| 6830138 | 461 passed, 22 failed | 21 own-analytics fixtures saved plain-text tokens; 1 encoding mismatch |
| 0294bbe | 494 passed, 1 failed | own-analytics fixed; `test_side_by_side_cli` read UTF-8 output as cp1252 |
| 5dcf255 | 503 passed, 1 failed | new test: Windows decoded child output in a reader thread, so the error never reached the test |
| 61b654f | targeted: 29 passed, no thread warning | the two files that failed before (test_subprocess_encoding, test_markets), run with `-W error::pytest.PytestUnhandledThreadExceptionWarning` on 16 Dec |
| 61b654f | full suite: 534 passed, 1 skipped, 0 failed | `validate.ps1` read-only, 16 Dec 23:12: 15 PASS, 0 FAIL, 5 NOT YET; live database at `d4f6a8c0e2b3`, migration rehearsal on a copy to `f1b3d5e7a9c2` passed; 25 pages answered 200 |
| 61b654f | `-SkipTests -Migrate`: 16 PASS, 0 FAIL | 16 Dec 23:21: backup `yti-20261216-232117.db` and export first, then your database moved `d4f6a8c0e2b3` to `f1b3d5e7a9c2`; restore-test of the new backup PASS |
| 61b654f | `-SkipTests -LiveCheck` (Day 2): 14 PASS, 1 FAIL | 16 Dec 23:23: snapshots, no duplicates, key checks and the daily job passed; 2 checks failed on the check's own timing (Day 2 on Day 1's local date, after an earlier Day 2 try), not on your data. Fixed in the next commit; run Day 2 again on it |

Already PASS on your PC in the read-only run: setup and flags, restore-test, migration rehearsal on a copy,
export v2, dry-run import, 24 pages, database unchanged. Tests run in the cloud (Linux, including a
Windows simulation) are not Windows results: the simulation cannot reproduce Windows' reader threads,
code pages or file locking, so only your PC can close section 3.

## 3. On your PC, in this order
Each step waits for the one before it. The script saves its output under `logs\`, copies it to your
clipboard, and never writes `.env`, resets Day 1 or runs `--restart`.
1. Targeted check of the encoding fix (seconds, read-only):
   `git pull origin claude/phase-a`, then
   `$env:PYTHONIOENCODING="utf-8"; .venv\Scripts\python -m pytest -q -W error::pytest.PytestUnhandledThreadExceptionWarning backend/tests/test_subprocess_encoding.py backend/tests/test_markets.py; Remove-Item Env:PYTHONIOENCODING`
2. Only if step 1 has 0 failed: `.\scripts\validate.ps1` (read-only, full suite). Every failed test is listed
   and full tracebacks go to `logs\pytest-failures-<date>-<time>.txt`. Steps 3-5 refuse to start until this
   run has no FAIL line on the current commit. An unregistered Task Scheduler shows as NOT YET, not FAIL.
3. `.\scripts\validate.ps1 -SkipTests -Migrate`: backup first, migration `d4f6a8c0e2b3` to `f1b3d5e7a9c2`,
   then a restore-test. Writes your database.
4. `.\scripts\validate.ps1 -SkipTests -LiveCheck` (20+ hours after Day 1, on a later local day): Day 2 live check, always
   `--no-seed`, so Day 1 is kept. Uses quota.
5. `.\scripts\validate.ps1 -SkipTests -DailyRun`: one manual daily run, backup first. Uses quota and writes
   your database.
6. Only if step 5 passes: `.\scripts\register_task.ps1 -Time "09:15" -RetryTimes "13:30","19:00"`.
7. Look at the dashboard pages yourself; ask Claude to list groups and run one research workflow
   through MCP.

If PowerShell blocks the script: `powershell -ExecutionPolicy Bypass -File .\scripts\validate.ps1`.
Without PowerShell: `.venv\Scripts\python scripts\validate.py` takes the same options (`--migrate`,
`--live-check`, `--daily-run`, `--skip-tests`).

## 4. Research with real data (after step 5)
- Per group: save searches, run them, classify competitors, record audience problems with links, record
  keyword evidence you saw (Trends website, Keyword Planner screen) with its source, then ask Claude for a
  research workflow and a brief. A brief with too little evidence is saved as incomplete; that is expected.
- The acceptance walk in step 2 shows which stages are still NOT YET for each group.

## 5. Needs someone else
| Item | Who | Unblocks |
|---|---|---|
| Google derived-metrics approval | you submit, Google decides | growth figures, "fast-growing" |
| Google Ads API Basic access | you apply | search volume as data (Google web search, not YouTube) |
| Google Trends API alpha | you apply | Trends as data (no connector until access exists) |
| Public privacy page | you publish `public_site/` | the Google application |
| Own analytics sign-in, once per channel | you | impressions and CTR (Reporting API, about 48 h later) |
| vidIQ credits | your yes per request | vidIQ estimates in chat only, never stored |

## 6. Can still be built without you
- Connectors for Trends and Keyword Planner behind off flags, ready for when access is granted.
- More checks in `scripts/validate.py` as features land.

## 7. Not planned
RPM, revenue and audience demographics of other channels (no public source); scraping Trends or YouTube;
the local LLM until a model passes the benchmark on your hardware.
