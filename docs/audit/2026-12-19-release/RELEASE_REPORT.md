# Protected internal private beta: release report (19 Dec 2026)

**Decision: GO** for 3 trusted testers (tester1–tester3), on the conditions in section 9.

## 1. What is running
- **Running commit:** `225e934` on `claude/magical-ritchie-t8iy3l`. The release scripts and docs are in the
  next commit on the same branch. They don't change the app.
- **Owner dashboard:** http://127.0.0.1:8000, bound to loopback and never tunnelled.
- **Tester address:** sent to you in the session only, not written here.
  - The free ngrok plan gives one address per agent session, and it changes when ngrok restarts. The current
    one is printed by `scripts\release\health.ps1`.
  - The address includes your PC's public IP address. That is acceptable for trusted testers; a paid ngrok
    domain would hide it.

## 2. Owner database
- **Backup first:** `data\backups\yti-pre-release-20261219-000811.db`, taken with the SQLite backup API from a
  read-only connection. Integrity ok; every table's row count matches the original.
- **Migration:** `a2c4e6f8b0d1` → `c6e8a0b2d4f6`, through `init-db --apply`, which made its own backup
  `yti-before-migration-a2c4e6f8b0d1-20261219-000819.db`.
  - After it: integrity ok, and no table's row count changed (183 channels, 367 videos, 8 research jobs and so on).
  - The new columns are present.
- **Tester actions never touched your database.** Its SHA-256 is identical before and after every tester run.
- **Privacy notice:** version 2026-12-19.1 was already accepted (18 Dec, 18:19 UTC); no new acceptance needed.
- **AI settings:** Claude Sonnet only, with $5/day and $20/month limits ($0.51 spent). Opus and premium are off.
- **Visible smoke test:** 13 pages, no console errors and no 5xx (`scripts/release_owner_smoke.py`).

## 3. Tester workspaces
| Tester | Port (loopback) | Groups | Contents |
|---|---|---|---|
| tester1 | 8111 | Firearms / Survival, Technology | 157 channels, 192 videos, 8 saved searches, 18 sample AI ideas |
| tester2 | 8112 | same | same |
| tester3 | 8113 | same | same |

- **Separate everything.** Each copy has its own database (`data\testers\<name>.db`), its own password and its own
  creator profiles and saves.
- **What the copies don't contain:** your channels, notes, briefs, opportunities, settings, AI tables, analytics
  or OAuth data.
- **Secret scan:** the raw database bytes contain no API key and no tester password. Integrity ok.
- **Copies run with nothing that costs money or reaches private data:** no API keys; AI, local LLM, own analytics
  and automation off. Each copy refuses to serve testers if any of these is on.
- **Sample AI ideas:** the 18 Claude ideas from the quality pass (8 scenarios), labelled "Sample AI idea" and
  marked as examples for synthetic test profiles. No API call was made to add them.
- **Test data cleaned:** the acceptance runs' test data was removed afterwards, so every copy starts clean.

## 4. ngrok configuration
**Account limits** (free plan, ngrok docs, checked 19 Dec 2026)
- Up to 3 online endpoints.
- 1 dev domain, and no custom or reserved subdomains. The pinned address was refused: "Only paid plans may create
  endpoints with custom subdomains".
- 20,000 requests and 1 GB out per month.
- A browser warning page ("You are about to visit…") is shown before the site; testers click **Visit Site** once.

**Arrangement**
- **One endpoint.** A single HTTPS endpoint goes to the local tester router `127.0.0.1:8100`, which picks the
  tester's own copy by sign-in name.
  - That was required because the plan can't give each tester its own address.
  - Port 8000 is refused by every script and never configured.
- **Edge policy, on every request:**
  - `basic-auth` with each tester's name and password pair (checked by ngrok before traffic reaches this PC);
  - 404 for `/docs`, `/redoc`, `/openapi*` and `/api*`.
- **The app then checks again:**
  - the password, per copy;
  - the host name (a copy answers only its own expected host);
  - a 10-minute lockout after 10 wrong tries, counted per real client address;
  - the tester-mode blocks.
- Plain http redirects to https.
- **No security switched off.** Host checks, cross-origin protection and middleware are unchanged. The router
  passes the Host and X-Forwarded-For headers through unchanged.
