# Phase 3: advanced analytics and Algorithm Coach (19 Dec 2026)

Branch `claude/magical-ritchie-t8iy3l`. Migration `b4d6f8a0c2e3` (opportunity outcome columns).

## What already existed (inspected first, not rebuilt)

`services/own_analytics/` (1,116 lines, built 16 Dec, tested only with mocked Google responses):

- **OAuth.** PKCE plus state on a loopback redirect, read-only scopes only (`yt-analytics.readonly`, `youtube.readonly`). Any monetary or write scope is refused.
- **Tokens.** One token file per owned channel under `data/oauth/`, which is git-ignored and kept out of backups and exports. Refresh is supported.
- **Revoke.** Revoking at Google also deletes the stored rows.
- **Identity check.** After consent the app checks which channel it got (`channels.list?mine=true`). A wrong channel is revoked and nothing is stored.
- **Reports.** Channel daily, top videos, traffic sources, YouTube search terms (max 25), geography, and retention for the top 5 videos.
- **Impressions and CTR.** These come only from the Reporting API job `channel_reach_basic_a1`; until it delivers they show "not available", never 0.
- **Separation.** Raw private tables with no link to competitor data. No derived rates.
- **Off by default.** Feature flag `YTI_OWN_ANALYTICS_ENABLED=false`. While it is off, nothing calls Google.

## What Phase 3 added

| Area | Change |
|---|---|
| Algorithm Coach (`/coach`, under More tools) | Rules only: no AI and no network calls. It has four labelled kinds: **FACT**, **OBSERVATION**, **HYPOTHESIS** and **RECOMMENDATION**.<br>• **Facts:** 20, paraphrased from 6 official pages (How YouTube Works, the Discovery FAQ, the impressions/CTR, retention and impressions help pages, and the Analytics API data model), each linked, read 18 Dec 2026.<br>• **Observations:** counts from your own stored uploads (90-day cadence, length, title length, publish hours). When a channel has been authorized, also your private retention and CTR ranges, always with the analytics delay stated.<br>• **Hypotheses:** worded as possibilities.<br>• **Recommendations:** each cites the facts it rests on.<br>• No score, ranking, prediction or growth rate. Respects the research-group scope. Never reads private data for channels you don't own. |
| Feedback loop | On a saved idea (`/opportunities/N`), "After publishing" links the video you made from it (a link or an 11-character id; junk input is refused). Linking fetches nothing and is recorded in the idea's history.<br>The section shows the idea's hypothesis next to the stored public counts, each with when it was collected and how many hours after publishing.<br>For your own authorized channels it also shows the private analytics row, with "not available" for anything missing. A competitor's video gets public counts only, with a note saying why. Unlink is available. Testers can use it in their own copy. |

## OAuth analytics: BLOCKED on owner action (Google console + consent)

Nothing on the app side is missing. The live run needs three things only you can do:

1. In Google Cloud Console, create (or reuse) a project. Enable the **YouTube Analytics API**, the **YouTube Data API v3** and, for impressions and CTR, the **YouTube Reporting API**.
2. Set up the OAuth consent screen (External, Testing, with your Google account as a test user). Create a **Desktop app** OAuth client and save its JSON as `data\oauth\client_secret.json`. Never commit it; the folder is git-ignored.
3. Set `YTI_OWN_ANALYTICS_ENABLED=true` in `.env`. Then, per channel, run `python -m backend.app.cli own-analytics authorize --channel KEY` and approve in the browser window that opens. Only you can give that consent.

Until then the analytics, coach and outcome pages honestly say private data is off. I made no call to Google's analytics endpoints, and none is possible without consent. **Status: BLOCKED (owner consent and console setup). Code and mocked tests: ready.**

## Verification

- **New tests:** `backend/tests/test_phase3_coach_outcomes.py`, **18 passed**. Covered:
  - parsing video links and refusing junk;
  - history recorded; public counts and hours after publishing;
  - an unknown video is said to be unknown, not fetched;
  - a competitor video never reads private rows;
  - an owned private row shows "not available";
  - unlink; page refusal and link;
  - every fact links an official YouTube or Google page, with no promise words;
  - each statement kind stays separate and cites real facts;
  - private observations only for owned channels; page labels.
- **Visible browser** (`scripts/phase3_browser.py --headed`, isolated server 8015): **18 PASS, 0 FAIL**. Covered:
  - coach opened from the sidebar; labels; official sources only; no score words; private-off note; group scope;
  - saving an idea; junk link refused; owned video linked with counts and hours; private note;
  - history; Back and Forward; competitor link with public counts only; unlink;
  - OAuth page off; 390 px phone width; 0 console errors; no 5xx.
  - Screenshots in `screenshots/`.
- **Migration:** dry run on a copy, then `--apply` (a backup is made first). `a2c4e6f8b0d1 → b4d6f8a0c2e3`; integrity ok; 367 videos intact.
- **Full regression (final code):** 1126 passed, 0 failed. The earlier full run had 1107 passed and 1 failed. The failure was schema drift that existed only while the model column was ahead of its migration; it passes now.

## Decision

- **OAuth analytics:** NO-GO for use until you complete the console setup and consent; then a CONDITIONAL GO after one supervised live run per channel.
- **Algorithm Coach and the feedback loop:** GO for the private beta, being rules-only, sourced, free and with no AI spend.
