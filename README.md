# YouTube Intelligence Engine

A local-first YouTube research platform built on the official YouTube Data API (API key, public data only).

- **Your channels** with profiles (pillars, title/thumbnail/script/editing guidelines). `seed-profiles` adds your three owned channels (SurvivalPulseZone and TheSurvivalLegacy in the firearms-survival niche, FuturesTech in the technology niche) and checks each channel ID through the API. `fix-ownership` previews, then with `--apply` corrects, rows a database already holds from older seeds.
- **Emerging channel discovery**: runs the searches you type (once, daily or weekly) and records every channel and video they return, with the query, position and time as evidence. New channels raise an in-app alert. Nothing is labelled a competitor automatically, and growth is never claimed.
- **Competitors and references** that you classify yourself, compared on raw public figures with their collection times.
- **Topic research and briefs** that keep verified facts, observed data, observations, hypotheses, recommendations and missing evidence apart.
- **Reports**: daily, weekly competitor, discovery and quota. Each lists what changed since the previous report.
- **Dashboard** with 14 sections, and a **local MCP server** so Claude Code can read the database (`docs/MCP_SETUP.md`), plus the `youtube-business-expert` skill in `.claude/skills/`.

Derived metrics (averages, views per day, ratios, scores, rankings) are **off** until Google approves them (`docs/POLICY_COMPLIANCE.md`). YouTube data is kept for 30 days at most. Status of every feature: [`docs/PROJECT_STATUS.md`](docs/PROJECT_STATUS.md).

Read [`docs/PHASE0_AUDIT.md`](docs/PHASE0_AUDIT.md) before planning Phase 2. Two of its findings change the blueprint:
- `search.list` quota is the bottleneck.
- Stored public statistics are capped at 30 days by policy.

## Setup (Windows, PowerShell)

```powershell
cd D:\YouTubeIntelligence          # wherever you cloned this
py -3.12 -m venv .venv             # 3.11+ required; tested on 3.13
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env             # then put your API key in .env
.venv\Scripts\python -m backend.app.cli init-db
```

After an update that adds a migration, the app, the CLI and the MCP server stop with a message instead of changing a database that already holds data. Run `.venv\Scripts\python -m backend.app.cli init-db --apply` when you are ready (a backup is made first), or set `YTI_AUTO_MIGRATE=true` in `.env` to let startup do it.

**Get an API key:**
1. Go to Google Cloud Console → create a project → enable **YouTube Data API v3**.
2. Under Credentials → **API key**, create a key.
3. Restrict the key to the YouTube Data API.
4. Check your quota page (APIs & Services → YouTube Data API v3 → Quotas). Set `YTI_SEARCH_*` in `.env` to match.

## Use

**New here?** The dashboard has a sidebar menu grouped by job, stat tiles at the top of the main pages and, on each channel page, small charts of the raw counts collected so far. Open the dashboard and go to **Start here** (`/start`). It checks your setup in plain words (API key, local time, your channels, competitors, searches, first data, the Windows scheduled task) and shows the one next step. **Suggestions** (`/suggestions`) has ready-made competitor channels and searches for the survival, airgun, crossbow and firearms niches: press Add on the ones you want, or Add all. Nothing is added until you press it.


