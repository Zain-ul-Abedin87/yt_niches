# Own-channel YouTube Analytics (private) — setup

Status (2026-12-16): built and tested with mocked Google responses only. It has **not** been run
against Google, and not on your PC. It stays **off** until you set `YTI_OWN_ANALYTICS_ENABLED=true`.
While it is off, the app makes no OAuth or Analytics call: `own-analytics status` and the page
`/my-channels/private` only say it is disabled and how to turn it on.

## What it does

- Reads YouTube Analytics for **your own channels only**: the channels marked `"classification": "owned"`
  in `config/channel_profiles.json` (today Survival Pulse Zone `UC3mTsRpmU2NX3nlN2x1ojSA`,
  The Survival Legacy `UCjEnj2fYaflPDtcA5ZY-Rew`, FuturesTech `UCz_Myes574ihap2wmMDd45Q`).
  A channel you add to that file later (with `expected_channel_id`) can be authorized the same way.
- **Each channel is authorized on its own**, with its own token file. The channels can sit on different
  Google accounts or Brand Accounts; nothing assumes one account.
- Read-only permissions only: `yt-analytics.readonly` and `youtube.readonly`. No revenue scope.
- After you approve, the app asks Google which channel the approval is for (`channels.list?mine=true`).
  If it is not the channel you are authorizing, nothing is stored and the approval is revoked again.
- Data is stored **raw** (as YouTube returned it) in three private tables
  (`own_channel_authorizations`, `own_analytics_runs`, `own_analytics_rows`). These tables have no link to
  the public competitor tables, and nothing public (pages, reports, comparisons, exports, other MCP tools)
  reads them. A value YouTube did not return is stored as empty and shown as **"not available"**, never 0.
  No growth rates, ratios, scores or rankings are calculated (`derived_metrics_approved` stays off).

## Metrics: checked against Google's documentation (2026-12-16)

