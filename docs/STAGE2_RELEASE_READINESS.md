# Stage 2 release-readiness audit (Milestone H)

Written 18 Dec 2026 on claude/phase-a for docs/NICHE_RADAR_AND_DISCOVERY_EXPANSION.md
(§23, §25 Milestone H, §26, §27). Statuses use the §26 words. "Implemented" means
built and passing mocked tests on Python 3.12 and 3.13 in the build environment.
It becomes "Independently verified" only after the owner's own pytest and browser
run on his PC. Mocked tests are never live validation.

## 1. Where each milestone stands

| Milestone | Status | Last evidence |
|---|---|---|
| A gap analysis | Implemented | docs/UTUBE_RADAR_GAP_ANALYSIS.md |
| B Niche Radar | Independently verified | his PC at 6bc5e30: pytest 907 passed, e2e 237/237 |
| C discovery presets | Independently verified | same run |
| D languages, RTL | Independently verified | same run |
| E niche tables, Video Lab | Independently verified | same run |
| F keywords, openings, references | Independently verified | his PC at e74d996: pytest 938 passed, e2e 242/242 (report data\e2e\20261218-073215) |
| G refresh, quota estimate, MCP | Independently verified | his PC at e74d996: pytest 938 passed, e2e 242/242 (report data\e2e\20261218-073215) |
| H regression and this audit | Independently verified | his PC at e74d996: pytest 938 passed, e2e 242/242 (report data\e2e\20261218-073215) |
| I live validation | Partial: live run done (07:43 PKT); link-query verified and six searches linked on his PC (09:48 PKT); both niche main pages checked in his browser (09:52 PKT); title-escaping defect fixed in 17f1163 and verified on his PC (10:18 PKT: pytest 948 passed, e2e 242/242); browser recheck of the firearms title and the sub-pages pending; independent browser audit F11-F15 fixed here, his PC check pending. **Open.** | section 5, Milestone I results and audit F11-F15 |

## 2. What the Milestone H regression covers

tests/test_stage2_regression.py walks every niche page (detail, channels, Video
Lab, ideas, refresh) for three default categories in both research groups:

- History, researched with a German seed and a German channel.
- Documentary, researched with a misspelled seed ("documentry battle") and an
  Arabic channel with hidden subscribers.
- Business, not researched.

It checks, on every page: no page load calls the YouTube API; no server error;
an owned channel found by a search never appears; the other group sees none of
these channels; German and Arabic titles come back unchanged; the misspelled
seed is shown as typed, not corrected; a not-researched niche says so; and the
data parts of the pages carry no invented-metric words (viral, outlier, search
volume, keyword difficulty, RPM, revenue, trending now, views per day, growth
or breakout score). The explanation paragraphs that say these figures are off
are excluded from that word check on purpose.

## 3. Defect found and fixed in this audit

Quota wording. Seven places told the owner that one YouTube search costs 100
quota units. The official quota cost page
(https://developers.google.com/youtube/v3/determine_quota_cost, read 18 Dec
2026) says search.list has its own bucket of 100 per day and each call costs 1.
The app's quota tracker already counted it that way (collectors/quota.py:
search.list in the "search" bucket, search_daily_budget 100), so only the
wording was wrong. Fixed in ui.py, research_workflow.py, research_brief.py,
intelligence.py, keywords.html, niche.html and niche_ideas.html, plus the
gap analysis, requirements matrix and tracker. The niche ideas page now points
to the niche's refresh page for running a search.

## 4. §18 quota review (no new code needed)

| Item | What the code does |
|---|---|
| Search cost | 1 call from the separate 100-call daily bucket (checked above) |
| Channel and video metadata | channels.list and videos.list batched 50 IDs a call, IDs de-duplicated first (youtube_client.py) |
| Upload playlists | playlistItems.list, 50 per page, stops at the requested limit |
| Repeat-run guard | a search that ran in the last 20 hours is skipped unless forced (discovery.py) |
| Duplicate channels | a known channel gets another event, never a second row |
| Budget check | our own ceiling is checked before calling Google; Google's quotaExceeded stops the run until midnight Pacific |
| Retries | transport errors retried with backoff, a fixed number of times |
| Estimate before a run | /niches/{slug}/refresh shows an upper bound and refuses Run when it doesn't fit |
| Page loads | never call the API (regression test above) |

No index, cache or extra service was added: nothing measured called for one.

## 5. Milestone I: live validation plan (needs his approval)

Nothing here runs until he approves it in one message. The searches are his
to choose; the plan below is a proposal.

| Step | What runs | Quota (upper bound) |
|---|---|---|
| 1 | 6 saved searches he picks: 3 in technology, 3 in firearms-survival, one of them not in English | 6 of the 100 daily searches |
| 2 | channels.list and videos.list for what those searches find (at most 50 results each) | at most 12 units of the 10,000 daily |
| 3 | He opens each niche's channels, Video Lab, ideas and refresh pages and marks wrong channels "not relevant" | none |

