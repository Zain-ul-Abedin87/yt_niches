# yt_niches: remaining work plan

Updated 16 Dec 2026. What exists and how far it is verified is in `docs/REQUIREMENTS_MATRIX.md`. This file is
only what's left, in order. The older stage commands (PHASE_B_VALIDATION.md and the "Stage 3" / "Stage 5"
command lists sent in chat) are replaced by one script, `scripts\validate.ps1`. None of those stages has
been validated on your PC yet.

## 1. Repository
| Branch | Note |
|---|---|
| claude/kind-fermi-mkyyf2 | default branch; nothing merged into it |
| claude/user-data-export, claude/phase3-ui | earlier work, kept |
| claude/phase-a | all current work; pushed only, never merged without your yes |

## 2. On your PC, in this order
Each step is one line. The script saves its full output under `logs\` and copies it to your clipboard.
It never writes `.env`, never resets Day 1 and never runs `--restart`.
1. `git pull origin claude/phase-a`, then `.\scripts\validate.ps1`
   Read-only: setup and policy flags, pytest, restore-test of your newest backup, then on a temporary copy of
   your database a migration rehearsal, export and dry-run import, providers, the acceptance walk and every
   page. Your database, backups and `.env` are not written; no quota is used.
   If any test fails, every failed test is listed and the full tracebacks go to
   `logs\pytest-failures-<date>-<time>.txt`. Steps 2-4 refuse to start until this run has no FAIL line on
   the current commit. An unregistered Task Scheduler shows as NOT YET here, not FAIL.
2. `.\scripts\validate.ps1 -SkipTests -Migrate`
   Writes your database: a backup first, then the migration to `d4f6a8c0e2b3`, then a restore-test.
3. `.\scripts\validate.ps1 -SkipTests -LiveCheck` (20+ hours after Day 1)
   Day 2 live check. Uses quota. Always `--no-seed`, so Day 1 is kept.
4. `.\scripts\validate.ps1 -SkipTests -DailyRun`
   One manual daily run (backup first). Uses quota and writes your database.
5. Only if step 4 passes: `.\scripts\register_task.ps1 -Time "09:15" -RetryTimes "13:30","19:00"` (Task Scheduler).
6. Open the dashboard and look at the pages yourself; ask Claude to list groups and run one research
   workflow through MCP.

If PowerShell blocks the script: `powershell -ExecutionPolicy Bypass -File .\scripts\validate.ps1`.
Without PowerShell: `.venv\Scripts\python scripts\validate.py` takes the same options (`--migrate`,
`--live-check`, `--daily-run`, `--skip-tests`).

## 3. Research with real data (after step 4)
- Per group: save searches, run them, classify competitors, record audience problems with links, record
  keyword evidence you saw (Trends website, Keyword Planner screen) with its source, then ask Claude for a
  research workflow and a brief. A brief with too little evidence is saved as incomplete; that is expected.
- The acceptance walk in step 1 shows which stages are still NOT YET for each group.

## 4. Needs someone else
| Item | Who | Unblocks |
|---|---|---|
| Google derived-metrics approval | you submit, Google decides | growth figures, "fast-growing" |
| Google Ads API Basic access | you apply | search volume as data (Google web search, not YouTube) |
| Google Trends API alpha | you apply | Trends as data (no connector until access exists) |
| Public privacy page | you publish `public_site/` | the Google application |
| Own analytics sign-in, once per channel | you | impressions and CTR (Reporting API, about 48 h later) |
| vidIQ credits | your yes per request | vidIQ estimates in chat only, never stored |

## 5. Can still be built without you
- Connectors for Trends and Keyword Planner behind off flags, ready for when access is granted.
- More checks in `scripts/validate.py` as features land.

## 6. Not planned
RPM, revenue and audience demographics of other channels (no public source); scraping Trends or YouTube;
the local LLM until a model passes the benchmark on your hardware.
