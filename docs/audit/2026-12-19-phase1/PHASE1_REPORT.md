# Phase 1: stable interactive private beta (19 Dec 2026)

Branch `claude/magical-ritchie-t8iy3l`. Started from `2fdc2d9`, which was already on origin. The Phase 1 commit is
named in the tracker.

## Running application

- Port 8000 was stopped (it ran the old code) and restarted on the Phase 1 code against `data/yti.db`.
- The owner Settings page now shows the running version: `claude/magical-ritchie-t8iy3l @ <commit> · database schema a2c4e6f8b0d1` (screenshot `p1_settings_version.png`).
- **Owner step:** the privacy policy changed in substance (accurate cookie statement, tester sharing disclosed), so its version is now `2026-12-19.1`. Port 8000 asks you to agree once before it opens. I did not agree on your behalf.

## Backup and migration (`backup.txt`, `migrate_dryrun.txt`, `migrate_owner.txt`)

| Step | Result |
|---|---|
| Consistent backup | SQLite online backup API → `data/backups/yti-before-phase1-20261218-215147.db` |
| Backup integrity | `pragma integrity_check` = ok, 0 foreign-key violations, revision `f1b3d5e7a9c2` |
| Dry run | Migrated a copy of the backup to `a2c4e6f8b0d1`: integrity ok, `channel_formats` added, 183 channels and 367 videos unchanged |
| Owner migration | `init-db --apply` made its own backup (`database/backups/yti-before-migration-f1b3d5e7a9c2-20261218-215203.db`), then migrated to `a2c4e6f8b0d1` |
| Data intact after | 2 groups, 9 saved searches, 183 channels, 367 videos, 225 search hits: same as before. Integrity ok. |

`data/yti.db` SHA-256 before: `181A6019…D011C1`. After the approved migration: `94D4EA57…7271CA`. No other change
was made to it: all state-changing tests ran on copies (`audit_p1b.db`, `audit_faceless.db`, the tester copies).

## Tester readiness: what changed

Crawling every page a tester can reach (`scripts/tester_exposure_crawl.py`) found these problems:

1. **Privacy policy.** Testers had to read the owner's policy first. It shows your file paths and `.env` setting names, says "the dashboard sets no cookies" (false: it sets functional cookies, and testers get a consent cookie), and never mentions tester sharing. Fixed:
   - testers now get a policy written for them (`privacy_tester.html`): what their copy holds, its cookies, 30-day retention, and how to get the copy deleted;
   - the owner policy now states the cookies accurately and discloses tester copies.
2. **Retention.** Tester copies never deleted YouTube data, because their automation is off. Fixed: `tester-serve` applies the existing 30-day retention at start and every 12 hours.
3. **Owner setup text shown to testers.** Fixed on these pages:
   - Start here: testers now get a welcome page with a 20-minute test plan and feedback instructions;
   - Overview: the CLI line is hidden;
   - My Channels: the CLI registration steps and Collect button are hidden;
   - Keyword Research: the provider configuration panel is hidden;
   - AI assistant: the `.env` gates and the pause, usage and cache controls are hidden;
   - Trends and Overview: empty states pointing to Automation now point elsewhere;
   - the page help text for the assistant.
4. **Owner admin in the sidebar.** Settings, Automation, Research groups, API Quota and AI settings links are gone. `/quota` and `/groups` are now refused to testers.
5. **Buttons that only led to "Not available".** These are hidden in tester copies:
   - live search, run saved search, add a channel by URL, save a search that can't run.

   The server still refuses them.
6. **Safe local actions newly allowed:**
   - marking a channel as competitor or reference, track/ignore;
   - saving and organizing your own niche categories;
   - hiding suggestions;
   - the rules-only research brief. AI can't be on in a copy where testers save: `interactive_problems` refuses to serve it.
7. **Banner.** It now says what testers can do, instead of "changes are switched off".

Owner guide: `docs/TESTER_ONBOARDING.md`. Technical details: `docs/TESTER_ACCESS.md`.

## Verification

| Check | Result |
|---|---|
| Tester exposure crawl, both copies (`tester_exposure_qa-*.json`) | 160 pages each, all 200. 0 technical or admin text, 0 visible refused buttons, 0 console errors. The tester privacy policy is shown. |
| Visible-browser acceptance, owner copy plus 2 testers (`TESTER_BROWSER_RESULTS.txt`, screenshots) | **81 PASS, 0 FAIL**: faceless flows; tester privacy, welcome, sidebar, no dead buttons; own niche saved; competitor mark; rules-only brief; phone width (390 px) with no sideways scroll; quota and admin POSTs 403; admin pages 403; cross-tester password 401; no cross-copy data; owner DB unchanged during the run. |
| Headed e2e | **250/250** (`E2E_HEADED_REPORT.md`) |
| Real-data audit, fresh copy of the migrated DB | **89 PASS, 1 PARTIAL, 0 FAIL** (same as before; the PARTIAL is still no German-language channels in your data) |
| pytest, full | 1082 passed, 1 failed. The failing test pinned the old, wrong "sets no cookies" sentence; it was updated and passes. |

## Claude budget (your instruction of 19 Dec)

- `.env` now has `YTI_AI_DAILY_LIMIT_USD=5.00` and `YTI_AI_MONTHLY_LIMIT_USD=20.00`. A backup of the previous file is in `data/backups/`, git-ignored and never committed.
- The AI settings page had saved lower overrides ($1 and $10) in `data/ai/admin.json`. Those were raised to $5 and $20, with a backup; all other overrides are unchanged.
- The app reports effective limits of $5.00 a day and $20.00 a month. Spent today: $0.00. This month: $0.014, preserved from the ledger.
- Models were checked against the official Anthropic docs:
  - `claude-haiku-5-5` ($0.10/$0.50 per MTok) and `claude-sonnet-5-5` ($2/$10) are active; the app's price table matches;
  - Opus stays off (`allow_premium: false`), with no automatic escalation;
  - routing: economy tasks use Haiku, the brief uses Sonnet.
- Testers keep AI off. `tester-serve` blanks the key and refuses to start otherwise.

## Decision

**Protected interactive private beta: GO.**
- **Owner steps:**
  1. Agree to the updated privacy policy on port 8000.
  2. Create the real tester copies.
  3. Decide how testers reach them. No public exposure was set up.
- **Remaining operational requirements:**
  - recreate tester copies after a few weeks so their data stays current (retention deletes data older than 30 days);
  - send each password privately.
