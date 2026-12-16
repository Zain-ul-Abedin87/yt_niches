# Known issues

Updated 16 Dec 2026, branch `claude/phase-a`. Only issues that are real and still open.

| # | Issue | Effect | Status |
|---|---|---|---|
| 1 | Windows has not yet shown a full pytest run with zero failures | last run on your PC (5dcf255) had 1 failed test-helper case; fixed in fef8e6a; your targeted check on 61b654f passed (29 passed) | waits on your full `validate.ps1` run |
| 2 | No browser in the cloud | pages are checked by status code and content only; nobody has looked at them in a browser since Phase 3 | your look on Windows |
| 3 | Day 2 live check not run | discovery, quota and retention are proven on Day 1 only | your `-LiveCheck`, 20+ hours after Day 1 |
| 4 | Your database is at `c2e4a6b8d0f1`; code needs `f1b3d5e7a9c2` | the app refuses to start until you migrate (backup first) | your `-Migrate` step |
| 5 | Windows reader-thread behaviour can't be simulated here | only your PC can confirm the subprocess fix | waits on you |

Closed in milestone 2 (mocked tests only): emerging-channel categories, provider last-verified call and data
kind, "skipped" daily runs and the daily run report, competitor tags.

Not issues, by design: no search volume, difficulty, RPM, revenue, demographics or growth figures; local
LLM off; own analytics, derived metrics and MCP writes off by default.