Total upper bound: 6 searches and 12 other units. The refresh page shows the
exact estimate before he presses Run, and he presses it himself. Nothing
changes his database except the new search results and his own labels, which
is what a normal run does. Take a backup first with `.venv\Scripts\python -m backend.app.cli backup`.

What we would check: are the found channels on topic, are his own channels
left out, are the groups kept apart, do non-English titles show correctly, and
does the quota page match the estimate.

## 6. Still blocked or deferred

- Derived metrics, breakout and outlier labels, growth: Google approval needed.
- Search volume, keyword difficulty, CPC, RPM, revenue: no permitted source.
- Stored embeddings and clustering: off by his 17 Dec decision.
- Windows Task Scheduler: not registered; needs his separate yes.
- ngrok tunnel: not opened; needs his separate yes.
- Stage 3 (templates, video production): roadmap only.

## 7. Windows verification command

```
cd "D:\!Zain\yt_niches"
git pull
.venv\Scripts\python -m pytest -q
.venv\Scripts\python scripts\e2e_browser.py
```

### Milestone I status (18 Dec 2026, 07:34 PKT)

- Plan approved by him ("Plan aage chalao"). No live search has run for Milestone I yet.
- His `list-queries` shows only three saved searches: #1 "glock", #2 "amzaon" (typo), #3 "walmart", all US/en. None is a technology search and none is non-English, so six searches matching the plan (3 technology, 3 firearms-survival, at least one non-English) do not exist yet.
- Next: he types the six searches himself with `add-query ... --group ... --schedule manual` (stores a row, no YouTube call), then takes a backup and runs exactly those six with `discover --query`.
- His quota before the run: search 1/100, other 11/9000 (Pacific day).

### Milestone I results: LIVE run on his PC (18 Dec 2026, 07:43 PKT)

This is live YouTube Data API evidence from his own machine and database, kept separate from every mocked test result in this document.

- He saved six searches himself with `add-query` (no API call): #4 "best smartwatch 2026", #5 "ai gadgets 2026", #6 "beste smartwatch 2026" (DE/de) with `--group technology`; #7 "pcp air rifle review", #8 "survival gear review", #9 "crossbow hunting" with `--group firearms-survival`; all `--schedule manual`.
- Backup before the run: `yti-20261218-074316.db` plus user-data export `yti-user-data-20261218-074316.json` (existing backups not touched).
- `discover --query 4 5 6 7 8 9`: job 8, status succeeded, all 6 searches run, 0 skipped, 0 errors, 150 hits recorded, 142 videos recorded, 113 new channel IDs. None of his three owned channel IDs is among the new channel IDs.
- Quota after the run (Pacific day): search 7/100 (was 1, so 6 units: 1 per search call, matching the official quota page and the plan); other 17/9000 (was 11, so 6 units, inside the planned limit of 12).

Defect found by the live run (not visible in mocked tests, because the tests always saved searches with `--niche`):

