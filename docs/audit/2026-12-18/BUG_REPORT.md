# Bug report: private-beta audit, 18 Dec 2026

Tested commit: a2faf1e (branch claude/phase-a, merged into claude/magical-ritchie-t8iy3l).
Where: cloud Linux container, headless Chromium 158, on a live-shaped synthetic database
(`backend/tests/live_shaped_data.py`: the real `run_discovery` code fed by a fake YouTube API that returns
mixed countries, languages, ages and sizes). Not the owner's Windows PC, not his real data.

Severity scale:
- **P0**: data loss, quota or money spent without consent, credentials exposed, app unusable.
- **P1**: a core research flow gives a wrong or empty answer with no hint why.
- **P2**: wrong or misleading in a secondary place, a group leak, a JS error, missing hardening.
- **P3**: wording, polish, extra clicks.

No P0 was found.

## Fixed in this audit (13, plus OPEN-01 and UX1)

| ID | P | Area | What the user saw | Root cause | Reproduced before fix | Fix |
|---|---|---|---|---|---|---|
| BUG-01 | P1 | Research from one input | "ai gadgets 2026" had 25 stored results, but /research said "Nothing stored matches these words yet". "bug out bag" found 0 videos as well | `research_context` only looked at channels with `is_enabled=True` ("collect daily"). Every channel a search finds is stored with `is_enabled=False`, so all discovery results were invisible | Yes, browser OI-AIG and OI-AIG-V FAIL ([baseline screenshot](screenshots/baseline_026_OI_AIG_ai_gadgets_2026_finds_the_stored_search_s_videos.jpg)) | Scan every channel not marked "ignored" |
| BUG-02 | P1 | Group navigation | With Technology chosen, /niches/firearms-and-survival?group=firearms-survival said 49 channels, and its own Channels link showed 0 | `?group=` scoped one page only. The next click fell back to the cookie group | Yes, GN-technology?group FAIL ([baseline](screenshots/baseline_025_GN_technology_group_selector_technology_entry_group_fire.jpg)) | A valid `?group=` on a GET now updates the `yti_group` cookie; an invalid one changes nothing |
| BUG-03 | P2 | Niche page, wrong group | Firearms opened under Technology said "Not researched yet" with no hint that its research sits in the other group | No cross-group check | Yes, GN-technology FAIL | Notice "Nothing for this niche is stored in Technology, but it has research in Firearms / Survival" with a link, on the niche page and its Channels page |
| BUG-04 | P1 | Discover Channels country | Search region US gave 50 cards, 29 of them not US (CA, DE, IN, GB, AU, unknown). No way to filter by the channel's own country | "Search region" is YouTube's `regionCode`, which ranks results for a market and does not filter by channel country. The page offered nothing else | Yes, DC-COUNTRY FAIL ([baseline](screenshots/baseline_022_DC_COUNTRY_Discover_Channels_user_picks_US_Search_region.jpg)) | New "Channel country" filter (2 letters or "unknown"); the old field is relabelled "Search market (not channel country)" |
| BUG-05 | P2 | Group isolation, /videos | With Technology chosen, Video Research listed firearms searches under "Recent searches" and firearms videos in stored results | `recent_searches` and the stored-video search ignored the group | Yes, GI-tech and GI-gun FAIL | Both filtered by the chosen group |
| BUG-06 | P2 | Quota wording | /research said a search "would cost 100 units" | Old cost table. Google's [quota cost page](https://developers.google.com/youtube/v3/determine_quota_cost) (read 18 Dec 2026) says search.list has its own bucket of 100 calls a day, at a cost of 1 per call | Yes, read on the page | Wording: "would use 1 of your 100 daily searches … plus about 2 ordinary units" |
| BUG-07 | P3 | Phrase display | Phrases showed word stems ("accessori") | Stems from the matcher were shown as typed | Yes, on /research | Shown in the words used in the titles; generic phrases dropped |
| BUG-08 | P2 | Topic Research | Creating "Audit: AI wearables" twice made two identical topics | No duplicate check | Yes, TP-1 FAIL | Refuses an open topic with the same title (any case) in the same group |
| BUG-09 | P2 | JS error on /emerging | Submitting the Filters panel raised `f.method.toLowerCase is not a function` | The form has a field named `method`, which hides `form.method` | Yes, DC-COUNTRY2 page error | `getAttribute("method")` in app.js and base.html. The filter itself still applied, so it was a broken loading state plus a console error, not lost data |
| BUG-10 | P2 | Niche Ideas (F11 residue) | Banner "Too little stored evidence" sat above 16 to 27 observed keyword rows | One empty seed's note was shown for the whole page | Yes, F11 FAIL both niches ([baseline](screenshots/baseline_038_F11_technology_technology_ideas_page_shows_its_linked_se.jpg)) | Names the seeds with nothing stored and says the keywords come from the others |
| BUG-11 | P2 | Security headers | No X-Frame-Options, X-Content-Type-Options or Referrer-Policy. Matters once tester mode goes through ngrok | Never added | Yes, `curl -I` | Middleware sets DENY, nosniff, same-origin |
| BUG-12 | P2 | Research from one input | Typing "ai gadgets 2026" offered "A live YouTube search for \"2026 can buy\"": a scrap of other channels' titles. Pressing on would spend one of the 100 daily searches on junk | The live-search target was the first shared phrase, even for a typed keyword | Yes, seen on /research during the quality review; unit test fails on old code with `'smartwatch deals can'` | A typed keyword or title is offered as typed (spaces tidied) |
| BUG-13 | P2 | Tester password lockout | After 10 wrong passwords an address waits 10 minutes, but a caller who sent a new `X-Forwarded-For` with each guess was never locked out | The lockout counted against the **first** X-Forwarded-For entry, which the caller writes. A proxy adds its own entry at the end | Yes: 12 wrong tries with rotating first entries all got 401, never 429 (tester server on port 8001) | Count against the last entry, the one the proxy (ngrok) adds |

