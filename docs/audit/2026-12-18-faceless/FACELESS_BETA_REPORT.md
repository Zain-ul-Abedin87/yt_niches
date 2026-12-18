# Faceless-first research and interactive private beta: report (18 Dec 2026)

Branch `claude/magical-ritchie-t8iy3l`, on top of `06701ae` (pushed to origin before this work started, as authorized).
All browser checks ran in visible (headed) Chromium on Windows 11, against isolated copies of the owner's real data.
`data/yti.db` was opened only read-only (SQLite backup snapshots). Its SHA-256 was the same before and after every
run: `181A6019…D011C1`.
No YouTube quota, AI credits, ngrok, merges or pull requests were used.

## 1. New features

| Feature | What it does | Evidence |
|---|---|---|
| Format preference | "I make Faceless / On-camera / Mixed / All formats", stored in `app_settings`, default Faceless. Shown on Research and Video Ideas. | FMT-PREF-default, FMT-PREF-change |
| Manual channel classification | Faceless / On camera / Mixed / Unknown on the channel page, niche Channels table, Channel Discovery and Competitors. Each save stores who set it (`user`, `tester` or `mcp`), when, and an optional note, and is written to the channel history. "Unknown" deletes the row. **Nothing is guessed. There is no automatic detection and no confidence score.** | FMT-NICHE-classify, FMT-CHANNEL-provenance, screenshots 02, 04 |
| Format filters | All formats / Faceless first / Faceless only / On camera only / Mixed only / Not classified yet, on niche Channels, niche Video Lab, one-input Video Lab, Channel Discovery and Competitors. The default follows the preference: Faceless first only reorders, it never hides channels. | FMT-NICHE-only/unknown/first, FMT-VIDEOLAB-*, FMT-DISCOVERY-filter, FMT-COMPETITORS-filter |
| One-input workflow strip | Research shows the 8 steps (input → niche → channels → videos → keywords → opportunities → ideas → saved research) as links into the existing pages. It is not a new engine. | screenshot 01 |
| Next-Level Ideas upgrade | Each idea has a **Fact** block (niche, why it fits, evidence counts, reference videos with format badges, viewer questions, related keywords, overlap with your uploads) and a separate **Suggestion** block (audience, distinct angle, title starting points, hook, thumbnail concept, faceless production approach, outline). The suggestions are rule-written and labelled as such. Faceless reference channels come first. "Save as video idea" creates an Opportunity with the reference videos as evidence. No search volume, revenue, outlier or viral claims. | IDEA-sections, IDEA-save, screenshots 08, 09 |
| Interactive tester copies | `cli tester-create / tester-serve / tester-list / tester-remove`. Each tester has their own database file with only the approved groups, their own port and password, and saving switched on. Quota, AI, admin and settings stay blocked. At most 5 copies. Details: `docs/TESTER_ACCESS.md`. | TST-* rows (2 testers), unit tests |

## 2. Bugs fixed in this milestone

- **W-05:** the Niche Ideas note now says "No *other* shared wording stored yet for these seeds".
- **W-06:** weak phrase fragments are dropped. A phrase that is a cut-down copy of a longer phrase with exactly the same videos and channels ("pcp air" next to "pcp air rifle") is removed. Broader keywords with more evidence stay, and so do phrases whose longer form only adds the typed word.
- **W-07:** opportunity history shows `YYYY-MM-DD HH:MM UTC`, not ISO time with microseconds.
- **W-08:** a niche from another research group is suggested only when at least 2 words are shared, not 1 ("gadget" alone no longer suggests Firearms).
- **W-09:** the Channel country inputs have the short accessible name "Channel country".
- Ideas page help text: it no longer says titles come only from Claude. It explains rule-written suggestions versus facts.
- **Found during testing and fixed:**
  - the format form's hidden label made the niche Channels table scroll the whole page sideways (2 e2e failures);
  - the tester refusal page caused a favicon 404 in the console.

## 3. Remaining (not blocking the beta)

- **W-10:** export is still CLI-only (low priority, as instructed).
- **NC-17 PARTIAL:** the owner's data has no German-language channels, so the language filter can't be shown to return rows. This is a data gap, not a code fault.
- Classifications start empty. Faceless-first ordering only helps once channels are classified, and the evidence line says "None of the reference channels is marked faceless yet" until then.
- **Owner database migration:** the server refuses to migrate on its own (by design). The owner database needs one `python -m backend.app.cli init-db --apply` (backup first, automatic) to add the `channel_formats` table, before port 8000 can run this code. It was not run on `data/yti.db`.
- Remote access for testers (ngrok or LAN) needs a separate owner decision.

