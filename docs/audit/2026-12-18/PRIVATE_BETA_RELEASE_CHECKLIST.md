# Private beta release checklist, 18 Dec 2026

"Private beta" here means exactly this: the owner runs a **separate** tester dashboard on his PC, on a database
that holds only research he's happy to show, opens an ngrok tunnel for a test session, and gives a few people a
password. Testers can **look**. They can't save, run searches or spend quota. They all share one read-only copy.
There are no tester accounts. Anything beyond that is a different release (see PRIVATE_BETA_PRIORITY_GAPS.md).

Legend: [x] done and checked here (cloud), [ ] owner's step or not done.

## A. Code and tests
- [x] All P0 and P1 bugs found in this audit fixed (BUG-01, 02, 04 P1; no P0)
- [x] Regression tests for every fix (18 tests; 17 fail on the old code, 1 is a guard)
- [x] pytest green in the cloud: 1020 passed, 1 skipped
- [x] Browser suites green in the cloud: e2e 250/250, audit 90/90
- [ ] **pytest green on the owner's Windows PC** (FULL_REGRESSION_REPORT.md §8 step 1)
- [ ] **e2e green on his PC, headed** (§8 step 2)
- [ ] **audit_browser.py on a copy of his real DB**, every FAIL read and explained (§8 step 3)

## B. Data and safety
- [ ] Tester dashboard runs on its own file (`data\tester.db` or `data\uat_demo.db`), **never** `data\yti.db` or a copy of it
- [x] Tester mode refuses to start on `data\yti.db` (pytest)
- [ ] Backup of `data\yti.db` taken the day the tunnel opens (`cli backup`)
- [x] No real database was written by this audit

## C. Security
- [x] Testers: password, 10-try lockout (now proxy-safe, BUG-13), closed admin pages, no writes, no DB path, no API, no docs
- [x] Security headers (BUG-11)
- [x] No API key in any page or log (fake-key probe)
- [ ] Tester password: 12+ characters, sent separately from the link, changed after each round
- [ ] Tunnel open only during a session; `YTI_TESTER_PASSWORD` and `YTI_TESTER_HOSTS` removed from `.env` afterwards

## D. Cost and quota
- [x] Testers can't run searches or AI briefs (pytest + e2e)
- [x] Search cost wording matches Google's quota page (BUG-06)
- [x] Opus reachable only with the premium switch and budget (pytest); no automatic escalation
- [ ] Owner decides whether the tester dashboard has a YouTube key at all. Recommended: **no key**

## E. What testers see (do before the first session)
- [x] "No YouTube API key yet" banner hidden for testers (UX1, fixed in this audit)
- [ ] Either fix junk phrases (OPEN-04) or tell testers to skip "Research from one input" phrases and sub-niche suggestions
- [ ] Brief for testers, with the 5-page route: **drafted** in TESTER_BRIEF_DRAFT.md; owner to edit and send
- [ ] Feedback channel (form or chat) agreed

## F. Policy
- [x] No fabricated volume, competition, RPM, revenue, forecasts (KW-4, U14-U15, TR-1)
- [x] No stored embeddings, no derived metrics, no scraping, no downloading
- [x] Privacy policy page and per-tester consent (e2e)

## Sign-off
- [ ] Owner's Windows run attached (A, last three items)
- [ ] Owner's go for opening the tunnel (his decision; not given in this audit)
