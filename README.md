# YouTube Intelligence Engine

A local-first research tool built on public YouTube data. This repo is **Phase 1 (Foundation)** of the blueprint:

- Add the channels you own by URL. No Google login.
- Resolve each one to a channel ID.
- Collect public channel and video metadata.
- Keep 30-day snapshots and compute channel-relative outlier and velocity metrics.

There's also a minimal dashboard.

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

**Get an API key:**
1. Go to Google Cloud Console → create a project → enable **YouTube Data API v3**.
2. Under Credentials → **API key**, create a key.
3. Restrict the key to the YouTube Data API.
4. Check your quota page (APIs & Services → YouTube Data API v3 → Quotas). Set `YTI_SEARCH_*` in `.env` to match.

## Use

```powershell
.venv\Scripts\python -m backend.app.cli add-channel https://www.youtube.com/@yourhandle --niche "space" --markets US,UK
.venv\Scripts\python -m backend.app.cli collect      # refresh all enabled channels
.venv\Scripts\python -m backend.app.cli quota        # units spent today (Pacific day)
.venv\Scripts\python -m backend.app.cli serve        # dashboard at http://127.0.0.1:8000, API docs at /docs
```

Accepted inputs:
- `@handle` and `/@handle/...`
- `/channel/UC...`
- `/user/...`
- `/c/...` (it tries the matching handle)
- any `watch`, `youtu.be`, `/shorts/` or `/live/` video URL

## Daily automation

```powershell
.\scripts\register_task.ps1 -Time "09:15"
```

This registers a per-user Task Scheduler job. The job:
- backs up the SQLite file (keeps the 14 newest)
- runs `collect` and logs to `logs\yti-YYYY-MM-DD.log` as JSON lines, one file per day, deleted after 30 days
- runs as soon as the machine wakes if it missed its time
- never starts a second copy while one is running

Same-day reruns don't add duplicate snapshots. A job left "running" for over 6 hours is marked failed on the next run.

## Quota cost

A collection run costs about `ceil(N/50) + N*ceil(K/50) + ceil(N*K/50)` units, where:
- N = number of channels
- K = `YTI_RECENT_UPLOADS_PER_CHANNEL`, default 50

For 10 channels that's about 21 units of the 10,000/day default. Phase 1 makes no `search.list` calls.

## What the numbers mean

**Outlier ×:** a video's views ÷ the median views of the same channel's videos older than 14 days, excluding itself. There's no ratio when fewer than 5 such videos exist. Confidence never goes above "medium", because one channel's history is a small sample.

**Views/24h:** the view delta between our two most recent snapshots. It needs two collection days.

**Subscribers:** YouTube rounds these down to 3 significant figures. Hidden counts are stored as unknown, not zero.

**Short?:** a duration of 3 minutes or less. That's a heuristic: the API has no Shorts flag.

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
