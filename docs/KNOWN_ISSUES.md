# Known issues

Updated 16 Dec 2026, branch `claude/phase-a`. Only issues that are real and still open.

| # | Issue | Effect | Status |
|---|---|---|---|
| 1 | Windows has not yet shown a full pytest run with zero failures | last run on your PC (5dcf255) had 1 failed test-helper case; fixed in fef8e6a, not yet run there | waits on your targeted check |
| 2 | No browser in the cloud | pages are checked by status code and content only; nobody has looked at them in a browser since Phase 3 | your look on Windows |
| 3 | Day 2 live check not run | discovery, quota and retention are proven on Day 1 only | your `-LiveCheck`, 20+ hours after Day 1 |
| 4 | Your database is at `c2e4a6b8d0f1`; code needs `e7a9c1d3f5b7` | the app refuses to start until you migrate (backup first) | your `-Migrate` step |
| 5 | Emerging-channel category labels missing | filters exist, the six labels in P2 are not shown | next milestones |
| 6 | Provider status lacks "last verified successful call" and observed/estimated/relative labels | the Keyword Research page can't show when a provider last worked | next milestones |
| 7 | Daily run has no "skipped" status and no report page | a job not run for a reason is shown as nothing | next milestones |
| 8 | Competitor tags and classification history missing | notes exist; changes aren't logged | next milestones |
| 9 | Windows reader-thread behaviour can't be simulated here | only your PC can confirm the subprocess fix | waits on you |

Not issues, by design: no search volume, difficulty, RPM, revenue, demographics or growth figures; local
LLM off; own analytics, derived metrics and MCP writes off by default.