- **Traffic inspection:** default metadata only (header names, not values; no bodies). Full capture is off, as
  it is by default. Router logs hold method, path, status and tester name only.
- **Secrets:** stored only in git-ignored files on this PC: `data\testers\*.json`, `data\release\ngrok_testers.yml`
  and your `ngrok.yml`. A scan found no password anywhere in `docs\` or `scripts\`.

## 5. External browser acceptance (real HTTPS address, visible Chromium)
- **Results:**
  - `acceptance_logs/acceptance_external_1.log`: 37 PASS, 0 FAIL.
  - After an ngrok restart and an address change, `acceptance_logs/acceptance_external_2.log`: 37 PASS, 0 FAIL again.
  - Through the router on this PC: 36 PASS, 0 FAIL.
- **Separate sessions:** each check ran in a fresh browser session.
- **Not covered:** a test from a separate network was not possible from this PC. The test went out to ngrok's
  servers and back in, so the full internet path was used, but from the same connection.

**Covered**
- **Refused (401):**
  - no credentials;
  - a wrong password;
  - an unknown name;
  - tester1's name with tester2's password, and the reverse.
- **Owner and admin pages blocked:** `/settings`, `/automation`, `/my-channels/private` and `/groups` give 403;
  `/docs`, `/openapi.json` and `/api/...` give 404.
- **Paid and admin actions blocked (403):**
  - writing ideas with Claude;
  - saving an AI idea;
  - a live YouTube lookup;
  - saved searches;
  - settings.

  No Claude button is shown to testers.
- **Working for testers:**
  - creator profile save;
  - research by topic;
  - observed sub-niche confirmation;
  - recent videos (30-day and 6-hour windows);
  - the faceless preference;
  - keyword research;
  - saving a rules-based idea, which persists after refresh;
  - sample AI ideas, which open in full and are labelled as examples.
- **Isolation:** tester2 doesn't see tester1's profile or saved idea.
- **Phone width (390 px):** no sideways scrolling on research, ideas and profile.
- **No console errors and no 5xx.**

**Screenshots:** `screenshots/external_*.png`, `local_*.png` and `owner_*.png`.

## 6. What testers can and can't use
**Available:**
- Creator profile.
- Research from one input and Explore Niches.
- Video Research (1 hour to 30 days).
- Keyword, Topic and Audience Research.
- Next-Level Ideas: rules-based, with left-out reasons.
- Saving ideas, notes, keyword lists and channel marks.
- Confirming sub-niches.
- Format preference.
- Viewing the sample AI ideas.

**Owner only, or blocked:**
- Claude features: ideas, briefs, the assistant and saving AI ideas.
- Live YouTube searches, collection and lookups.
- Settings, groups, automation and the JSON API docs.
- Private own-channel analytics, and OAuth (pending your Google consent).

## 7. Operations and onboarding
- **Owner procedures:** [../../RELEASE_OPERATIONS.md](../../RELEASE_OPERATIONS.md). It covers starting, health,
  restarting, emergency stop, password rotation, removing a tester, recovery after a Windows restart, and what
  sleep or internet loss does.
- **Guide to send testers:** [../../TESTER_GUIDE.md](../../TESTER_GUIDE.md). It has a 25-minute plan in plain
  language, the limitations, and how to send feedback.
- **Emergency stop:**
  ```powershell
  powershell -ExecutionPolicy Bypass -File scripts\release\stop_all.ps1 -NgrokOnly
  ```

## 8. Fixes made during the release
1. The router passed a startup option that the installed Starlette no longer accepts. Fixed before any traffic.
2. ngrok refused a pinned address on the free plan. `start_ngrok.ps1` now detects the current address and
   updates and restarts the tester copies by itself.
3. The health check counted ngrok's warning page as "200". It now skips the warning page and correctly
   shows 401.

## 9. Conditions and limitations
- **Your PC must be on and awake** during test hours. Sleep, shutdown or an internet drop makes the site
  unavailable, but no data is lost.
- **The address may change** after any ngrok restart. Run `health.ps1` and send the new address.
- **The free plan's limits** (20,000 requests a month, the warning page) are fine for 3 testers.
- **Stored data only.** Testers see the research stored up to 18 Dec, with no live searches. Copies apply
  YouTube's 30-day data rule by deleting old data.
- **OAuth analytics** are still pending your Google consent; this release doesn't depend on them.
