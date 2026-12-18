# Private beta priority gaps, 18 Dec 2026

Effort: S = under half a day, M = 1-3 days, L = a week or more.

## Blockers for the read-only private beta

| Priority | Gap | Work | Depends on | Effort | Blocks beta? |
|---|---|---|---|---|---|
| P1 | No Windows or real-data run at this commit | Owner runs FULL_REGRESSION_REPORT.md §8 and sends the reports | His time (about 30 min) | S | **Yes** |
| P2 | Junk n-gram phrases and sub-niche suggestions (OPEN-04) | Keep phrases seen in 2+ titles that start and end on content words; drop numbers and filler | none | M | Not strictly. Workaround: route testers around those pages |
| P2 | Tester brief explaining the missing numbers | Drafted in TESTER_BRIEF_DRAFT.md; owner edits and sends | Owner | S | **Yes**: without it, first feedback is "where's the search volume" |

## Fix during the beta

| Priority | Gap | Work | Effort |
|---|---|---|---|
| P2 | Video Lab country filter (OPEN-02) | Same 2-letter filter as Channels | S |
| P2 | AI provider and network failures untested (9.16) | Tests that raise from the mocked client and assert the rules fallback | S |
| P3 | Collapsed main inputs (OPEN-05) | Open when the list is empty | S |
| P3 | Opportunity form and CLI hint (OPEN-08, UX4) | Short form; drop CLI text | S |
| P3 | Sidebar of 28 links (UX6) | Regroup | S |
| P3 | Duplicate toggle forms on /my-channels (OPEN-06) | One form | S |
| P3 | Owner's U21 automatic refresh | Task Scheduler registration (his separate approval) | S |

## Later, for a public or multi-user product (not beta blockers)

| Gap | Why it matters | Effort |
|---|---|---|
| Isolated tester accounts or workspaces (OPEN-03) | Today testers share one read-only copy and can't research their own niche | L |
| Real login for the owner, sessions, logout | Today localhost = owner | M |
| Hosted deployment, TLS, backups off the PC | Tunnel on a laptop isn't a service | L |
| Billing | SaaS | L |
| Google derived-metrics approval | Unlocks breakout, outlier, growth, views per day | Owner's application; unknown |
| Keyword Planner Basic access | Unlocks real search volume | Owner's application; unknown |
| Content Security Policy with nonces | Defence in depth once multi-user | M |
| Stage 3 production (templates, thumbnails, video) | UTubeRadar U23, vidIQ production tools | L |
