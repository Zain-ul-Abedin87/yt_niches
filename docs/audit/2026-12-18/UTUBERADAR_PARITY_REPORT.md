# UTubeRadar parity re-validation (23 items), 18 Dec 2026

## What I could and couldn't read

utuberadar.com was **not reachable** from this container (the network allowlist blocks it, DNS ENOTFOUND). So I
did not re-read UTubeRadar this time. Its side of the comparison rests on the reads already in the repo:
docs/UTUBE_RADAR_GAP_ANALYSIS.md (home, /niches/, one niche record, /templates/, /about/, read 17 Dec 2026) and the
tracker's notes on /faq and /access (read 18 Dec 2026). If UTubeRadar changed after those dates, this report won't
show it.

Our side was re-checked in a browser this time: headless Chromium in the cloud on the live-shaped synthetic
database. That's real clicks on real pages, but **not** the owner's Windows PC and **not** his data.

## Status

| # | UTubeRadar item | Our page | Previous status (tracker) | This audit | Evidence | What's still missing |
|---|---|---|---|---|---|---|
| U1 | Niche library | /niches | Implemented, not live | PASS (cloud browser) | e2e "Explore Niches", U3, U4 | Owner's look on his data |
| U2 | Category navigation | /niches/{slug} + 4 sub-pages | Live verified (older code) | PASS (cloud browser) after BUG-02, BUG-03 | GN-all, GN-technology, GN-technology?group, SC-C | His earlier live check is stale: navigation code changed |
| U3 | Search | /niches?q= | Implemented, not live | PASS (cloud browser) | U3: "crossbow" shows Firearms only | none |
| U4 | Category filters | /niches family, language, freshness | Implemented (4602dec), not live | PASS (cloud browser) for family and language | U4 | Freshness filter checked by pytest only |
| U5 | Sorting | cards, channels (7), videos (4) | Implemented, not live | PASS (cloud browser) | VL-VIEWS sorted by views; e2e sort steps | No sort by view growth (policy) |
| U6 | Niche cards | /niches | Partial | PARTIAL | e2e | No monthly views (derived metric, policy). No automatic weekly update until Task Scheduler is approved |
| U7 | Channel discovery tables | /niches/{slug}/channels | Implemented, not live | PASS (cloud browser) | NC-10 to NC-18, NC-FORM-US, F13 (no `&amp;`) | Avatar not shown (low) |
| U8 | Recently launched channels | channels table, /emerging | Implemented, not live | PASS (cloud browser) | NC-16 created within a year; e2e date presets | Creation date only for channels whose details were collected |
| U9 | Breakout selection | none | Policy | POLICY RESTRICTED | n/a | Google derived-metrics approval |
| U10 | Subscriber and view filters | channels, /emerging | Implemented, not live | PASS (cloud browser) | NC-12, NC-13, NC-14 | none |
| U11 | Video count filters | same | Implemented, not live | PASS (cloud browser) | NC-15 | none |
| U12 | First upload date | channels table | Implemented (labelled), not live | PARTIAL | U12-U13: labelled "first upload / stored uploads" | The channel's true first video needs a full uploads read (quota) |
| U13 | Top video | channels table | Implemented, not live | PARTIAL | U12-U13: "Top stored video" column with watch links | It's the best **stored** video, not the channel's top video on YouTube |
| U14 | Market overview | /niches/{slug} | Implemented, not live | PARTIAL | U14-U15: overview with labelled counts, no money or volume figures | Monthly and median views are derived metrics (policy) |
| U15 | Competition assessment | /niches/{slug} | Implemented, not live | PASS (cloud browser) | U14-U15: exactly one written level ("Smaller channels take most…") | none. It's deliberately not a score |
| U16 | Evidence labels | overview, ideas, methodology | Implemented, not live | PARTIAL | U20 (all 8 labels), KW-4 (observed vs generated) | Video Lab rows don't carry the shared label set yet |
| U17 | Research dates and freshness | niche pages, Video Lab | Implemented, not live | PASS (cloud browser) | VL-W7…VL-W365 (publish dates inside window), F14 run history with UTC times | none |
| U18 | International channels | /keywords/markets, country filters | Implemented, not live | PASS (cloud browser) after BUG-04 | U18 (DE market), DC-COUNTRY2, NC-10, NC-11 | Video Lab has no country filter (OPEN-02) |
| U19 | Multilingual | language filters | Implemented, not live | PASS (cloud browser) | NC-17 (de), U4 language, e2e language filter | Language is the channel's own setting; often empty |
| U20 | Methodology | /niches/methodology | Implemented, not live | PASS (cloud browser) | U20 | none |
| U21 | Update frequency | /niches/{slug}/refresh | Partial | PARTIAL | F14-* | Nothing runs by itself until Task Scheduler is approved |
| U22 | Channel and video links | all tables | Implemented, not live | PASS (cloud browser) | U12-U13 watch links, KW-3 (25 links), TP-2 | none |
| U23 | Editing templates | none | Deferred | DEFERRED | n/a | Stage 3 |

## Scores

Weighting: PASS = 1, PARTIAL = 0.5, everything else 0.

| Measure | Numerator | Denominator | Result |
|---|---|---|---|
| Cloud-browser PASS, all items | 15 | 23 | 65% |
| Weighted (PARTIAL at half), all items | 15 + 6×0.5 = 18 | 23 | 78% |
| Weighted, in-scope items (without U9 policy and U23 deferred) | 18 | 21 | 86% |
| Live verified on the owner's PC with his data, at this commit | 0 | 23 | 0% |

Compared with the tracker's baseline (1 live, 11 implemented-unverified, 8 partial, 1 missing, 1 policy, 1 deferred):
the 4602dec build moved U4, U6, U12-U16, U20 and U21 forward, and this audit checked them in a browser for the first
time. U15 (competition) went from "not implemented" to PASS. The one live-verified item (U2) is no longer live
verified, because this audit changed its code (BUG-02, BUG-03).

## Plain verdict

On browser evidence, the UTubeRadar-style research is mostly there. What's missing is what UTubeRadar shows as
numbers (monthly views, median views, "breakout"), and YouTube's policy keeps those off without Google's
approval. Ours has more filters than theirs (language, country, creation date, video count, subscriber and view
ranges). Theirs has an editor's written write-up per niche, which we replace with rules-based counts. A creator
will find ours drier. That's a product gap, not a bug.
