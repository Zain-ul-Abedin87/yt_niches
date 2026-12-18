# Letting other creators test the dashboard (ngrok)

Off by default. Nothing here opens a tunnel; you do that yourself, only when you decide to.

## What a tester gets
- A password prompt (any user name, your test password). After 10 wrong tries from one address,
  that address waits 10 minutes.
- Every research page to look at, and the research-group switch.
- Their own privacy-policy agreement (a cookie in their browser). Your own agreement is never used for them.
- A note at the top of each page: "Test copy: you can look around…".

## What a tester never gets
- Changes of any kind: adding channels, notes, opportunities, searches, collections, reviews.
  None of their clicks can spend your YouTube quota.
- Settings, Automation, your private own-channel analytics, the JSON API (`/api`), the API docs.
- The database file path at the bottom of each page.

A request that reaches the app through a proxy (ngrok adds `X-Forwarded-For`) is never taken for you,
even if the proxy rewrites the host name to `localhost`.

## What testers do see
Only the database the second dashboard runs on. Tester access refuses to switch on while the dashboard uses
your own database (`data/yti.db`): testers get "Testing from outside this computer is off". It works only on a
separate file, started as below. That file is what they see, so put in it only research you're happy to show.
This is a read-only demo of one owner's research for user testing. It is not a multi-user platform.

## Turn it on (your PC, PowerShell, when you decide)
1. Pick a password of 12+ characters. Add to `.env` (don't replace the file, add two lines):
   ```
   YTI_TESTER_PASSWORD=your-long-test-password
   YTI_TESTER_HOSTS=your-name.ngrok-free.app
   ```
   `YTI_TESTER_HOSTS` is the host name ngrok shows you (without `https://`).
2. Start the separate tester dashboard (next section), not your usual one.
3. In a second window: `ngrok http 8001`
4. Send testers the https address and the password, in separate messages.
5. When testing ends: stop ngrok (Ctrl+C) and remove the two lines from `.env`.

Without the password line, the tunnel address only gets "Testing from outside this computer is off."

## Starting the separate tester dashboard (needed)
Use a new, empty database, not a copy of `data\yti.db`: a copy still holds your personal research. In a new
PowerShell window (the setting lasts only for that window):
```
$env:YTI_DATABASE_URL="sqlite:///data/tester.db"
.\.venv\Scripts\python.exe -m backend.app.cli init-db
.\.venv\Scripts\python.exe -m backend.app.cli serve --port 8001
```
For team UAT you can instead fill a new file with made-up demo data (invented UCdemo channels, both groups):
```
.\.venv\Scripts\python.exe -m backend.tests.demo_data data\uat_demo.db
$env:YTI_DATABASE_URL="sqlite:///data/uat_demo.db"
.\.venv\Scripts\python.exe -m backend.app.cli serve --port 8001
```
The tester guide to send testers is in `docs/FINAL_RELEASE_REPORT_2026-12-17.md` section 8.

Add to it only what you're happy to show (a saved search or two run there costs quota as usual). Your usual
dashboard on port 8000 keeps using `data\yti.db` and is never reachable through the tunnel's tester mode.

## Checked by
`backend/tests/test_tester_access.py` (mocked; uses the Host header ngrok sends). Not yet tried through a
real ngrok tunnel: that needs your approval and your PC.

## Interactive test copies for 3–5 trusted creators (added 18 Dec 2026)

Each tester gets **their own database file**, made from your research and holding only the groups you name.
They can save their own work in it, and nothing they do reaches your `data/yti.db`. Your database is only
opened read-only (a SQLite backup snapshot), and the hash checks in the acceptance run confirm it stays unchanged.

```powershell
python -m backend.app.cli tester-create sara --groups technology --hosts sara.localhost
python -m backend.app.cli tester-serve sara
python -m backend.app.cli tester-list
python -m backend.app.cli tester-remove sara --yes
```

- `tester-create` prints the tester's password once. It is stored only in `data/testers/<name>.json` (git-ignored).
  Each copy gets its own port (8101, 8102, …), and there can be at most 5 copies.
- **What is removed from a copy:** groups you did not name and everything in them, your own channels, notes, saved
  briefs, opportunities, keyword lists, reports, alerts, research jobs, quota logs, app settings, AI/LLM tables,
  your own-analytics rows and OAuth authorizations. API keys are never in the database. A test checks the copy's raw
  bytes for secret strings.
- **What a tester can save (their copy only):** channel formats (stored with `set_by = tester`), notes, keyword lists
  and evidence, research topics, saved video ideas (opportunities), research feedback, report drafts, and their
  format preference.
- **What stays blocked (403):** every YouTube search, collection and lookup, AI, settings, groups, automation,
  the JSON API, `/docs`, and your own-channel pages. `tester-serve` starts the copy with empty YouTube and Anthropic
  keys and with AI, LLM, own analytics and automation off. If any of these is on, every tester page refuses to load.
- **Isolation:** each copy has its own password and its own Host name. One tester's password gets a 401 on another
  tester's server, and their saves exist only in their own file.
- **Reaching it from another PC:** that is your decision and is not set up here. Don't use ngrok without deciding
  that separately (see above). On a LAN, pass `--host 0.0.0.0` to `tester-serve` and add the LAN name to `--hosts`.