| Wanted | API name / report | Status |
|---|---|---|
| Views | `views` | available ([metrics](https://developers.google.com/youtube/analytics/metrics)) |
| Watch time | `estimatedMinutesWatched` | available |
| Average view duration | `averageViewDuration` (seconds) | available |
| Average percentage viewed | `averageViewPercentage` | available |
| Audience retention | `audienceWatchRatio`, `relativeRetentionPerformance` by `elapsedVideoTimeRatio`, one video per request (100 points, 0.01–1.0) | available ([channel reports](https://developers.google.com/youtube/analytics/channel_reports), [dimensions](https://developers.google.com/youtube/analytics/dimensions)); fetched for your top `YTI_OWN_ANALYTICS_RETENTION_VIDEOS` (default 5) videos |
| Subscriber gains / losses | `subscribersGained`, `subscribersLost` | available |
| Traffic sources | dimension `insightTrafficSourceType` | available |
| YouTube search terms | `insightTrafficSourceDetail` filtered `insightTrafficSourceType==YT_SEARCH` | available, **max 25 rows** per request (Google's limit), sorted by `-views` |
| Geography | dimension `country` | available |
| Video-level performance | dimension `video`, sort `-views` | available, max 200 rows (default 50) |
| Impressions, impressions CTR | not in the Analytics API (`adImpressions` there counts **ad** impressions) | From the **YouTube Reporting API** bulk report `channel_reach_basic_a1` (`video_thumbnail_impressions`, `video_thumbnail_impressions_ctr`, per video per day) ([Reporting API channel reports](https://developers.google.com/youtube/reporting/v1/reports/channel_reports)). Needs a reporting job per channel: `own-analytics reach-setup --channel KEY` previews, `--apply` creates it (an existing job of that type is reused). Google makes the first daily report about 48 hours after the job is created; until then, and with no job, it shows "not available", never 0. A newer (backfill) report for the same day replaces the older one. Rows of other channels in a CSV are dropped. `own-analytics reach-remove --channel KEY` deletes the job and the rows. Same read-only scope (`yt-analytics.readonly`); the Reporting API may need to be enabled in your Google Cloud project. |

Period: the last `--days` (default 28) days ending **yesterday (UTC)**. YouTube's own figures for the most
recent days can still change.

## Keeping the data: YouTube Developer Policies III.E.4.b

[Developer Policies](https://developers.google.com/youtube/terms/developer-policies) III.E.4.b allows
Authorized Data from the Analytics and Reporting APIs to be kept as long as needed for the purpose you
consented to, but "the Client must still ensure every 30 days that it is still authorized by the user to
access that data" (and, in the clause's example, that a stored video has not been deleted). This app:

1. re-checks the authorization on every `own-analytics fetch` and `own-analytics verify`: the token must
   still refresh and `channels.list?mine=true` must still return the same channel; it also checks the stored
   video IDs with `videos.list` and deletes the rows of videos that no longer exist;
2. deletes **all** stored analytics of a channel when its last successful check is more than 30 days old,
   or when it was revoked, lost or never authorized. This runs with the daily 30-day retention step (and when
   old backups are cleaned with `backup --prune-old --apply`), needs no network and also works with the flag off;
3. deletes the token and the data at once when Google says the approval is gone (revoked, or expired) or
   answers for another channel. (III.D.2.c asks for deletion within 7 days after a revocation.)
4. `own-analytics revoke` revokes at Google (flag on), deletes the token file and all stored data (III.E.4.g).

When the flag is on, the scheduled daily run (`cli daily`) fetches every authorized channel, and each fetch re-verifies the authorization, so a working daily task keeps the data. Without the daily task, run `own-analytics fetch` or `own-analytics verify` at least once every 30 days, or the data is removed.

Limitation: database backups made before a deletion still hold the old rows until that backup is cleaned
(`backup --prune-old --apply` applies the same rule) or deleted.

## Where the credentials live

- OAuth client file: `data\oauth\client_secret.json` (`YTI_OWN_ANALYTICS_CLIENT_SECRETS`).
- Tokens: `data\oauth\<channel_id>.json`, one per channel (`YTI_OWN_ANALYTICS_TOKEN_DIR`). Never in the
  database, so never in database backups or user-data exports. `data/` is git-ignored.
- On Windows the token is encrypted with **DPAPI** (your Windows user, this PC). Honest limits: DPAPI stops
  someone who copies the file to another PC or account; it does **not** stop a program running as your own
  Windows user. If DPAPI fails on Windows, the app refuses to save the token (`TokenProtectionError`); there is no plain-text fallback. On Linux or macOS the token is JSON with owner-only file permissions.
- The client file is not secret in Google's model for Desktop apps ("Desktop apps are public clients"),
  but keep it out of git and don't share it.

## Google Cloud steps (one time)

You can use the same Google Cloud project as your API key, or a new one.

1. Open https://console.cloud.google.com/ → select or create the project.
2. **APIs & Services → Library**: enable **YouTube Analytics API** and **YouTube Data API v3**.
3. **Google Auth Platform** (older consoles: "OAuth consent screen") → **Get started** / **Audience**:
   - **External** user type. "Internal" needs a Google Cloud organization (Workspace) and only allows its
     members, so it does not fit personal or Brand Account channels.
   - **Personal** mode (if your console offers it) is limited to the single Google account that created the
     app and can never be changed later. Use it only if **all** your channels are reachable from that one
     Google account (Brand Accounts it manages included); otherwise choose External.
   - **Publishing status Testing**: add every Google account that owns or manages one of your channels as a
     **test user** (max 100). Google's rule: authorizations by test users **expire 7 days** after consent. The
     app then reports the channel as "lost" and deletes its data; authorize again. To avoid the weekly
     re-authorization, switch the app to **In production**. With sensitive scopes like `youtube.readonly`,
     an unverified production app shows an "unverified app" warning and has a lifetime cap of 100 users;
     for your own few accounts you can continue past the warning (Advanced → Go to app). Check the current
     wording at https://support.google.com/cloud/answer/15549945.
   - **Data access / Scopes**: add `.../auth/yt-analytics.readonly` and `.../auth/youtube.readonly`.
4. **Clients → Create client → Application type: Desktop app**, any name.
5. **Download JSON** and save it as `data\oauth\client_secret.json` in this folder (it must start with
   `{"installed":`). No redirect URI needs to be added: Desktop clients accept `http://127.0.0.1:<port>`.

## One step list for all three channels (Windows)

Run in `D:\!Zain\yt_niches`. Each step says what kind of step it is. Send me the output of each stage before
the next one; nothing here is done for you.

**Stage 1. Database (writes your database, backup first).** Only if `validate.ps1` hasn't migrated it yet:

```powershell
cd D:\!Zain\yt_niches
.\scripts\validate.ps1 -SkipTests -Migrate        # backup first, then migration to the newest version
```

**Stage 2. Google Cloud (one time, in your browser, your decision).** Follow "Google Cloud steps" above:
enable the two APIs, set up the consent screen, add each Google account that owns or manages one of your
channels as a test user, create a Desktop client and save it as `data\oauth\client_secret.json`.

**Stage 3. Switch the feature on (changes your configuration, your decision).** Add one line to your
existing `.env`. Don't replace the file or any other line in it:

```text
YTI_OWN_ANALYTICS_ENABLED=true
```

Then check (read-only, no network call):

```powershell
.venv\Scripts\python -m backend.app.cli own-analytics status
```

**Stage 4. Authorize each channel (you sign in; one browser window per channel).** Pick the right channel
in Google's chooser each time, not your personal profile:

```powershell
.venv\Scripts\python -m backend.app.cli own-analytics authorize --channel survivalpulsezone
.venv\Scripts\python -m backend.app.cli own-analytics authorize --channel thesurvivallegacy
.venv\Scripts\python -m backend.app.cli own-analytics authorize --channel futurestech
.venv\Scripts\python -m backend.app.cli own-analytics status        # all three should show authorized
```

If you pick the wrong channel, the app says which channel it got, stores nothing, and you can try again.
Survival Pulse Zone and The Survival Legacy stay in the firearms-survival group; FuturesTech stays in
technology. Their analytics are never shown together unless you ask for a cross-niche view.

**Stage 5. First fetch (uses API quota, writes your database).**

```powershell
.venv\Scripts\python -m backend.app.cli own-analytics fetch          # all authorized channels, 28 days
```

Then open http://127.0.0.1:8000/my-channels/private. Claude can read the same stored data with the MCP tool
`get_own_channel_analytics` (only while the flag is on; no network call).

**Optional, later (creates a job at Google, your decision).** Thumbnail impressions and CTR come from the
YouTube Reporting API. Preview first; `--apply` creates the job for one channel; the first data arrives about
48 hours later:

```powershell
.venv\Scripts\python -m backend.app.cli own-analytics reach-setup --channel futurestech
.venv\Scripts\python -m backend.app.cli own-analytics reach-setup --channel futurestech --apply
```

**Upkeep.** `own-analytics verify` re-checks authorization without fetching reports. `own-analytics revoke
--channel <name>` revokes at Google and deletes the token and that channel's stored analytics. While the
consent screen is in Testing, Google ends authorizations after 7 days; authorize again (Stage 4).

## Quota

Each fetch makes per channel: 1 token refresh (if needed), 1 `channels.list` and 1 `videos.list` per 50 stored
videos (YouTube Data API, 1 unit each, counted by Google against the project, not by this app's quota page),
and 5 + up to 5 retention requests to the YouTube Analytics API (its own quota).
