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
Everything you have researched: your competitors, saved searches, briefs, opportunities and reports for
both groups. If you don't want that, show them a copy instead (below).

## Turn it on (your PC, PowerShell, when you decide)
1. Pick a password of 12+ characters. Add to `.env` (don't replace the file, add two lines):
   ```
   YTI_TESTER_PASSWORD=your-long-test-password
   YTI_TESTER_HOSTS=your-name.ngrok-free.app
   ```
   `YTI_TESTER_HOSTS` is the host name ngrok shows you (without `https://`).
2. Start the dashboard as usual: `.\.venv\Scripts\python.exe -m backend.app.cli serve`
3. In a second window: `ngrok http 8000`
4. Send testers the https address and the password, in separate messages.
5. When testing ends: stop ngrok (Ctrl+C) and remove the two lines from `.env`.

Without the password line, the tunnel address only gets "Testing from outside this computer is off."

## Showing a copy instead of your real data
Make a backup (`backup`), copy that file to e.g. `data\tester.db`, and start a second dashboard on another
port with `YTI_DATABASE_URL=sqlite:///data/tester.db` set in that PowerShell window only
(`$env:YTI_DATABASE_URL="sqlite:///data/tester.db"`), run `.\.venv\Scripts\python.exe -m backend.app.cli serve --port 8001`, then `ngrok http 8001`.

## Checked by
`backend/tests/test_tester_access.py` (mocked; uses the Host header ngrok sends). Not yet tried through a
real ngrok tunnel: that needs your approval and your PC.