Regression tests: `backend/tests/test_beta_audit_2026_12_18.py` (18 tests). Each was run on the old code: 17 fail
there, as they should. The one that passes is the "invalid ?group= changes nothing" guard, which protects
behaviour that was already right. Browser re-check:
`scripts/audit_browser.py`, 90 of 90 PASS.

## Not reproduced at this commit (previous reports)

| Earlier report | What I did | Result |
|---|---|---|
| Video Lab crash | 27 window, group and bad-input combinations per niche (56 loads) | All HTTP 200, no error. Not reproduced |
| F12 sub-niche detection | Technology page, "Future tech" with its saved search run | Shows "Future tech (researched)". Not reproduced |
| F13 HTML entities (`&amp;`, `&#39;`) | Legacy escaped titles written straight into `discovery_hits`, then 23 pages scanned | No literal entities. Not reproduced: decoded on write and on read |
| F14 refresh counts identical | Per-niche refresh pages compared with the DB | Each niche shows its own run and its own counts. In this data both are 60 results and 49 channels, so the DB matches the page. Not reproduced |
| F15 filters | 10 channel-filter checks plus Video Lab window, length and views | Every row matches its filter. Not reproduced |

My first audit run also flagged F12, F13, F14 and (later) U3, U4 and U12-U13. Each turned out to be **my checker's
fault**, not the app's: wrong regex, upper-case CSS headers, a seed word ("survival gadgets") the search rightly
matched, German channels that really exist in both niches, and an early seed that put escaped text where YouTube
never sends it. Each was fixed in the checker and is noted here, not counted as an app bug.

## Open (not fixed)

| ID | P | Issue | Why it matters | Suggested fix |
|---|---|---|---|---|
| OPEN-01 | P2 | **Fixed in this audit.** A niche opened under the wrong group showed the new notice, then a full "Start research" block with Save buttons, inviting a duplicate search in the wrong group | The forms are now folded into "Start separate research in <group> anyway" | Browser check OPEN-01 PASS; test_bug03 extended |
| UX1 | P2 | **Fixed in this audit.** Every tester page opened with "No YouTube API key yet… See Start here for the 2-minute fix" | Testers read it as a broken app and can't act on it | Hidden in tester mode; the owner still sees it (test_ux1, test_ui) |
| OPEN-02 | P2 | Video Lab has no channel-country filter (Discover Channels and niche Channels do) | The country question comes back on the most-used page | Add the same 2-letter filter |
| OPEN-03 | P2 | Tester mode is one shared, read-only copy of one owner's database | Testers can look but can't research their own niche. Fine for a guided demo, not for "use it for your channel" testing | Product decision: isolated tester DBs or accounts (Stage 3) |
| OPEN-04 | P2 | Keyword and sub-niche "phrases" are raw n-grams ("2026 can buy", "pin phone worth", "10 future technology", "technology ideas part") | A creator reads them as junk and stops trusting the page | Keep only phrases that appear in at least 2 titles and start or end on a content word |
| OPEN-05 | P3 | Key inputs sit in collapsed panels (Add a search, New topic, Notes tab) | Extra clicks; first-time users miss them | Open the panel when the list is empty |
| OPEN-06 | P3 | /my-channels renders duplicate toggle forms | HTML noise, two focus stops per channel | Render one form |
| OPEN-07 | P1 (process) | Nothing in this report ran on the owner's Windows PC or his real database | Windows paths, his data shapes and his browser are untested at this commit | His run (FULL_REGRESSION_REPORT.md §8) |
| OPEN-08 | P3 | /opportunities tells a creator to "add one with `yti research opportunity-add`" (a command line) right under a 15-field form | Non-technical testers don't use a terminal | Drop the CLI hint from the page; keep it in the docs |
