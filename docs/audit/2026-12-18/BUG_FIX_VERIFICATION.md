# Bug fix verification, 18 Dec 2026

For each fix: the failing evidence before, the test that pins it, and the passing evidence after.
"Browser" here means headless Chromium in the cloud container on the live-shaped synthetic database. It is
**not** the owner's Windows browser and **not** his data. Those runs are still owed (see
FULL_REGRESSION_REPORT.md §8).

| Bug | Before (browser check, baseline run) | Unit/integration test (fails on old code?) | After (browser check, final run) | Windows / real data |
|---|---|---|---|---|
| BUG-01 one-input misses search-found channels | OI-AIG FAIL: "Nothing stored matches"; OI-AIG-V 0 rows | test_bug01_* ×3 (yes) | OI-AIG PASS: 17 matching titles; OI-AIG-V 14 rows; SC-A PASS | Not run |
| BUG-02 ?group= not kept | GN-technology?group FAIL: overview 49, Channels 0 | test_bug02_group_in_the_address_is_kept_for_the_next_page (yes); test_bug02_bad_group_in_the_address_changes_nothing (guard, passes both ways) | GN-technology?group PASS: 49 and 49; SC-C PASS | Not run |
| BUG-03 no "research elsewhere" hint | GN-technology FAIL: bare "Not researched yet" | test_bug03_* (yes) | GN-technology PASS: notice shown with link ([screenshot](screenshots/final_025_GN_technology_selector_technology_entry_plain_Firearms_o.jpg)) | Not run |
| BUG-04 no channel-country filter | DC-COUNTRY FAIL: 29 of 50 not US, no filter | test_bug04_* ×2 (yes) | DC-COUNTRY PASS (relabelled field, filter present); DC-COUNTRY2 PASS: 44 cards, 0 not US ([screenshot](screenshots/final_023_DC_COUNTRY2_Discover_Channels_Channel_country_US_through.jpg)) | Not run |
| BUG-05 /videos group leak | GI-tech, GI-gun FAIL | test_bug05_* (yes) | GI-tech, GI-gun PASS on 6 list pages each | Not run |
| BUG-06 search cost wording | "would cost 100 units" on /research | test_bug06_* (yes) | Page shows "1 of your 100 daily searches"; matches Google's quota page, read 18 Dec 2026 | Not run |
| BUG-07 stems shown | "accessori" on /research | test_bug07_* (yes) | Real words shown | Not run |
| BUG-08 duplicate topic | TP-1: 2 identical topics | test_bug08_* (yes) | TP-1 PASS: second create refused with a clear message, count unchanged after it | Not run |
| BUG-09 JS error on /emerging Filters | DC-COUNTRY2: `pageerror` | test_bug09_* (yes, checks both scripts) | DC-COUNTRY2 PASS, no page error; the audit fails any check that logs a page error | Not run |
| BUG-10 F11 banner contradiction | F11 FAIL both niches | test_bug10_* (yes) | F11 PASS both: "3 of 3 saved searches ran… 60 videos from 49 channels", no contradicting banner | Not run |
| BUG-11 security headers | `curl -I` showed none | test_bug11_security_headers (yes, run with the old main.py) | `curl -I`: X-Frame-Options DENY, nosniff, Referrer-Policy same-origin | Not run |
| BUG-12 live-search offer used a scrap phrase | Seen on /research: "A live YouTube search for \"2026 can buy\"" | test_bug12_live_search_offers_what_was_typed (yes: got 'smartwatch deals can') | BUG-12 PASS: offers "ai gadgets 2026" | Not run |
| BUG-13 tester lockout dodged by a rotating X-Forwarded-For | 12 wrong tries with rotating first entry: all 401 | test_bug13_lockout_ignores_a_caller_chosen_forwarded_address (yes) | Same probe: 401 ×10, then 429; the right password from that client also gets 429 until the wait ends | Not run (needs ngrok) |
| OPEN-01 seed forms invite duplicates in the wrong group | Visible Save buttons under the "research elsewhere" notice | test_bug03 extended (folded details present; normal niche unaffected) | OPEN-01 PASS: 0 Save buttons visible, 5 after opening the fold | Not run |
| UX1 API-key banner shown to testers | Banner on every page in tester mode | test_ux1_testers_never_see_the_missing_api_key_banner (yes) | Owner still sees it (test_ui); testers don't | Not run |

## Suite results after all fixes

| Suite | Before (a2faf1e) | After | Where |
|---|---|---|---|
| pytest (mocked, Python 3.13) | 1002 passed, 1 skipped | **1020 passed, 1 skipped** (18 new) | cloud |
| scripts/e2e_browser.py (demo DB, 250 steps) | 250 passed, 0 failed | **250 passed, 0 failed** | cloud, headless |
| scripts/audit_browser.py (live-shaped DB) | 47 checks: 35 PASS, 12 FAIL, of which 9 were real defects and 3 checker errors | **90 checks: 90 PASS** | cloud, headless |

Logs: `logs/pytest_final.txt`, `logs/e2e_baseline.md`, `logs/e2e_final.md`, `logs/audit_browser_baseline.md`,
`logs/audit_browser_final.md` (+ `.json`). The logs link to full-size screenshots that stayed in the container.
A compressed selection is in `screenshots/` (`baseline_*` before, `final_*` after).
