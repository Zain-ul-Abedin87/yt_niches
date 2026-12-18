# Final executive summary: private beta audit, 18 Dec 2026

**Read this first.** Every browser result in this report comes from headless Chromium in a cloud Linux container,
on a synthetic database built through the app's real discovery code. **No test ran on the owner's Windows PC, and
none ran on his real data.** I couldn't reach http://127.0.0.1:8000 on his machine from the cloud, and his folder is
listed as not usable from a cloud session. So nothing here is "browser-verified on Windows" or "real-data verified".

## A. Repository

| Item | Value |
|---|---|
| Branch | `claude/magical-ritchie-t8iy3l` (fast-forwarded to `claude/phase-a`) |
| Tested commit | `a2faf1e`, then this audit's fixes as one commit on top (hash in the commit log and the hand-over message) |
| App version | No version string in the code; identified by commit |
| Python / browser | 3.13.18 / Chromium 158, Playwright 1.63, headless |

## B. Feature completeness

| Group | Total | Implemented | Partial | Missing | Policy restricted | Deferred |
|---|---|---|---|---|---|---|
| Custom (owner's own) | 13 | 11 | 2 | 0 | 0 | 0 |
| UTubeRadar (original 23) | 23 | 15 | 6 | 0 | 1 | 1 |
| NexLev (original 9) | 9 | 6 | 0 | 0 | 3 | 0 |
| vidIQ (catalogue, not in scope) | 24 | 6 | 5 | 3 | 4 | 6 |
| Other app pages | 24 | 24 built (22 checked, 2 not tested) | 0 | 0 | 0 | 0 |
| AI | 4 | 3 | 1 | 0 | 0 | 0 |
| Local ML | 3 | 1 | 0 | 0 | 1 | 1 |
| Admin and operations | 4 | 3 | 1 | 0 | 0 | 0 |
| Future SaaS | 6 | 1 | 0 | 0 | 0 | 5 |
| **All** | **110** | **70** | **15** | **3** | **9** | **13** |

## C. Testing results

| Measure | Count |
|---|---|
| Total test cases | 90 browser-audit checks + 250 e2e browser steps + 18 security probes + 1,021 pytest tests |
| Passed | 90 + 250 + 18 + 1,020 (1 pytest skipped: Windows-only DPAPI test) |
| Failed | 0 (after fixes). Before fixes: 9 real audit failures; e2e and pytest were green on the broken code |
| Partial | 0 at check level; 5 of the 24 regression sections are PARTIAL as areas (FULL_REGRESSION_REPORT.md §3) |
| Blocked | Windows browser and real-data runs: blocked by environment (cloud cannot reach the owner's PC) |
| Untested | Keyword side-by-side, keyword evidence page, AI provider and network failure paths, report export, Audience Research with real comments |
| Automated verification | pytest 1,020 passed, 1 skipped (mocked YouTube API) |
| Actual browser verification | 340 browser checks, cloud, headless |
| Real-data verification | **0** |

## D. Competitor comparison

Formula: Implementation % = (Implemented + 0.5 × Partial) ÷ (in-scope − Restricted). In-scope excludes deferred
items. Live % = live-verified ÷ in-scope.

| Platform | Total in-scope | Implemented | Partial | Missing | Restricted | Live verified | Implementation % | Live verification % |
|---|---|---|---|---|---|---|---|---|
| UTubeRadar | 22 | 15 | 6 | 0 | 1 | 0 | 18 ÷ 21 = 86% | 0% |
| NexLev | 9 | 6 | 0 | 0 | 3 | 0 | 6 ÷ 6 = 100% | 0% |
| vidIQ (not original scope) | 18 | 6 | 5 | 3 | 4 | 0 | 8.5 ÷ 14 = 61% | 0% |
| Custom | 13 | 11 | 2 | 0 | 0 | 0 | 12 ÷ 13 = 92% | 0% |
| AI | 4 | 3 | 1 | 0 | 0 | 0 | 3.5 ÷ 4 = 88% | 0% |
| Local ML | 2 | 1 | 0 | 0 | 1 | 0 | 1 ÷ 1 = 100% | 0% |
| Admin | 4 | 3 | 1 | 0 | 0 | 0 | 3.5 ÷ 4 = 88% | 0% |
| Future SaaS | 1 | 1 | 0 | 0 | 0 | 0 | 1 ÷ 1 (5 deferred) | 0% |

Competitor websites were blocked from this container. UTubeRadar rests on the repo's earlier page reads, NexLev and
vidIQ on their own published tool catalogues. Their paywalled features and figures are externally unverified.

## E. Quality ratings (out of 10)

| Area | Score | Evidence |
|---|---|---|
| Feature completeness | 7 | 86% UTubeRadar and 100% NexLev in scope; the gaps creators notice most (volume, revenue, outlier scores) are policy, not missing work |
| Functional reliability | 7 | 0 failures after fixes across 358 browser and probe checks. But 9 real defects sat under a green e2e suite, and nothing ran on Windows |
| Research accuracy | 7 | Every filter result checked row by row against the DB (NC-*, VL-*); dates and labels honest. Phrase and sub-niche suggestions are junk n-grams (OPEN-04) |
| YouTube creator usefulness | 5 | Tables, Video Lab and the competition note are useful. Ideas wording is mechanical, and the numbers creators expect are absent by design |
| User experience | 6 | Clear empty states, honest labels, no JS errors. 28 sidebar links, main inputs folded away, 15-field opportunity form |
| Performance | 6 | Not measured in this audit beyond pages loading inside Playwright's limits across 340 checks; test_performance passes (mocked). Unknown on his laptop with his DB |
| Security | 8 | For a read-only, owner-hosted beta: 18 probes pass after two fixes (headers, lockout bypass). No accounts, no CSP |
| Policy compliance | 9 | No invented volume, revenue, forecasts or derived metrics; correct quota wording; no unauthorized AI path (Opus premium-only, off) |
| Private beta readiness | 6 | Ready in the cloud; unproven on his PC and data |

## F. Remaining work

Private beta blockers:

| Priority | Work | Depends on | Effort | Blocks beta? |
|---|---|---|---|---|
| P1 | Run pytest, e2e (headed) and audit_browser on a copy of real data on his Windows PC (FULL_REGRESSION_REPORT.md §8) | Owner, about 30 min | S | Yes |
| P2 | Edit and send TESTER_BRIEF_DRAFT.md | Owner | S | Yes |
| P2 | Separate tester database; backup of `data\yti.db` on tunnel day | Owner | S | Yes |
| P2 | Junk phrases (OPEN-04), or route testers around them | none | M | No, if routed around |

Later, during the beta: Video Lab country filter, AI failure-path tests, folded inputs, opportunity form, sidebar,
/my-channels duplicate forms, Task Scheduler for U21 (PRIVATE_BETA_PRIORITY_GAPS.md).

Public or multi-user SaaS (not beta blockers): isolated accounts, owner login and logout, hosted deployment, billing,
CSP, Google derived-metrics approval, Keyword Planner access, Stage 3 production.

## G. Final release decision

# CONDITIONAL GO

**For:** a read-only private beta that the owner hosts on his own PC, on a separate tester database, through a tunnel
he opens per session, for a handful of testers who share one look-only copy.

**Why GO:** after the fixes, the browser evidence is clean. 90 of 90 audit checks pass, including row-level filter
checks, group isolation, one-input research and creator scenarios A to C. 250 of 250 e2e steps pass, including
tester lock-down. Security probes pass, including the two fixed issues. No P0 was found, and the three P1s found
(one-input research blind to discovered channels, group links losing the group, no channel-country filter) are fixed
with tests that fail on the old code.

**Why only CONDITIONAL:** all of that evidence is from a cloud container on synthetic data. The condition is the
owner's own run on his Windows PC (§8 of FULL_REGRESSION_REPORT.md) on a **copy** of his database, with every FAIL
explained, plus the tester brief and a separate tester file. If his run shows a P0 or P1, this becomes NO-GO until
it's fixed.

**NO-GO for anything wider:** testers researching their own channels, accounts, or public exposure. The app has no
isolation between users, and testers today share one owner workspace.
