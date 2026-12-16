# Daily automation guide

## What one daily run does
`.venv\Scripts\python -m backend.app.cli daily` refreshes tracked channels and their recent uploads, records today's public
numbers, runs due saved searches, applies the 30-day rule to stored API data (and, while
`YTI_AUTO_PRUNE_BACKUPS=true`, to old backups), and writes reports. Each run also writes a
**daily run report** with 12 sections, always in this order:

1. Research completed  2. Newly discovered channels  3. Updated research evidence
4. Topic observations  5. Potential content opportunities  6. Keyword and market findings
7. Owned-channel updates  8. Provider availability  9. Quota usage  10. Missing evidence
11. Failed or skipped operations  12. Recommended next actions

An empty section says it's empty. The report never makes up a video recommendation: section 12
comes only from failures, skipped steps and missing evidence.

## Run it by hand first
```powershell
.venv\Scripts\python -m backend.app.cli daily --check      # read-only: exit 0 = a run is needed, 3 = not needed
.venv\Scripts\python -m backend.app.cli daily              # the real run (writes the database, uses API quota)
```
Then open the Automation page (`.venv\Scripts\python -m backend.app.cli serve`, then http://127.0.0.1:8000/automation) and read
the run's status and its daily run report.

## Statuses on the Automation page
- **succeeded**: every step finished.
- **partial**: some steps failed; section 11 of the report says which.
- **failed**: the run stopped.
- **running**: a run is in progress. A second run refuses to start while one runs. A run left
  running for 6 hours (PC slept, process killed) is marked failed.
- **skipped**: a scheduled try found nothing to do (already succeeded today, one running, or 3
  runs today). It records the reason and changes nothing else. "Last run" on the Start page and
  in `doctor` ignores skipped tries.

At most 3 runs start per day.

## Scheduled runs (only after the manual run passes and you decide)
```powershell
.\scripts\register_task.ps1      # 09:15, with later tries at 13:30 and 19:00
```
Each try calls `scripts\run_daily.ps1`, which runs `daily --check --record-skip` first and
only runs the real job when one is needed. YouTube's quota day starts at midnight Pacific time
(13:00 in Pakistan, 12:00 in US summer time), so the 13:30 try gets fresh quota if the morning
run ran out.

Logs: `logs\yti-YYYY-MM-DD.log`, kept 30 days.

To remove the task: `Unregister-ScheduledTask -TaskName YouTubeIntelligence-Daily`.
