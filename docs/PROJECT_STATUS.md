# Project status

> **History only (superseded 16 Dec 2026).** Current status: `docs/REQUIREMENTS_MATRIX.md`; what's left: `docs/REMAINING_WORK_PLAN.md`. The counts, "not live validated" lines and next steps below are out of date.

Updated 2026-12-15. Branch `claude/user-data-export` (from `claude/kind-fermi-mkyyf2`).

Each column means exactly this:
- **Implemented**: the code exists on the branch.
- **Unit tested**: pytest covers it with an in-memory database.
- **Integration tested**: exercised end to end through the FastAPI app or a real subprocess, against a **mocked** YouTube API.
- **Live validated**: run against the real YouTube API with the owner's key. Only the owner's PC has the key, and **nothing below is live validated yet.**
- **Awaiting approval**: blocked on Google or on the owner.

Test suite: 266 tests passing (2026-12-15; earlier rows below give older counts) on Python 3.12.3 and 3.13.18 (at commit time).

## Phase 2: research groups and global discovery (2026-12-15)

Implemented and unit/integration tested against the mocked API (266 tests). Not live validated.
- Research groups `firearms-survival` and `technology`; channels join a group only by an explicit link
  with a reason. Owned channels can never be competitors or references.
- Global selector (All / one group) on the dashboard, owned channels, competitors, emerging, topics,
  gaps, keywords, creative, reports and audience; `?group=` or the `yti_group` cookie.
- Discovery history (`discovery_events`), review history (`channel_review_events`), review labels,
  candidate niche/sub-niche, review workflow on the Emerging page, `/channels/{id}/history`.
- Global discovery with no group and no owned channels; new niches are never put in a group automatically.
- Per-group reports, topic gaps and audience questions; MCP group filters, paging and 3 new tools.
- CLI: `groups list|create|link|unlink|repair` (repair previews unless `--apply`), `--group` on `add-query` and `report`.
- Migration `f7b9c1d3e5a7`: runs by itself on the next CLI command or `cli serve` on your PC (not `doctor`). Copy `data\yti.db` first. Tested up/down/up on a temp file only; not run on your database.

## Feature matrix