## 4. Regression results (final code)

| Check | Result |
|---|---|
| pytest, full | **1078 passed, 0 failed** (first run found 1 regression from the W-06 change, fixed; `logs/faceless_beta/pytest_full_2.txt`) |
| Headed e2e `scripts/e2e_browser.py --headed` | **250 passed, 0 failed** (`E2E_HEADED_REPORT.md`) |
| Real-data audit `scripts/audit_browser.py --headed`, fresh copy (`data/audit_final2.db`) | **89 PASS, 1 PARTIAL, 0 FAIL**, same as the last milestone (`REAL_DATA_AUDIT_REPORT.md`) |
| Faceless + tester acceptance `scripts/faceless_beta_browser.py --headed` | **61 PASS, 0 FAIL** (`FACELESS_TESTER_BROWSER_RESULTS.txt`, 17 screenshots) |
| Owner `yti.db` hash | unchanged |

### Tester acceptance in detail (2 copies: `qa-tech` = Technology, `qa-fire` = Firearms / Survival)

- **Copy contents.** Only the approved group was in each copy: qa-tech had 79 channels and 92 videos, qa-fire had 78 channels and 100 videos. The source has 183 channels. Neither copy had owned channels, owner notes, settings or keys.
- **Saves.** Each tester saved a channel format (stored `set_by = tester`), a note and a keyword list, through the real forms.
- **Refused pages.** `/settings` and "Run saved search" showed the "Not available in the test copy" page.
- **Blocked POSTs (403):** collect, daily, AI brief, groups, live lookup, saved searches, niche save, channel collect, AI admin.
- **Closed GETs (403):** `/api/channels`, `/docs`, `/automation`, `/ai-admin`, `/my-channels/private`.
- **Isolation.** One tester's password got **401** on the other tester's server. Each tester's note was absent from the other's database.

## 5. Competitor study (public pages only, 18 Dec 2026)

Read from public homepage and feature pages; no accounts used. Nothing was copied.

- **NexLev:** curated niche database with many filters, Video Lab "idea engine", and estimated revenue (labelled "some data is estimated").
- **vidIQ:** Daily Ideas, AI Coach, keyword research and outliers. The page doesn't explain what evidence backs an idea.
- **TubeBuddy:** keyword explorer with search volume, next-video ideas, niche insights and a revenue calculator (an estimate).
- **ViewStats:** outlier videos, competitors, thumbnail search and research boards.
- **UTubeRadar:** researched niche records with sources, a research date, and verified, estimated and editorial statements kept apart.

How this app compares:
- It now matches the faceless focus that several of these tools advertise, without inventing a detector. Classification is the creator's own call, with provenance.
- Its ideas show their evidence and keep facts apart from rule suggestions, closest to UTubeRadar's labelling.
- It still adds no estimated revenue, search volume or outlier scores (policy). That is the main gap against NexLev, TubeBuddy and vidIQ.
- Unlike NexLev, which per its FAQ offers no team plans, it now has isolated per-tester workspaces.

## 6. Usefulness rating (faceless creators and automation teams)

- **Before: 6.5/10.** No format awareness. Ideas mixed facts and suggestions. Testers could only look around.
- **After: 8/10.** What earns it:
  - a format preference and manual classification that steer the order of every channel list and the ideas;
  - ideas with titles, hook, thumbnail concept and a faceless production plan, clearly marked as suggestions, saved with one click as evidence-backed video ideas;
  - a visible step-by-step workflow from one input;
  - testers who can do real work in their own copy.
- **What holds it below 9:**
  - no estimated demand or revenue figures (by policy);
  - suggestions are rule-written unless the owner turns on Claude;
  - classifications start empty.

## 7. Beta readiness

**GO** for an interactive private beta with 3–5 trusted creators, on local or LAN test copies, once the owner:
1. chooses the groups for each tester;
2. runs `tester-create`;
3. decides how testers reach it (ngrok needs separate authorization).

**Blockers:** none in code. The one owner step is migrating `data/yti.db` before upgrading the main dashboard on port 8000.

## Data kept for review (not deleted)

- `data/audit_faceless.db` (port 8012) and `data/audit_final2.db` (port 8013): isolated owner-mode copies, both migrated.
- `data/testers/qa-tech.db` and `data/testers/qa-fire.db` (ports 8101 and 8102), plus their configs. Remove with `tester-remove NAME --yes` when done.
- Older copies are unchanged: `data/audit_copy.db`, `data/audit_final.db`, `data/audit_final_run1.db`.