- An Explore Niches category counts a saved search only if its text exactly equals a category seed, or its niche is named like the category. The six searches were saved with a group but no niche, and none of their texts is a seed, so every niche page would still say "not researched" even though the results are stored.
- Fix (commit after 89d97cc): new command `link-query ID... --niche NAME` puts existing searches under a niche (creating it in the searches' group). It changes only the niche link: never the text, region, language, schedule, group or stored results, and it calls nothing. It refuses unknown numbers, searches from two groups at once, and a niche that belongs to the other group, and changes nothing when it refuses. `add-query` now prints a note when no category counts the new search, and `list-queries` now shows each search's group and niche. Tests: backend/tests/test_link_query.py (7).
- Next on his PC: pull, run pytest and the browser e2e, then link the six searches (a small write to his database: six niche links, no quota) and check the niche pages for both groups.

### Milestone I: link-query verified on his PC (18 Dec 2026, 09:48 PKT)

Run on his PC at 47e7c8c, after `git pull` (fast-forward, 5 files):

- pytest: 945 passed (607.6 s).
- Browser e2e: 242 passed, 0 failed (report data\e2e\20261218-094429\report.md).
- `link-query 4 5 6 --niche Technology`: each of #4, #5, #6 printed "Explore Niches categories: Technology".
- `link-query 7 8 9 --niche "Firearms and survival"`: each of #7, #8, #9 printed "Explore Niches categories: Firearms and survival".
- `list-queries` afterwards: #4-#6 group=technology niche=Technology, #7-#9 group=firearms-survival niche=Firearms and survival; text, region/language (#6 stays DE/de), schedule (manual) and last_run (2026-12-18 02:43:17 UTC) unchanged. #1-#3 untouched. No quota used.

Still pending: opening /niches/technology?group=technology and /niches/firearms-and-survival?group=firearms-survival (and their channels, videos, ideas and refresh pages) in his browser, checking each shows the stored results and nothing from the other group, and marking any wrong channel "Not relevant".

### Milestone I: niche pages in his browser (18 Dec 2026, 09:52 PKT)

Two screenshots from his own browser (Chrome, 127.0.0.1:8000), main pages only:

- /niches/technology?group=technology: "Showing Technology only", Researched, last researched 2026-12-18 02:43 UTC, saved searches 3 (3 run), 58 channels stored, languages unknown 56 / en 1 / hi 1; channel examples Mike O'Brien and YouFact Tech; video examples "Best Smartwatch 2026 (I Tried Them All)" and "25 Coolest AI Gadgets of 2026". All from the technology searches.
- /niches/firearms-and-survival?group=firearms-survival: "Showing Firearms / Survival only", Researched, last researched 02:43 UTC, saved searches 3 (3 run), 56 channels stored, languages unknown 52 / en 4; channel examples Fowler X-TRA and Kent Survival Gear & Review; video examples from the firearms searches. Nothing from the technology group visible.

Defect found (real browser, live data): a video title showed as "PCP Air Rifle ... Unboxing &amp;amp; Test" (seen as "&amp;"). Cause: search.list returns snippet titles HTML-escaped, the hit title was stored as returned, and the page escaped it again. videos.list and channels.list titles are plain, so only search-hit titles were affected (niche pages, keyword, trends, channel, markets, emerging, reports, CLI, MCP, API).

Fix (this commit, here, mocked tests only): `DiscoveryHit.video_title` uses a `SearchSnippetText` column type that decodes HTML entities on write and on read. No migration and no change to stored rows: rows saved before the fix read correctly. The test fake now escapes search.list titles like the real API. New tests: backend/tests/test_search_snippet_titles.py (new hits, rows saved before the fix, niche page over in-process HTTP). Full suite 945 passed, 3 skipped on Python 3.12 and 3.13. Not yet verified on his PC or in a browser.

Still pending: his PC run of the fix (pytest + e2e) and a recheck of the firearms page, plus the channels, videos, ideas and refresh pages of both niches.

### Milestone I: title fix verified on his PC (18 Dec 2026, 10:18 PKT)

- Commit: 17f1163 (fast-forward from 47e7c8c).
- pytest on his PC: 948 passed, 0 failed (602 s). This includes the 3 new tests in backend/tests/test_search_snippet_titles.py.
- Browser e2e on his PC: 242 passed, 0 failed (report data\e2e\20261218-101447\report.md).
- What this proves: the decoding fix runs on his Python 3.12.10 and broke no other page. The new tests use a mocked search.list, so they are not live evidence.
- Not yet checked: the firearms niche page in his browser after the fix (the title should read "Unboxing & Test"), and the Channels, Videos, Ideas and Refresh sub-pages of both niches. No quota was used and his database was not changed by this step.

### Milestone I audit F11-F15 (18 Dec 2026, ~11:30 PKT, fixed here, not yet checked on his PC)

He had his 8 niche sub-pages on 127.0.0.1:8000 inspected (firearms 56 channels, tech 58, 3 searches each,
quota search 7/100). Each finding was checked against the source code before changing anything. Tests use a
live-shaped fixture (8 channels in two groups, 6 searches linked to the two niches, one discovery run) in
backend/tests/test_milestone_i_audit.py (29 tests; 15 of them fail on the code before this fix). Mocked:
no live API call, no quota, nothing written to his database.

| Finding | Confirmed in source? | Cause | Fix |
|---|---|---|---|
| F11 Ideas said no search had run, 0 keywords | Yes | Openings matched the exact seed only; keyword evidence ignored channels found by search (they are stored turned off) | Ideas uses the same group-scoped searches as Channels, Video Lab and Refresh; lists them with exact/related labels; keywords come from wording 2+ channels share; says when evidence is thin instead of inventing keywords |
| F12 "pcp air rifle review", "survival gear review", "crossbow hunting" not counted for their sub-niches | Yes | Sub-niche status matched exact seed text only | `map_query`: exact match first, else a search containing every word of a seed or sub-niche is "related" (word rules, no embeddings, no new metric); Explore Niches, Ideas and the tables use it |
| F13 "Unboxing &amp;amp; Test" | Not reproduced on current code | 17f1163 decodes search titles; a server started before that pull still serves old code | Tests write a raw escaped title and check the text of 13 pages; e2e checks the DOM text of the 5 niche pages. Restart the dashboard after pulling |
| F14 Both Refresh pages showed the same 150 results, 113 new channels | Yes | Run totals cover the whole run (both niches' searches) | Kept and labelled "Whole run, including N other searches"; added "This niche: X stored results, Y new channels" from stored results, or "unknown" once they were removed after 30 days |
| F15 Filters vs spec | Partly missing | 60/90/180/365-day presets, country, view and length ranges absent | Added on the pages and the MCP tools. Limits written on the page: the API has no Shorts flag (filter is "3 minutes or less", not proof of a Short); search results are kept 30 days, so long ranges only show older videos a recent search found; country is self-declared and often blank |

E2E: new step "niche consistency" (ideas and refresh agree on searches and runs, no HTML entity in the DOM
text of the niche pages, new ranges and notes, bad country explained). The demo data now records its
discovery run like a live run (job with queries_run, job id on every result, one escaped title).
Chromium isn't available in this cloud session, so the new e2e step was checked over HTTP here and must
run in his browser. Milestone I stays open until his PC run and his look at the 8 pages.