| Feature | Implemented | Unit tested | Integration tested | Live validated | Awaiting approval |
|---|---|---|---|---|---|
| Phase 1 collection (owned channels, uploads, 30-day retention) | yes | yes | yes | **no**: Day 1 not run | — |
| `is_short_guess` no longer generated (historical values kept) | yes | yes | yes | n/a | owner: when to delete old values |
| Derived metrics (outlier, views/24h, channel avg, age) hidden | yes | yes | yes | n/a | Google: derived-metrics approval |
| Channel profiles + `seed-profiles` with channel ID check | yes | yes | mocked | **no** | — (FuturesTech ID given by owner 2026-12-15) |
| `seed-profiles` re-runs keep your edits (profile text, classification, niche, market only fill empty fields) | yes | yes | mocked | n/a | — |
| One-command live check (`scripts\live_check.ps1` / `cli live-check`), Day 1 + Day 2 | yes | yes | yes (fake API, real database files) | **no**: needs your key | — |
| Add competitor / reference channel by URL | yes | yes | yes | no | — |
| Side-by-side comparison of 2 to 5 channels (`/compare`, `GET /api/compare`): your channels and competitors in the order you pick, raw channel figures and latest uploads with collection times, optional "as of" date; no quota | yes | yes | yes | no | — |
| Classification, review actions, relationships, notes | yes | yes | yes | n/a (no API) | — |
| Discovery: user searches → channels, hits, alerts | yes | yes | yes | **no** | — |
| Daily raw observation of discovered channels | yes | yes | yes | no | — |
| Search YouTube now from Video Research (and `cli search`): typed words, YouTube's own length filter and order (relevance, newest, view count), results in API order with raw views, likes, comments, length and channel figures, Track/Ignore on each channel, earlier runs kept; the same search within 20 h shows stored results instead of spending | yes | yes | yes | **no** | — |
| Track a discovered channel: its uploads are collected daily; "Collect uploads now" button (one channel, about 3 units); tracked count and daily quota estimate on Emerging Channels | yes | yes | yes | no | — |
| Raw view counts by collection date (channel page, `GET /api/channels/{id}/video-observations`): one column per day, raw values only | yes | yes | yes | no | — |
| Emerging Channels page with evidence wording | yes | yes | yes (+ browser render) | no | Google Q9 (the "multiple observations" sentence) |
| Growth labels (recently created, actively publishing, growth suspected, established) | **no**, by design | — | — | — | Google: derived metrics / Q8 |
| Observation counts per channel | **no**, by design | — | — | — | Google Q8 |
| Topic research + research briefs (6 separate sections) | yes | yes | yes (+ browser render) | no | — |
| Topic searches, pinned evidence and coverage: several typed searches per topic with "Run all", per-search latest results in API order, pin videos/channels with a note (also from Video Research results), your stored uploads containing every word of each search, `/topics/gaps` across open topics; briefs carry all of it; user-data export keeps extra searches and pins | yes | yes | yes (mocked API) | **no**: never run against the live API | Google question 10 for IDs kept in pins |
| Reports: daily, weekly competitor, discovery, quota; "changes since previous" | yes | yes | yes | no | — |
| Recurring subjects across titles | **no** (Stage B) | — | — | — | owner + Google (row 37) |
| Audience questions on a topic or channel page (comments containing a question mark, word for word, 30-day rule; switch `YTI_AUDIENCE_QUESTIONS_ENABLED`) | yes | yes | yes | **no** | Google question 6 still open |
| Featured channels on a channel page: the channels its owner features (channelSections.list, 1 unit), new ones added to Emerging Channels as discovered, "featured by" shown on the other side, 30-day rule | yes | yes | yes (mocked API) | **no** | whether channels still publish featured sections is unknown until a live run |
| Keyword sources review (Google Ads Keyword Planner, Google Trends API, vidIQ): none can be stored in the tool today; third-party estimates stay out of it (`docs/KEYWORD_SOURCES_AND_AUDIENCE_QUESTIONS.md`) | n/a (review) | n/a | official pages read 2026-12-14 | n/a | owner: apply for Google Trends alpha if wanted |
| Dashboard, 14 sections, responsive | yes | yes | yes; checked in Chromium at 1280 px and 390 px with mock data, no console errors | no | — |
| Progress feedback on buttons that call YouTube: every button on the page is locked until the reply comes, with a running seconds counter; fixed an older bug where the lock could drop a clicked button's value ("Save and run now" would only save) | yes | yes (script content only) | **no**: not clicked in a real browser this round (no browser installed here) | no | — |
| Automation: `cli daily`, `run_daily.ps1`, Task Scheduler | yes | yes (`run_daily`) | partly: PowerShell not run (no Windows here) | **no** | — |
| Daily run record and same-day retries: each run is a "daily" job (status, errors, step results on Automation); a second run is refused while one is in progress; `daily --check` / `--if-needed`; Task Scheduler tries again at 13:30 and 19:00 only if today's run hasn't succeeded, at most 3 a day | yes | yes | partly: Python side tested; PowerShell and Task Scheduler not run (no Windows here) | **no** | — |
| In-app alerts (no e-mail/push integration) | yes | yes | yes | no | — |
| Local MCP server (16 tools, read-only default) | yes | yes | yes: real stdio subprocess; `claude mcp list` → Connected (Claude Code 2.1.346, Linux) | **no**: not checked on Windows | owner + Google: tool results go to Anthropic as part of the chat (POLICY_COMPLIANCE row 51, question 12) |
| `youtube-business-expert` skill | yes | n/a | not exercised in a separate session | no | — |
| docs/OPEN_SOURCE_RESEARCH.md | yes | n/a | n/a | n/a | — |
| docs/CHANNEL_FUTURESTECH.md (owned, technology) | framework only; **no analysis yet** | n/a | n/a | n/a | owner: watch videos (free) or approve vidIQ/NexLev credits |
| JSON API: discovery queries/run/hits, emerging, classify/review, notes, topics, reports, alerts | yes | n/a | yes (mocked API) | no | — |
| Local-server protection: Host allow-list + cross-site write refusal | yes | yes | yes: real Chromium against uvicorn; same-origin forms work, a cross-origin POST got 403 and stored nothing | no | — |
| Backups: `cli backup` makes an independent snapshot (old backups untouched); a backup is made before any migration and before `fix-ownership`/`groups repair --apply`, and a failed backup stops them; the 30-day cleanup of old backups only runs with `backup --prune-old --apply` (not automatic, see POLICY_COMPLIANCE #54); daily VACUUM of the live DB | yes | yes | yes: CLI run on a file DB; a test proves the VACUUM matters (fails without it) | **no**: PowerShell not run here | — |
| User-data export/import (`export-user-data`, `import-user-data --dry-run`; `backup` also writes an export) | yes | yes | yes: real CLI subprocesses on file databases (export, dry-run, restore into an empty DB, re-import changes nothing, bad file refused) | **no**: not run on Windows | — |
| Database check (`db-info`): which file is in use, where the path came from (`.env`, environment variable or default), whether it existed before the command, migration, branch, per-table counts, other database files in the repo. Export prints the database path and warns when every count is 0; every dashboard page names the database file | yes | yes | yes: real CLI subprocesses on file databases | **no**: not run on Windows | — |
| Market research: one typed search stored per market, English-speaking (US, GB, CA, AU, NZ, IE; language en) or German-speaking (DE, AT, CH; language de), latest results per market side by side (Keyword Research page, `/api/discovery/markets`, `add-query --markets`, `compare-markets`, MCP `compare_search_markets`) | yes | yes | yes (mocked API; real CLI subprocesses) | **no**: never run against the live API | — |
| Saved searches side by side: tick 2 to 5 saved searches (any wording, language or region) on Keyword Research; latest run of each in API order, channel presence table sorted by name, no counts or rankings; reads stored data only (`/keywords/side-by-side`, `/api/discovery/side-by-side`, `compare-queries`) | yes | yes | yes (mocked API; real CLI subprocess) | **no**: never run against the live API | — |
| Upload calendar per channel: stored upload dates on month grids (3, 6 or 12 months) in local time, linked from the channel page; no counts, cadence or best day (`/channels/{id}/calendar`) | yes | yes | yes (stored data) | n/a: no API calls | — |
| Start here page (`/start`): setup checklist in plain words (key, local time, own channels, competitors, searches, first data, last daily run, Windows scheduled task) with the one next step; grouped menu; one help line on every page; empty states that say what to do | yes | yes | yes (+ fresh-database render) | no | — |
| Suggestions page (`/suggestions`): 38 competitor channels and 16 searches for the survival, airgun, crossbow and firearms niches, researched with free web searches (handles matched to channel names, no numbers). Add, Add all per section, Hide. Nothing is stored until the owner presses Add; added searches are `created_by="user"`, US/English, past year, weekly | yes | yes | yes (mocked API) | **no** | the handles are checked against YouTube only when Add runs (1 unit each) |
| Visual redesign (2026-12-15): one design system in `base.html` (violet-pink-orange brand gradient, dark sidebar, light and dark mode, cards, tables, buttons, badges); stat tiles on Overview (counts of the tool's own rows), Start here (progress bar), Suggestions and channel pages (latest raw public counts with collection time); channel pages draw two separate inline-SVG line charts of raw subscriber and total-view counts per collection day, with exact values on hover. No JavaScript libraries or CDN | yes | yes | yes (mocked API) | **no** | not yet looked at in a real browser on the owner's PC |
| `doctor` command: read-only setup check with the exact fix for each problem (Python and venv, git branch and uncommitted files, `.env` not tracked, key set and from where (never printed), the two policy flags, local time offset, database path and migration, last daily run, backups and exports, Windows scheduled task times, folder and `-IfNeeded`, MCP package and registration). Exit 1 on any FAIL; `--json` | yes | yes | yes (scheduled-task check with canned PowerShell output) | **no**: not run on Windows yet | — |
| Privacy policy page (III.A.2) + accept-before-use gate | yes (`/privacy`, footer link on every page) | yes | yes: gate redirects until accepted; `/api` stays open; no response sets a cookie | no | owner: read and edit the text before any Google audit |

## Review fixes (2026-12-14)

Three independent reviews (security and policy, backend, dashboard) found no derived metric and no key leak. They did find these, now fixed, each with a test in `backend/tests/test_review_fixes.py`:

- **Retention:** the 30-day rule used to be skipped whenever collection stopped early (quota, bad key, network). It now always runs, and `cli daily` applies it first, even without an API key. The setting can't exceed 30.
- **Discovery:** a quota stop or one bad search used to lose the channels that the earlier searches had found, and stop the searches after it. Scheduled searches now rotate oldest first, so a per-run cap can't starve the same ones every day.
- **"Any region" / "no date filter"** were silently stored as US / en / 30 days.
- **Exit codes:** `cli daily` now exits 1 (failed) when nothing reached YouTube, for example a dead key, instead of 2 (partial). Known errors print one line instead of a traceback.
- **Dashboard safety:** the `back` form field could redirect to another site; a note's source link could be `javascript:`; a video title could inject a link into a report. All closed.
- **Dashboard usability:**
  - buttons now follow the channel's state (Stop tracking, Restore);
  - bad numbers and blank fields get a plain message;
  - "run" on a missing search says not found;
  - the on/off switch only works for your own channels.
- **Ordering:** with derived metrics off, videos are listed newest first, no longer by view count (POLICY_COMPLIANCE row 8).
- **Other fixes:**
  - a note on a video that retention deletes becomes a general note, instead of attaching to a later video;
  - a channel the API no longer returns is reported, and its uploads aren't requested;
  - import converts time zones to UTC;
  - MCP lookups are exact matches, and its lists are capped at 200.

- **Reports once per day:** a second `daily` run on the same day no longer stores a second copy of that day's reports. A new emerging-channels report is still built when new channels turn up.
- **Your day, not UTC:** the weekly report day and "same day" follow `YTI_LOCAL_UTC_OFFSET_HOURS`. Set it to 5 in `.env` for Pakistan.

Known and not changed:
- The end-of-run VACUUM can report "database is locked" if another program holds a long read; the run then shows partial.

## Windows fixes (2026-12-14), to confirm on your PC

Four faults were reproduced on Linux with a database folder named like `D:\!Zain #1 %x`, and fixed. Each has a test in `backend/tests/test_windows_paths.py` that fails without the fix.

- **`%` in the database path** crashed every command that opens the database (`init-db`, `backup`, `add-query`): Alembic's config reader treats `%` as a variable. Now escaped.
- **`#` in the database path** made `backup` copy an *empty* stray file instead of your database, and create that stray file next to the folder. The read-only SQLite address is now built with `Path.as_uri()`. `!` alone was never a problem.
- **An old backup or export that Windows has locked** (open in DB Browser, Explorer preview, antivirus scan) no longer aborts the run. The new backup or export still stands; `backup` lists the file it could not delete, and the next run retries. Old log files are handled the same way.
- **Console code page**: any non-ASCII text (an emoji in a search, a channel title) crashed the CLI with `UnicodeEncodeError` under cp1252 or when output was redirected. Output now falls back to `\uXXXX` escapes; files and the database keep the real text.
- `run_daily.ps1`: Windows PowerShell 5.1 turns the app's log lines on stderr into terminating errors under `$ErrorActionPreference = "Stop"` when output is redirected (for example `run_daily.ps1 *> run.log`). The script now runs Python under `Continue` and judges success by the exit code. **Not tested**: no PowerShell here.

What only your PC can confirm: the exact error you saw, that `backup` and `export-user-data` succeed from `D:\!Zain\yt_niches`, and that `run_daily.ps1 *> run.log` finishes with exit code 0 or 2.

## Validation

- **Day 1: not done. Day 2: not done.** Both need your API key, so they run on your PC with one command:
  `.\scripts\live_check.ps1` (add `-Query "a search you would use"` if you haven't saved a search yet).
  Run the same line again 20+ hours later for Day 2; it tells you the earliest time. Don't shorten the wait.
- It works in its own database, `data\live_check\validation.db`, never in yours, and runs the real daily job there:
  your three channels from `config/channel_profiles.json`, 60 uploads per owned channel (forces the second playlist page),
  one of your searches, raw observation of discovered channels, all four reports, retention. It also checks error handling
  (unknown handle, nonexistent video, invalid key), that every dashboard and API page loads, that no derived figure appears,
  and that the key is in no response, log, database or output file.
- Day 2 checks that a second raw snapshot exists for each channel and video, that your search ran again without duplicate
  videos or channels, that the daily report says what changed since the previous one, and that discovered channels carry the
  fixed "growth is not calculated" wording. Two snapshots are two observations, not growth.
- Output: `data\live_check\dayN_summary.txt` (PASS/FAIL, counts, channel IDs, error reasons; no key, no titles; copied to
  your clipboard) and `dayN_report_<time>.json` (full record with API data; stays on your PC). Files older than 30 days are
  deleted by the check itself and by the daily run.
- After Day 1 passes it adds your three channels to your own database (fill-empty only, so it never changes anything you
  edited). `-NoSeed` skips that.
- The check spends some of today's quota; the summary prints the exact units by endpoint. Your real database's quota
  counter doesn't see those units.
- `scripts/validate_live.py` (the older two-channel script) still works, but `live_check.ps1` replaces it.
- Nothing in this repo was run against the live API from the cloud session. All "integration tested" results use a mocked API.

### Fault found while building the live check

The live check runs against real SQLite files, and on Day 1 it showed that **retention crashed inside collection on a database
file**: SQLite returns stored times without a time zone, and once the session held snapshots read from the file, the bulk delete
compared them to a time-zone-aware cutoff (`can't compare offset-naive and offset-aware datetimes`). The in-memory test database
never hit it. On your PC this would have logged "retention failed" on every collection. Fixed in `services/collection.py`;
`test_retention_on_a_database_file_with_loaded_rows` fails without the fix.

## Your next steps (in order)

1. `git pull`, then `.venv\Scripts\pip install -r requirements.txt`.
2. Check that `.env` in the repo folder has `YTI_YOUTUBE_API_KEY=...` (it is gitignored). Never paste the key into a chat.
3. `.\scripts\live_check.ps1 -Query "a search you would use"` (leave out `-Query` if you already saved a search). Paste the
   summary back; it is on your clipboard. If it says `mismatch` for an owned channel, say so.
   Then run `.venv\Scripts\python -m backend.app.cli fix-ownership`, read the preview, and run it again with `--apply`
   if the changes are right (it backs the database up first).
4. 20+ hours later, run `.\scripts\live_check.ps1` again for Day 2 and paste that summary back.
5. `.venv\Scripts\python -m backend.app.cli db-info`. The first line is the database every command and the dashboard use.
   If "Other database files" lists one that holds your data, set `YTI_DATABASE_URL` in `.env` to it and run `db-info` again.
6. Open the dashboard (`cli serve`), read and accept the privacy page, and save your own discovery searches (Keyword Research,
   or `cli add-query ... --schedule daily`). None are pre-filled: searches must come from you.
7. Register the MCP server (`docs/MCP_SETUP.md`, steps 3–4) and note whether `claude mcp list` shows Connected.
8. Run `.venv\Scripts\python -m backend.app.cli backup` once by hand and check that it prints no FAILED line.
9. Add `YTI_LOCAL_UTC_OFFSET_HOURS=5` to `.env` so the weekly report lands on your Monday, not UTC's.
10. Re-register the scheduled task if it was registered before 2026-12-14 (`run_daily.ps1` now calls `daily`).

## Waiting on decisions

| Decision | Who | Where |
|---|---|---|
| Derived metrics (averages, rates, ratios, scores, growth labels) | Google | POLICY_COMPLIANCE.md, questions 5, 8, 9 |
| Keeping ignored channel IDs beyond 30 days | Google | question 10 |
| Sorting by raw views (Phase 1 channel table) | Google | row 8 |
| Stage B (recurring subjects) | owner + Google | TOPIC_CARDS.md |
| Delete historical `is_short_guess` values | owner | POLICY_COMPLIANCE.md, open to-do 0 |
| FuturesTech video review method (watch yourself vs. paid connector) | owner | CHANNEL_FUTURESTECH.md §2 |
| Turn on MCP write tools | owner | `.env` `YTI_MCP_ALLOW_WRITES` |

## Checkpoint (resume here)

Last completed: research platform (profiles, discovery, reports, dashboard, MCP server, skill, docs), the privacy page + gate, the research JSON API, the local-server protection, and backups that follow the 30-day rule.
Also done (branch `claude/user-data-export`): user-data export/import; spec audit (2026-12-14); per-market search research.
Audit result: emerging channel discovery, dated history views, review actions, topic briefs, reports, alerts, the MCP tools and the 14 dashboard sections already exist. Growth labels and observation counts stay unbuilt (need Google approval). Day 1/Day 2 validation needs your API key on your PC.
Next engineering actions that don't need approval:
1. FuturesTech (owned, technology) video review from public sources (docs/CHANNEL_FUTURESTECH.md).
2. Phase 7 report archive retention design (POLICY_COMPLIANCE open to-do 3).
