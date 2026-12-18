# Your own channels' analytics (OAuth): owner checklist

**Status, 18 Dec 2026: built and tested with fakes, NOT verified live.** No Google consent has been given and no
authorized request has been made, so this app does not claim working live analytics yet. The public-research
beta does not wait for this: everything else works without it, and the flag stays off until you finish below.

The full reference is [OWN_ANALYTICS_SETUP.md](OWN_ANALYTICS_SETUP.md) (data rules, token storage, quota). This
page is the short list, in order. Only you can do steps 1 to 4: they need your Google sign-in.

## 1. Google Cloud Console (browser, about 10 minutes)
1. https://console.cloud.google.com/ → pick or create a project.
2. **APIs & Services → Library** → enable **YouTube Analytics API** and **YouTube Data API v3**.
   Only if you want thumbnail impressions and CTR later: also enable **YouTube Reporting API**.
3. **Google Auth Platform** (older consoles: "OAuth consent screen"):
   - User type **External**, publishing status **Testing**.
   - **Test users**: add every Google account that owns or manages Survival Pulse Zone, The Survival Legacy
     and FuturesTech (Brand Account managers included).
   - **Scopes**: `.../auth/yt-analytics.readonly` and `.../auth/youtube.readonly` (read-only; the app never
     asks for upload or edit rights).
   - In Testing, Google ends each consent after **7 days**; you then authorize again (step 4).
4. **Clients → Create client → Desktop app** → **Download JSON** → save it as
   `D:\!Zain\yt_niches\data\oauth\client_secret.json`. It must start with `{"installed":`. Never commit it
   (`data/` is git-ignored) and don't share it.

## 2. Switch the feature on
Add one line to your existing `.env` (don't replace the file):

```text
YTI_OWN_ANALYTICS_ENABLED=true
```

```powershell
.venv\Scripts\python -m backend.app.cli own-analytics status
```

## 3. Consent, one channel at a time
A browser window opens for each channel. In Google's chooser, pick **that channel**, not your personal profile.
If the wrong channel is picked, the app says which one it got, stores nothing and you try again.

```powershell
.venv\Scripts\python -m backend.app.cli own-analytics authorize --channel survivalpulsezone
```

```powershell
.venv\Scripts\python -m backend.app.cli own-analytics authorize --channel thesurvivallegacy
```

```powershell
.venv\Scripts\python -m backend.app.cli own-analytics authorize --channel futurestech
```

## 4. The first authorized request
```powershell
.venv\Scripts\python -m backend.app.cli own-analytics fetch
```

Then open http://127.0.0.1:8000/my-channels/private. Optional, later: `own-analytics reach-setup --channel
<name>` previews the impressions/CTR job and `--apply` creates it; the first data arrives about 48 hours later.

## When it counts as verified
Only when all of these are true, and you send me the output of steps 3 and 4:
- `own-analytics status` shows each channel **authorized** for the right channel ID;
- `own-analytics fetch` returns rows from Google for at least one channel without an error;
- `/my-channels/private` shows those rows with their date range, for owned channels only.

Until then every report says "OAuth: not verified live".

## What stays true either way
- Private analytics are requested **only for your own authorized channels**, never for competitors.
- Tokens live in `data\oauth\<channel_id>.json` (DPAPI-encrypted on Windows), never in the database, backups
  or exports. Tester copies never contain them.
- `own-analytics revoke --channel <name>` revokes at Google and deletes the token and that channel's data.