```powershell
.venv\Scripts\python -m backend.app.cli add-channel https://www.youtube.com/@yourhandle --niche "space" --markets US,UK
.venv\Scripts\python -m backend.app.cli collect      # refresh all enabled channels
.venv\Scripts\python -m backend.app.cli collect --channel 12   # refresh one tracked channel now (repeat --channel for more)
.venv\Scripts\python -m backend.app.cli search "lever action rifle" --length long   # search YouTube now (1 search unit)
.venv\Scripts\python -m backend.app.cli quota        # units spent today (Pacific day)
.venv\Scripts\python -m backend.app.cli serve        # dashboard at http://127.0.0.1:8000, API docs at /docs
.venv\Scripts\python -m backend.app.cli seed-profiles                      # your 3 channels from config/channel_profiles.json
.venv\Scripts\python -m backend.app.cli add-query "lever action rifle" --niche firearms --schedule daily
.venv\Scripts\python -m backend.app.cli add-query "bug out bag" --markets US,GB,CA,AU   # same search per market (1 search unit each per run)
.venv\Scripts\python -m backend.app.cli compare-markets "bug out bag"                   # latest results per market, no quota
.venv\Scripts\python -m backend.app.cli add-query "Notfallrucksack" --markets DE,AT,CH --language de   # German-speaking markets
.venv\Scripts\python -m backend.app.cli compare-queries 3 7 9                             # 2 to 5 saved searches side by side, no quota
.venv\Scripts\python -m backend.app.cli discover --query 1                 # run a stored search now (1 search unit)
.venv\Scripts\python -m backend.app.cli report emerging_discovery          # or daily_research, weekly_competitor, quota
.venv\Scripts\python -m backend.app.cli report weekly_competitor --group technology   # one research group only (default: all, each group apart)
.venv\Scripts\python -m backend.app.cli add-query "budget drone" --group technology   # tie a search to a research group; leave --group out for global research
.venv\Scripts\python -m backend.app.cli groups list                       # research groups and the channels linked to each
.venv\Scripts\python -m backend.app.cli groups link UC... technology --role competitor --reason "same gadget reviews"
.venv\Scripts\python -m backend.app.cli groups repair                     # preview: puts your own channels in their groups; --apply makes a backup, then writes
.venv\Scripts\python -m backend.app.cli register-owned-channel --profile KEY   # a NEW channel of yours, listed first in config\channel_profiles.json; preview, --apply backs up first
.venv\Scripts\python -m backend.app.cli backup                             # one new backup (old ones untouched) + user-data export
.venv\Scripts\python -m backend.app.cli export-user-data                   # your own data only -> database\exports\*.json
.venv\Scripts\python -m backend.app.cli db-info                            # which database file is in use, and what it holds
.venv\Scripts\python -m backend.app.cli doctor                             # check the setup (read-only); prints the fix for each problem
.venv\Scripts\python -m backend.app.cli restore-test                       # prove the newest backup restores (temp copy; never writes the live DB or the backup)
.\scripts\live_check.ps1 -Query "your search"                              # live API check: Day 1 now, Day 2 20+ hours later
.venv\Scripts\python -m backend.app.cli import-user-data FILE --dry-run    # see what a restore would add; drop --dry-run to apply
.venv\Scripts\python -m backend.app.cli daily                              # what the scheduled task runs (after backup)
.venv\Scripts\python -m backend.app.cli mcp                                # MCP server for Claude Code (see docs/MCP_SETUP.md)
.venv\Scripts\python -m backend.app.cli own-analytics status              # PRIVATE analytics for your own channels; off until set up (docs/OWN_ANALYTICS_SETUP.md)
```

**Research groups** (2026-12-15). Your research is split into groups: `firearms-survival` (Survival Pulse Zone, The Survival Legacy) and `technology` (FuturesTech). The selector at the top of every page shows All research or one group; All keeps each group in its own section and never adds them together. A channel joins a group only when you link it (Research groups page, the Emerging review form, or `groups link`), and your own channels can never be competitors. Searches without a group are global research in any niche. See docs/DISCOVERY_METHODS.md.

Compare 2 to 5 channels side by side at http://127.0.0.1:8000/compare (also linked from Competitors and every channel page). It uses stored data only.

A topic on Topic Research can hold several searches. Its page shows each search's latest results in YouTube's order next to your own stored uploads that contain every word of that search, and you can pin videos or channels to it with a note (also from Video Research results). http://127.0.0.1:8000/topics/gaps lists, for every open topic, the searches none of your stored uploads cover yet. It's a plain word match, not a judgment of what a video is about.

**Audience questions** (topic and channel pages): one button fetches comments on the topic's pinned videos and the top 10 results of each search, or on a channel's 10 newest stored uploads (your own channels included) (1 unit per video, 25 videos per press, skips videos fetched in the last 20 hours). Only comments containing a question mark are kept, word for word, next to the video title, channel name and a link to the comment. Nothing is grouped, counted, scored or read by AI, and author names aren't stored. Comments are deleted after 30 days and aren't copied into saved briefs or exports. `YTI_AUDIENCE_QUESTIONS_ENABLED=false` turns it off. Whether the question-mark filter is allowed without Google's derived-metrics amendment is still my reading, not Google's written answer (docs/KEYWORD_SOURCES_AND_AUDIENCE_QUESTIONS.md).

**Featured channels.** A channel page has a "Check featured channels" button. It makes one `channelSections.list` call (1 unit) and lists the channels that channel's owner features on the channel page, in the owner's order. Channels you don't have yet are added to Emerging Channels as discovered (1 more unit per 50). It's the owner's choice of channels to show, not a similarity score. Lists are deleted after 30 days.

### Backup and restore

Two things are saved each time `backup` runs (the daily task runs it first):

