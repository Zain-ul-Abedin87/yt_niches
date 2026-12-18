# Bugs found and fixed during the Windows acceptance run (18 Dec 2026)

Base commit: `cb22e18` on `claude/magical-ritchie-t8iy3l`. All found on the owner's Windows 11 PC, in a visible
browser, against isolated copies of his real database (`data/audit_copy.db`, `data/audit_final.db`). The owner's
`data/yti.db` was never written by any test.

## Found and fixed in this run

| ID | Sev | Where | What a creator saw | Fix | Proof |
|---|---|---|---|---|---|
| W-01 | P1 | Keyword Research, Research from one input | The remembered research input crossed groups: after researching "Henry lever action rifle review" under Firearms, the Technology keyword page was pre-filled with it (real-data audit GI-tech FAIL) | The remembered input is stored with its group (`group|text`) and only read back in the same group | Browser: Technology empty, Firearms keeps it; test_remembered_input_stays_in_its_group |
| W-02 | P1 | Video Ideas (/opportunities) | Typing two evidence references on one line (`video:ID keyword_evidence:1`), as the box's placeholder suggests, failed with "source_url must be an http(s) link" and wiped the whole form | References may be separated by new lines, spaces, commas or semicolons; a failed save keeps everything typed and says "Not saved: …" | Browser: idea #1 saved "partly supported"; test_evidence_refs_on_one_line_are_all_read, test_failed_opportunity_save_keeps_what_was_typed |
| W-03 | P2 | Keyword evidence | A missing link gave "a source_url is required…" and cleared all 8 fields; the group was a free-text "group slug" box | Plain message, typed values kept, labelled fields, group chosen from a list (defaults to the current group), link field typed as URL | Browser: retyped nothing, evidence #1 saved; test_evidence_without_link_keeps_typed_values_in_plain_words |
| W-04 | P2 | Keyword Research | "Did you mean" only appeared when an input matched nothing at all; "smartwach" or "crosbow" matched a channel, so the page said "too little evidence" with no spelling help | Close spellings are offered whenever no suggestion came out | Real data: smartwach → smartwatch, crosbow → crossbow, correct words get none; test_did_you_mean_also_when_a_typo_matched_a_channel |
| W-11 | P3 | Topic Research, empty list | Under Technology the empty-state example said "best PCP air rifle" (final audit GI-tech FAIL: a firearms word on a Technology page) | The example follows the selected group (smartwatch for Technology, air rifle for Firearms, neutral otherwise) | Final audit GI-tech PASS; test_topics_empty_example_matches_the_group |
| W-12 | P3 | Every page | No favicon, so each first visit logged a 404 in the browser console (e2e /research FAIL) | Inline SVG icon in the page head | e2e 250/250; test_pages_declare_an_icon… |
| OPEN-02 | P2 | Video Lab (niche and one-input) | No channel-country filter on the most-used page | "Channel country" filter (2-letter codes or `unknown` for channels that declare none), invalid codes explained | Browser on real data: Technology 66 → 30 videos for US, all 25 channels US; `unknown` 8 channels all blank; US,GB 18 channels; test_niche_video_lab_country_filter_* |
| OPEN-04 | P2 | Keyword suggestions, sub-niches, one-input phrases | Fragments like "gadgets can actually", "can actually buy", "im vergleich", "worth buying", lone "actually", "under" | Helper words cannot start or end a phrase, lone short words and bare numbers are dropped, phrases never cross a title's colon, hashtag or dash; "did you mean" never corrects to a helper word ("lever" → "ever" before) | Real-data phrase list before/after in the acceptance report; 18 tests |
| OPEN-05 | P3 | Key input panels | Panels collapsed on first use | Video Ideas form opens when there are no ideas; New topic already opened when empty; Add a search stays folded only when searches exist | Browser + test_opportunity_form_is_plain_and_open_when_empty |
| OPEN-06 | P3 | My Channels | Two toggle forms per channel; "cli groups repair" text | One form per channel, the table button points at it; links to Research groups instead of a command | test_my_channels_has_one_toggle_form_per_channel |
| OPEN-08 | P3 | Video Ideas | A command-line hint and 15 equal fields | Five visible fields (title, group, evidence, angle, next action), the rest under "More details (optional)", no CLI text; Compare only with 2+ ideas | Browser + test |
| NAV | P3 | Sidebar | 27 links in one list | Same 15 main creator pages in 5 groups; "More tools" (8) and "Owner admin" (3) fold, and open when they hold the current page | test_sidebar_keeps_creator_pages_and_folds_only_extras |

## Checker fixes (the app was right; the audit script assumed synthetic data)

| Check | Why it failed on real data | Fix |
|---|---|---|
| 34 network FAILs | Thumbnail loads (i.ytimg.com, yt3.ggpht.com) cancelled by the next navigation (`ERR_ABORTED`) | Counted and reported separately, not as failures |
| F12 sub-niche status | Expected a "future technology" search that the real data doesn't have | Compares every sub-niche status with the group's real saved searches, read-only |
| TR-1 | Counted the word "viral" inside real video titles in tables | Tables excluded from the wording check |
| e2e tester mode | Headed Chromium aborts a rejected Basic login (ERR_INVALID_AUTH_CREDENTIALS) instead of showing the 401 | No-password and wrong-password checks read the status through Playwright's request API |
| OI-AIG | Counted the literal text "AI gadgets 2026"; real titles rarely contain it | Counts how many of the stored search's real video titles are listed |

## Still open

| ID | Sev | What | Why not fixed now |
|---|---|---|---|
| OPEN-03 | P2 | Tester mode is read-only; testers can't save their own research | Product decision; smallest safe option in TESTER_MODE_ASSESSMENT.md (about half a day) |
| W-05 | P3 | Niche Ideas says "No shared wording stored yet for 'pcp air rifle'" while the same page lists "pcp air rifle" (from the seed "rifle review") | Wording only: a seed's own phrase is never counted as a suggestion for itself. Rephrase to "no other shared wording" |
| W-06 | P3 | Remaining weak phrases on real data: "smart idea", "pcp air", "crossbow hunt", "72 caliber" | Real two-channel wording; a stricter rule would also drop good phrases. Mark-not-relevant already hides them |
| W-07 | P3 | Opportunity history shows raw ISO timestamps with microseconds | Cosmetic |
| W-08 | P3 | "Firearms / Survival from shared wording (gadget)" niche hint on a Technology input | One shared word; cosmetic |
| W-09 | P3 | The Channel country label's accessible name is its long tooltip | Accessibility polish |
| W-10 | P3 | Report export exists only as the `export-user-data` command (JSON of the owner's own records); no export button in the dashboard | Works (tested on the audit copy: 13 KB JSON, no YouTube API data); a button is new work |
