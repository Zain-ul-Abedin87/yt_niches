# Phase B: validation on your Windows PC

> **Replaced 16 Dec 2026 by `scripts\validate.ps1`** (see `docs/REMAINING_WORK_PLAN.md` section 2). The step lists below are history; run the script instead.

Branch: `claude/phase-a`. Everything on it has passed mocked tests here: 414 passed and 1 skipped (the optional browser test), on Python 3.13 and 3.12. On 16 Dec your PC confirmed install, doctor, pytest (before the Windows file-lock fix), backup with migration and restore-test; the rest below still needs your output. Each step says what "pass" means.

Run everything from the repo folder in PowerShell.

## B0. Get the branch (your data is not touched)
```
git fetch origin
git checkout claude/phase-a
git pull origin claude/phase-a
git log -1 --oneline
.venv\Scripts\python -m pip install -r requirements.txt
```
The first command that opens the database migrates it to the new schema (`a8c0e2f4b6d8`, three new private analytics tables, then `b9d1f3a5c7e9`, four empty columns for impressions/CTR). It **makes a backup first** and stops if that backup fails.

## B1. Setup and tests
```
.venv\Scripts\python -m backend.app.cli doctor
.venv\Scripts\python -m pytest -q
```
Pass:
- `doctor` shows every package as installed at the pinned version (this includes `mcp`).
- pytest shows `414 passed, 1 skipped`.

## B2. Backup and restore, non-destructive (do this before anything else writes data)
```
.venv\Scripts\python -m backend.app.cli backup
.venv\Scripts\python -m backend.app.cli restore-test
```
Pass: the report ends with `PASS`. The restore test only reads a temp copy. It never writes `data\yti.db` or the backup.

## B3. Day 2 live check (20+ hours after your Day 1 run)
```
.\scripts\live_check.ps1 -Query "your search"
```
Pass: the Day 2 section passes, and a second snapshot is stored for the tracked channels.

## B4. Daily run and automatic backup clean-up
```
.\scripts\run_daily.ps1
.venv\Scripts\python -m backend.app.cli doctor
```
Pass:
- The JSON output has a `groups` section with one entry each for Firearms/Survival, Technology and "Not in any research group".
- `steps.backup_retention` shows `cleaned` / `unchanged` and an empty `failed`.
- `steps.own_analytics` shows `skipped` (the flag is off).
- `doctor` shows a "Backup clean-up" PASS line.

What the clean-up does: it removes YouTube API data older than 30 days from old backup files. Your niches, notes, topics, groups, links, labels and ownership stay. Each file is cleaned on a temp copy and checked before it replaces the original. Nothing is deleted. To turn it off, set `YTI_AUTO_PRUNE_BACKUPS=false` in `.env`.

## B5. Task Scheduler
```
.\scripts\register_task.ps1
```
Next day:
```
.venv\Scripts\python -m backend.app.cli doctor
```
Pass: the task is listed (with its 13:30 and 19:00 retries), and a daily job is recorded that you did not start yourself.

## B6. Group separation in the dashboard and API
```
.venv\Scripts\python -m backend.app.cli serve
```
Open:
- http://127.0.0.1:8000, then switch between Firearms/Survival and Technology on the Competitors, Emerging, Topics, Gaps, Audience, Trends, Saved and Reports pages.
- http://127.0.0.1:8000/api/channels?group=technology
- http://127.0.0.1:8000/api/channels?group=firearms-survival (use the slug that `groups list` shows)

Pass:
- No technology channel ever appears under firearms, and no firearms channel under technology.
- FuturesTech appears only as owned, under Technology.
- Survival Pulse Zone and The Survival Legacy appear only as owned, under Firearms/Survival.

## B7. Ownership protection on import
```
.venv\Scripts\python -m backend.app.cli export-user-data
```
Copy the new file. In the copy, change one competitor's `"is_owned": false` to `true`. Then run:
```
.venv\Scripts\python -m backend.app.cli import-user-data COPY.json --dry-run
```
Pass: a `warning: skipped:` line names that channel, and nothing becomes owned.

## B7b. Ownership protection on add-channel and the dashboard form
Pick any channel URL that is **not** one of your three channels:
```
.venv\Scripts\python -m backend.app.cli add-channel https://www.youtube.com/@SOME_OTHER_CHANNEL
echo $LASTEXITCODE
```
Pass:
- It prints `Refused: ...` naming `config/channel_profiles.json` and `register-owned-channel`, and the exit code is `2`.
- Nothing is written and no API call is made for that channel.
- On My channels (`/ui/channels`), the add form refuses the same URL with the same message.
- Re-running `add-channel` for one of your three channel URLs still works (it only refreshes it).