1. **Database backups** in `database\backups\`. Each run makes one new, independent snapshot and never changes or deletes an older backup. Before a migration, the app makes a `yti-before-migration-...` snapshot first and stops if that fails; `fix-ownership --apply` and `groups repair --apply` also make a snapshot first and stop if it fails.
   After the scheduled backup, `cli daily` removes YouTube data older than 30 days from the existing backups automatically (`YTI_AUTO_PRUNE_BACKUPS=true`, the default). Each file is cleaned on a temporary copy that must pass SQLite's integrity check and still hold every row of your own data (niches, profiles, notes, topics, saved searches, pins, research groups and links, relationships, labels, reviews, ownership); only then does it replace the original, keeping its date. A file that fails a check, or that another program has open, is left exactly as it was and `doctor` shows it. No backup file is deleted automatically. To delete backups beyond the 14 newest (and apply the 30-day rule by hand): `.venv\Scripts\python -m backend.app.cli backup --no-create --prune-old` (preview), then add `--apply`. Set `YTI_BACKUP_DIR` to keep backups somewhere else.
2. **User-data exports** in `database\exports\` (60 kept, `--keep-exports` to change). These hold only what you typed in: niches, discovery queries, your labels on channels (owned, tracked, ignored, classification, niche, markets), channel profiles, relationships, research topics (with their extra searches and pinned video/channel IDs and notes), research notes, research groups and links, saved briefs with your title reviews, keyword evidence, opportunities with their history, keyword lists and your channel tags (export format 3). They hold **no** YouTube API data (no titles, handles, descriptions, statistics, videos, search hits, alerts or reports), so they can be kept longer than 30 days. Channels are stored by channel ID only. The privacy-policy acceptance isn't exported: accept it again after a restore. `database\exports\` is in `.gitignore`.

To recover after losing or restoring the database:

```powershell
.venv\Scripts\python -m backend.app.cli init-db
.venv\Scripts\python -m backend.app.cli import-user-data database\exports\yti-user-data-YYYYMMDD-HHMMSS.json --dry-run
.venv\Scripts\python -m backend.app.cli import-user-data database\exports\yti-user-data-YYYYMMDD-HHMMSS.json
.venv\Scripts\python -m backend.app.cli collect
```

Import only adds what's missing and fills empty fields. It never deletes and never overwrites a value the database already has, so running it twice is safe. A file that isn't a valid export is refused and nothing is written. Channels restored from an export show a placeholder title until `collect` (or the daily task) refreshes them from the API. A note on a video that has already been deleted by the 30-day rule comes back without its video link.

Accepted inputs:
- `@handle` and `/@handle/...`
- `/channel/UC...`
- `/user/...`
- `/c/...` (it tries the matching handle)
- any `watch`, `youtu.be`, `/shorts/` or `/live/` video URL

### JSON API

Full list and request bodies: `http://127.0.0.1:8000/docs`.

- Channels: `/api/channels`, `/api/channels/{id}/performance`, `/api/jobs`, `/api/quota`
- Discovery searches: `GET/POST /api/discovery/queries`, `PATCH /api/discovery/queries/{id}`, `GET /api/discovery/queries/{id}/hits`
- Run searches: `POST /api/discovery/run`. **This spends quota:** 1 search unit per query run. A query that ran in the last 20 hours is skipped unless you send `"force": true`.
- Review: `GET /api/emerging`, `POST /api/channels/{id}/classify`, `POST /api/channels/{id}/review`
- Research: `GET/POST /api/notes` (a `fact` needs a `source_url`), `GET/POST /api/topics`
- Reports: `GET/POST /api/reports`, `GET /api/reports/{id}`
- Alerts: `GET /api/alerts`, `POST /api/alerts/{id}/read`

The server only listens on 127.0.0.1. It also refuses two kinds of request:
- any request whose `Host` header isn't in `YTI_ALLOWED_HOSTS`, which stops DNS-rebinding pages;
- any POST, PATCH or DELETE sent from another website open in your browser.

Scripts on your PC (PowerShell, Python, curl) are unaffected.

## Validating on Windows

One script runs the checks in stages and prints PASS, FAIL or NOT YET for each. Its output is saved to
`logs\validation-*.txt` and copied to the clipboard. The default run is read-only (it works on a temporary
copy of your database); writing or quota-using stages need a switch. It never writes `.env` and never resets
Day 1. Order and details: `docs/REMAINING_WORK_PLAN.md`.

```powershell
.\scripts\validate.ps1                       # read-only
.\scripts\validate.ps1 -SkipTests -Migrate   # backup, migrate, restore-test
.\scripts\validate.ps1 -SkipTests -LiveCheck # Day 2 live check (quota)
.\scripts\validate.ps1 -SkipTests -DailyRun  # one manual daily run (quota)
```

