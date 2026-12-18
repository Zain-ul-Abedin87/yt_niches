# Competitor parity after the Windows acceptance run (18 Dec 2026)

Baselines kept: UTubeRadar 23 features, NexLev 9 capabilities, vidIQ 24 capabilities (from
docs/audit/2026-12-18/*_PARITY_REPORT.md). Competitor sites were not re-read (no paid accounts, no credits spent);
their side still rests on the earlier repo reads and the vendors' MCP tool catalogues, and is "externally unverified".

Three separate measures, because a page that loads is not proof a feature works:

- **Implemented**: built and covered by pytest (PASS = 1, PARTIAL = 0.5).
- **Browser-verified**: clicked and checked in a visible browser on this Windows PC at the final code
  (scripts/e2e_browser.py --headed on the demo database, 250/250, or my own pane checks).
- **Real-data-verified**: checked in a visible browser against an isolated copy of the owner's real database
  (scripts/audit_browser.py --headed, 89 PASS / 1 PARTIAL / 0 FAIL, plus my pane checks).

## UTubeRadar (23)

| # | Item | Implemented | Browser | Real data | Change in this run |
|---|---|---|---|---|---|
| U1 | Niche library | PASS | PASS | PASS (23 cards, 1 researched in Technology) | |
| U2 | Category navigation | PASS | PASS | PASS (GN-*, group kept across pages) | |
| U3 | Search | PASS | PASS | PASS | |
| U4 | Category filters | PASS | PASS | PASS (family, language, freshness) | |
| U5 | Sorting | PASS | PASS | PASS (VL views sort checked descending) | |
| U6 | Niche cards | PARTIAL | PARTIAL | PARTIAL | no monthly views (policy) |
| U7 | Channel discovery tables | PASS | PASS | PASS | |
| U8 | Recently launched channels | PASS | PASS | PASS | |
| U9 | Breakout selection | POLICY | | | |
| U10 | Subscriber and view filters | PASS | PASS | PASS | |
| U11 | Video count filters | PASS | PASS | PASS | |
| U12 | First upload date | PARTIAL | PARTIAL | PARTIAL | labelled "first stored upload" |
| U13 | Top video | PARTIAL | PARTIAL | PARTIAL | best stored video |
| U14 | Market overview | PARTIAL | PARTIAL | PARTIAL | counts only (policy) |
| U15 | Competition assessment | PASS | PASS | PASS ("Smaller channels take most") | |
| U16 | Evidence labels | PARTIAL | PARTIAL | PARTIAL | Video Lab rows lack the shared label set |
| U17 | Research dates and freshness | PASS | PASS | PASS | |
| U18 | International channels | PASS | PASS | PASS | **Video Lab country filter added (OPEN-02)**; US 66 → 30 videos, all US |
| U19 | Multilingual | PASS | PASS | PARTIAL | real data: 175 of 183 channels declare no language, so the filter has little to work on |
| U20 | Methodology | PASS | PASS | PASS (all 8 labels) | |
| U21 | Update frequency | PARTIAL | PARTIAL | PARTIAL (per-niche run counts match the DB) | nothing runs by itself until Task Scheduler is set up |
| U22 | Channel and video links | PASS | PASS | PASS | |
| U23 | Editing templates | DEFERRED | | | |

| Measure | Numerator | Denominator | Result |
|---|---|---|---|
| Implemented, weighted, all 23 | 15 + 6×0.5 = 18 | 23 | **78%** |
| Implemented, weighted, in scope (without U9, U23) | 18 | 21 | **86%** |
| Browser-verified, weighted, all 23 | 18 | 23 | **78%** |
| Real-data-verified, weighted, all 23 | 14 + 7×0.5 = 17.5 | 23 | **76%** |
| Real-data-verified, in scope | 17.5 | 21 | **83%** |

## NexLev (9)

| # | Capability | Implemented | Browser | Real data |
|---|---|---|---|---|
| N1 | Niche finder by topic | PASS (wording match over stored searches, not semantic) | PASS | PASS (OI-AIG: stored titles listed) |
| N2 | New and emerging channels | PASS | PASS | PASS (country, size, date filters) |
| N3 | Similar channels / competitors | PASS | PASS | PASS (CM-*) |
| N4 | Video idea engine | PASS (rules) | PASS | PASS (both niches' Ideas; idea #1 saved with evidence) |
| N5 | Swipe file / creative references | PASS | PASS | PARTIAL (pages load; real data has none saved) |
| N6 | Own-channel analytics | PASS (mocked) | not checked (needs the owner's Google OAuth) | not checked |
| N7 | Faceless detection | POLICY | | |
| N8 | Outlier / viral videos | POLICY | | |
| N9 | RPM and revenue | POLICY | | |

| Measure | Numerator | Denominator | Result |
|---|---|---|---|
| Implemented, all 9 | 6 | 9 | **67%** (100% of the 6 in scope) |
| Browser-verified | 5 | 9 | **56%** |
| Real-data-verified, weighted | 4 + 0.5 = 4.5 | 9 | **50%** (75% of in scope) |

## vidIQ (24)

| # | Capability | Implemented | Browser | Real data |
|---|---|---|---|---|
| V1 | YouTube search | PASS | PASS (run mocked) | PASS for stored runs; no new search run (no quota spent) |
| V2 | Keyword research | PARTIAL (no volume, policy) | PARTIAL | PARTIAL; **phrases cleaned (OPEN-04), side-by-side and evidence checked on real data** |
| V3 | Outliers | POLICY | | |
| V4 | Trending | PARTIAL | PARTIAL | PARTIAL |
| V5 | Similar channels | PASS | PASS | PASS |
| V6 | Competitor watchlist | PASS | PASS | PASS |
| V7 | Channel and video stats | PASS | PASS | PASS |
| V8 | Own-channel analytics | PASS (mocked) | not checked | not checked |
| V9 | Channel audit | PARTIAL | PARTIAL | PARTIAL |
| V10 | Video ideas | PASS | PASS | PASS |
| V11 | Title generation | PARTIAL | PARTIAL (rules path) | PARTIAL (AI path not called: no paid credits used) |
| V12 | Title/thumbnail score | NOT IMPLEMENTED | | |
| V13 | View forecast | POLICY | | |
| V14 | Earnings estimate | POLICY | | |
| V15 | Comment insights | NOT IMPLEMENTED | | |
| V16 | Transcripts | POLICY | | |
| V17 | Sponsorship search | NOT IMPLEMENTED | | |
| V18-V23 | Chapters, metadata/thumbnail write, A/B, thumbnails, voice/video, publishing | DEFERRED | | |
| V24 | AI coach | PARTIAL (rules; Claude API failures now tested: 9 tests) | PARTIAL (rules brief) | PARTIAL |

| Measure | Numerator | Denominator | Result |
|---|---|---|---|
| Implemented, weighted, all 24 | 6 + 5×0.5 = 8.5 | 24 | **35%** |
| Implemented, weighted, research only (V1-V17 without 4 policy) | 8 | 13 | **62%** |
| Browser-verified, weighted, all 24 | 5 + 5×0.5 = 7.5 | 24 | **31%** |
| Real-data-verified, weighted, all 24 | 5 + 5×0.5 = 7.5 | 24 | **31%** (research scope: 5 + 4×0.5 = 7 of 13, **54%**) |

## Summary

| Competitor | Implemented | Browser-verified | Real-data-verified | Before this run, real-data-verified |
|---|---|---|---|---|
| UTubeRadar (23) | 78% (86% in scope) | 78% | 76% (83% in scope) | 0% |
| NexLev (9) | 67% (100% in scope) | 56% | 50% (75% in scope) | 0% |
| vidIQ (24) | 35% (62% research) | 31% | 31% (54% research) | 0% |

Implementation percentages did not move much: the fixes in this run make existing features usable (country filter,
clean phrases, forms that keep input, group isolation) rather than add competitor features. The big change is
verification: before this run nothing had been checked on the owner's real data at this commit; now most of the
in-scope research features have been.

## Update after the quality pass (18 Dec 2026, evening)

The percentages above stay as they are: this pass improves rows that already counted rather than adding new
competitor rows. Evidence: `docs/audit/2026-12-19-quality/QUALITY_REPORT.md`.

| Row | Before | After | Evidence |
|---|---|---|---|
| N4 Video idea engine | PASS (rules) | PASS, with weak packs left out and their reasons shown; a complete Claude idea can be saved and reopened at no cost | browser Q-left-out, Q-save-ai, Q-reopen-free |
| N1 Niche finder by topic | PASS | PASS; observed sub-niches are confirmed by tick, kept apart from your own and from AI text | browser Q-subniche-* |
| V10 Video ideas | PASS | PASS; tested on 2 unrelated niches (home workout, vegetable gardening) besides your own | 9 live scenarios, $0.1836 |
| V2 Keyword research | PARTIAL (no volume, policy) | PARTIAL (no volume, policy); fewer fragments in 5 more languages | tests |

TubeBuddy and Viewstats stay outside these counts, as before.
