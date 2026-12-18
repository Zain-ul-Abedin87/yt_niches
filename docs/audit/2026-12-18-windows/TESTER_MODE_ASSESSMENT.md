> **Status 18 Dec 2026: implemented** (owner approved the smallest safe architecture). See `docs/TESTER_ACCESS.md`
> "Interactive test copies" and `docs/audit/2026-12-18-faceless/FACELESS_BETA_REPORT.md`.

# Internal tester access: what works today and the smallest safe next step (18 Dec 2026)

Testers are non-technical YouTube creators. The question was: what is the smallest safe way to let them explore
niches, discover channels, research videos, search stored research, get keyword suggestions, review opportunities,
generate or review ideas and save research, without touching the owner's database, credentials, YouTube quota or
AI budget? Multi-user SaaS, billing and public deployment are out of scope.

## What exists at this commit (checked in code and by tests)

| Safeguard | How it works | Evidence |
|---|---|---|
| Separate copy | Tester access refuses to start when the server runs on the owner's personal database (`personal_database()`); the owner must start a copy | backend/app/main.py `local_only`, test_tester_access.py |
| Password | HTTP Basic, password of 12+ characters, 10 wrong tries locks a client out for 10 minutes; the lockout ignores a caller-chosen forwarded address (BUG-13) | tester_access.py, test_bug13 |
| Look only | Testers can only send GET/HEAD; the only POSTs allowed are choosing a research group and accepting the privacy notice | `OPEN_POSTS` |
| Closed pages | /api, /docs, /redoc, /openapi.json, /settings, /automation, /my-channels/private and /ai-admin answer 403 | `CLOSED_PREFIXES` |
| Banner | Every page says "Test copy: you can look around and switch research groups" and hides the database path and the missing-key banner (UX1) | base.html, test_ux1 |

So today testers get a **protected read-only demo**: they can look at everything the owner already researched, in
both groups, and use every filter, sort and search box (those are GET forms). They cannot save anything, and they
cannot research a niche of their own.

## What a tester can and cannot do in the read-only copy

| Task | Read-only copy today |
|---|---|
| Explore niches, filter and sort | Yes |
| Discover channels, Video Lab, country/language/size filters | Yes (stored data only) |
| Search existing research (one-input research, global search) | Yes, on stored data |
| Keyword suggestions, did-you-mean, side by side | Yes (GET pages) |
| Review opportunities and ideas pages | Yes |
| Save a search, run a search, collect channels | No (blocked, and there is no YouTube key in the copy) |
| Record keyword evidence, save an idea, save research, notes | No (POST blocked) |
| AI Research Assistant with Claude | No (POST blocked; AI off in the copy) |

## Smallest safe interactive option (recommended, not implemented: needs the owner's approval)

One isolated SQLite copy **per tester**, served by its own local process, with writes allowed only for actions that
stay inside that copy:

1. `python -m backend.app.cli backup` then copy the backup to `data/testers/<name>.db` (sqlite backup API, never a
   file copy of a live WAL database).
2. Start that copy with: no `YTI_YOUTUBE_API_KEY`, `YTI_AI_ASSISTANT_ENABLED=false`, `YTI_AI_PROVIDER=rules`, no
   `YTI_ANTHROPIC_API_KEY`, `YTI_LLM_ENABLED=false`, `YTI_OWN_ANALYTICS_ENABLED=false`,
   `YTI_AUTOMATION_DISCOVERY_ENABLED=false`, a tester password and a port of its own. The script
   `logs/windows_acceptance/start_audit_server.ps1` from this run is already that recipe for one copy.
3. A new setting (e.g. `YTI_TESTER_CAN_SAVE=true`) that extends `OPEN_POSTS` with a fixed allowlist of
   local-only writes: keyword evidence, opportunities (create, edit, status), saved research, keyword lists,
   notes and channel labels. Everything that could spend quota or money stays blocked by path, even though the copy
   has no key: running or saving searches, collect, AI briefs, own analytics, automation, settings, groups admin.
4. The owner throws a copy away after the test and keeps the owner database untouched.

Cost: about half a day of work (the setting, the allowlist, tests that every allowlisted POST writes only to the
copy and every quota/AI path is still 403). Risk: low, because the copy has no credentials at all, so even a
mistake in the allowlist cannot spend quota or AI budget. What it does **not** give: a tester cannot research a
brand-new niche, because that needs YouTube quota. The owner can run 1-3 searches per tester niche beforehand in
his own copy and hand that over (about 100 units each).

## Readiness

| Release | Ready? | Why |
|---|---|---|
| Protected read-only demo (one shared copy, password, owner-guided) | **Yes, with conditions** | All safeguards above are in place and tested; the owner must start it on a copy and must not expose it through a public tunnel without his own decision (ngrok was not used in this audit) |
| Interactive internal creator testing (testers save their own research) | **Not yet** | Needs the per-tester copy and the save allowlist above (about half a day), plus pre-run searches for each tester's niche |