## Daily automation

```powershell
.\scripts\register_task.ps1 -Time "09:15" -RetryTimes "13:30","19:00"
```

This registers a per-user Task Scheduler job. Run it again after updating, because older versions registered one time only. The job:
- backs up the SQLite file (keeps the 14 newest)
- runs `daily` (collect tracked channels, observe discovered channels, run due searches, build reports) and logs to `logs\yti-YYYY-MM-DD.log` as JSON lines, one file per day, deleted after 30 days
- runs as soon as the machine wakes if it missed its time
- tries again at 13:30 and 19:00 only if today's run hasn't succeeded (PC off, network down, quota used up), at most 3 runs a day; otherwise those triggers record a "skipped" try with the reason and exit at once, without a backup or any API call. YouTube's quota day starts at midnight Pacific time, which is 13:00 in Pakistan (12:00 in US summer time), so the 13:30 try has fresh quota
- never starts a second copy while one is running; the app also refuses a second daily run itself, so a manual `daily` can't overlap the scheduled one

`cli daily --check` says whether a run is still needed today (exit 0 needed, 3 not needed) without running anything; `cli daily --if-needed` runs only then. Each run is listed on the Automation page with its status (succeeded, partial, failed or skipped) and errors, and each run saves a "Daily run report" on Research Reports. A retry repeats only what is still due: channels collected and searches run in the last 20 hours are skipped, and each report is built once per local day, so no extra quota goes on work that already worked. A run left "running" for over 6 hours (PC slept, process killed) is marked failed and no longer blocks the next one.

Nothing runs while the PC is off or asleep; the task doesn't wake the PC.

## Quota cost

A collection run costs about `ceil(N/50) + N*ceil(K/50) + ceil(N*K/50)` units, where:
- N = number of channels
- K = `YTI_RECENT_UPLOADS_PER_CHANNEL`, default 50

For 10 channels that's about 21 units of the 10,000/day default. Discovery adds 1 unit of the separate 100-call search bucket per search run, plus about 1 `channels.list` and 1 `videos.list` unit per 50 results. Scheduled searches are capped per run (`YTI_DISCOVERY_MAX_QUERIES_PER_RUN`) and never repeat within 20 hours.

## What the numbers mean

Every figure on the dashboard is a raw value from the YouTube Data API, shown with the time it was collected.

**Outlier ×, Views/24h, Channel avg:** calculated by this tool, so they're **hidden** while `YTI_DERIVED_METRICS_APPROVED=false` (the default). They come back only after Google approves derived metrics.

**Subscribers:** YouTube rounds these down to 3 significant figures. Hidden counts are stored as unknown, not zero.

**Search volume, RPM, CTR, retention, demographics:** not available from a legitimate source here, so they're never shown or estimated. Why Keyword Planner, Google Trends and vidIQ aren't plugged in: `docs/KEYWORD_SOURCES_AND_AUDIENCE_QUESTIONS.md`.

## Layout

```
backend/app/
  collectors/   youtube_url.py (URL parsing), youtube_client.py (API + retries), quota.py
  services/     channels.py (Module 01), collection.py (daily collect, dedupe, retention)
  analyzers/    performance.py (outlier ratio, velocity)
  api/          JSON routes under /api
  templates/    dashboard
backend/tests/  pytest suite (HTTP fully mocked)
database/migrations/  Alembic
scripts/        Windows Task Scheduler scripts
```

Run tests with `.venv\Scripts\python -m pytest backend/tests`.

## Deliberate deviations from the blueprint

**Next.js frontend: deferred.** The blueprint's own rule is "research engine first, dashboard third". Phase 1 serves a plain server-rendered page from FastAPI. The JSON API under `/api` is what a Next.js app will consume later.

**No yt-dlp or autocomplete scraping.** See audit §3.

**Snapshot retention defaults to 30 days.** See audit §2. All API data (including titles, old job records and logs) is deleted or refreshed within 30 days.

**Outlier ratio is off by default** (`YTI_DERIVED_METRICS_APPROVED=false`). It's a custom ratio score, which YouTube's Developer Policies (III.E.4.h) allow only after approval. See `docs/POLICY_COMPLIANCE.md`.

## Browser checks

Optional real-browser tests: `.venv\Scripts\pip install -r requirements-dev.txt`, `.venv\Scripts\python -m playwright install chromium`, then `.venv\Scripts\python -m pytest backend/tests/test_browser_optional.py -v`. Manual click-through: docs/BROWSER_CHECKLIST.md.