The only way to make a new channel owned is to add it to `config/channel_profiles.json` with its `expected_channel_id`, then `register-owned-channel --profile KEY` (preview), then `--apply`. The JSON API answers 403.

## B8. Comparisons
In Compare, pick 2–3 survival competitors, then try one technology and one survival channel together.

Pass: the first comparison works, and the mixed one is refused.

## B9. Emerging review and the new raw filters
On the Emerging page:
- Set subscribers 1,000–50,000 and videos 10–200, then try the hidden option.
- Review 3 channels (choose a group and give a reason).

Pass:
- Hidden counts show "hidden", never 0.
- The reviews appear in history, and none of those channels became a competitor without your click.
- Sorting only offers date, title and channel creation date.

## B10. Audience questions, markets, content gaps
- **Audience questions:** run them on one competitor channel. Pass: questions with video links and no names.
- **Markets:** run Markets side by side for one search in US/UK/CA/AU. Pass: results per market, with the regions labelled.
- **Content gaps:** check them for each group. Pass: survival topics are checked only against survival uploads.

## B11. Date range and new page designs
On Emerging, Global Discovery, Trends, Saved, Reports, Automation and Quota:
- Use "Last 7 days" and then a custom From/To.
- Switch the group.

Pass: the date range stays when you switch groups, and the Keywords, Trends and Quota pages look like the rest of the app.

Use your phone-size window and dark mode too. The full list is in `docs/BROWSER_CHECKLIST.md`.

Optional automatic browser test (it needs a download of Chromium, about 150 MB):
```
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m playwright install chromium
$env:YTI_BROWSER_SHOTS = "$PWD\browser_shots"
.venv\Scripts\python -m pytest backend/tests/test_browser_optional.py -v
```

## B12. Claude MCP
Connect the server in Claude Desktop or Claude Code (`docs/MCP_SETUP.md`), restart it, then ask:
- "list research groups"
- "get_research_brief for group firearms-survival and topic <one of your saved topics>"

Pass: real answers from your database. Every brief item has an evidence ID, a source URL and a date. No technology data appears in a firearms brief.

## B13 (later, when you want private analytics). Own-channel YouTube Analytics
Follow `docs/OWN_ANALYTICS_SETUP.md`: Google Cloud project, the two APIs, OAuth consent screen, Desktop client JSON in `data\oauth\client_secret.json`, and `YTI_OWN_ANALYTICS_ENABLED=true` in `.env`. Then authorize each channel separately. Each one can be on a different Google account or brand account.
```
.venv\Scripts\python -m backend.app.cli own-analytics status
.venv\Scripts\python -m backend.app.cli own-analytics authorize --channel survivalpulsezone
.venv\Scripts\python -m backend.app.cli own-analytics authorize --channel thesurvivallegacy
.venv\Scripts\python -m backend.app.cli own-analytics authorize --channel futurestech
.venv\Scripts\python -m backend.app.cli own-analytics fetch
```
Use the profile keys that `own-analytics status` prints.

Pass:
- Each channel shows `authorized`.
- http://127.0.0.1:8000/my-channels/private shows views, watch time, retention, traffic sources, search terms and countries.
- Impressions and CTR say "not available" until the next step is done.

Impressions and click-through rate (YouTube Reporting API, report `channel_reach_basic_a1`). In Google Cloud, also enable **YouTube Reporting API** for the same project. Then, per channel:
```
.venv\Scripts\python -m backend.app.cli own-analytics reach-setup --channel survivalpulsezone
.venv\Scripts\python -m backend.app.cli own-analytics reach-setup --channel survivalpulsezone --apply
```
The first command is a preview and creates nothing. `--apply` creates one reporting job (or reuses an existing one). Google makes the first daily report **about 48 hours later**. After that:
```
.venv\Scripts\python -m backend.app.cli own-analytics fetch --channel survivalpulsezone
```
Pass: the fetch prints `reach: ok (N rows)`, and the private page shows a Reach table with Video, Date, Thumbnail impressions and Impressions CTR. Before 48 hours it says `not available` with the reason, never 0. To undo: `own-analytics reach-remove --channel survivalpulsezone`.

If your OAuth app is in Testing mode, Google ends the approval after 7 days. The doc explains the options.
