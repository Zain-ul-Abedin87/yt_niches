# Windows procedure: everything left to run on your PC, in order

Written 16 Dec 2026 for branch `claude/phase-a`. This replaces the scattered command lists in older plans.
Run in `D:\!Zain\yt_niches` with PowerShell. Send me the output of each stage before the next one.
Nothing here is marked done until your output shows it.

Every step carries one of these labels:

| Label | Meaning |
|---|---|
| **READ-ONLY** | reads files and a temporary copy of your database; writes nothing of yours, calls no API |
| **WRITES DB** | changes your real database (a backup is made first) |
| **USES QUOTA** | calls the YouTube API and spends quota |
| **SIGN-IN** | you sign in to Google in your browser |
| **CONFIG** | changes your configuration (`.env` or a Google Cloud setting); your decision |
| **AUTOMATION** | registers something that runs by itself later |

None of the steps recreates or overwrites `.env`, resets Day 1 or merges a branch.

## Stage 0. Get the newest code (READ-ONLY for your data)

```powershell
cd D:\!Zain\yt_niches
git fetch origin
git checkout claude/phase-a
git pull --ff-only
git log -1 --oneline
```

## Stage 1. Targeted test check (READ-ONLY)

The last Windows run had one failure in a test helper, fixed later. Check that first:

```powershell
.venv\Scripts\python -m pytest -q -p no:cacheprovider backend/tests/test_subprocess_encoding.py backend/tests/test_markets.py
```

Send the last lines. Go on only if it shows 0 failed.

## Stage 2. Full validation (READ-ONLY)

```powershell
.\scripts\validate.ps1
```

This runs every test, then works on a temporary copy of your database: migration rehearsal, restore-test,
export, dry-run import, the acceptance check (scenarios A–H) and every dashboard page. It prints PASS, FAIL or
NOT YET per line and saves the report under `logs\`. Send that file. Expected NOT YET lines: migration,
Day 2, daily run, Task Scheduler.

## Stage 3. Migrate your database (WRITES DB)

```powershell
.\scripts\validate.ps1 -SkipTests -Migrate
```

A backup is made first; if it fails, nothing is migrated. Your database moves from `d4f6a8c0e2b3` to
`f1b3d5e7a9c2` (new tables: opportunity history, title reviews, keyword lists, channel tags; new opportunity
columns). Nothing you stored is removed.

## Stage 4. Day 2 live check (USES QUOTA, separate check database)

At least 20 hours after Day 1, and on a later local day (the check tells you the time):

```powershell
.\scripts\validate.ps1 -SkipTests -LiveCheck
```

It never restarts Day 1. It writes only the separate live-check database.

## Stage 5. One manual daily run (USES QUOTA, WRITES DB)

```powershell
.\scripts\validate.ps1 -SkipTests -DailyRun
```

Backup first, then one daily run. Then open http://127.0.0.1:8000/reports and the newest "Daily run report".
Check that its sections say what really happened. Send the validate log.

## Stage 6. Browser look (READ-ONLY)

```powershell
.venv\Scripts\python -m backend.app.cli serve
```

Open http://127.0.0.1:8000 and follow `docs\BROWSER_CHECKLIST.md`. Tell me what looks wrong or confusing.
This is the only browser proof; the cloud has no browser.

## Stage 7. Task Scheduler (AUTOMATION). Only after Stage 5 passed and you decide

```powershell
.\scripts\register_task.ps1 -Time "09:15" -RetryTimes "13:30","19:00"
```

The next morning, check the Automation page: one run succeeded, later tries "skipped" with the reason.

## Stage 8. Claude Desktop / MCP (READ-ONLY by default)

Follow `docs\MCP_SETUP.md`. Ask Claude one research question for one group. Claude can't save anything
unless you set `YTI_MCP_ALLOW_WRITES=true` (CONFIG, your decision).

## Stage 9. Own-channel analytics (CONFIG, SIGN-IN, USES QUOTA). Optional, your decision

Follow the staged list in `docs\OWN_ANALYTICS_SETUP.md`: Google Cloud client, one line in `.env`, one sign-in
per channel, first fetch.

## Stage 10. First real research per group (WRITES DB through the dashboard)

For firearms-survival, then separately for technology: one topic, competitors linked, one audience problem
you recorded, keyword evidence you looked up yourself, one saved brief with 7 titles, then your review of it.
Then run `.\scripts\validate.ps1 -SkipTests` again. Scenarios B and C in the acceptance lines show what's
still missing.

## What only you can do outside the PC

See `docs\EXTERNAL_APPROVALS_CHECKLIST.md`: publish the privacy page, apply for the Trends API alpha,
Google Ads API access, and the derived-metrics application. Claude submits none of these.
