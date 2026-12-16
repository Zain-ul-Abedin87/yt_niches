# Known issues

Updated 16 Dec 2026, branch `claude/phase-a`. Only issues that are real and still open.

| # | Issue | Effect | Status |
|---|---|---|---|
| 1 | No browser in the cloud | pages are checked by status code and content only; nobody has looked at them in a browser since Phase 3 | your look on Windows |
| 2 | Day 2 live check not run | discovery, quota and retention are proven on Day 1 only | your `-LiveCheck`, 20+ hours after Day 1 |
| 3 | Your database is at `d4f6a8c0e2b3` (your validate run, 16 Dec); code needs `f1b3d5e7a9c2` | the app refuses to start until you migrate (backup first) | your `-Migrate` step |

Closed in milestone 2 (mocked tests only): emerging-channel categories, provider last-verified call and data
kind, "skipped" daily runs and the daily run report, competitor tags.

Not issues, by design: no search volume, difficulty, RPM, revenue, demographics or growth figures; local
LLM off; own analytics, derived metrics and MCP writes off by default.

Closed 16 Dec: zero Windows test failures (validate.ps1 on 61b654f: 534 passed, 1 skipped, 0 failed), and the reader-thread fix confirmed on your PC.
