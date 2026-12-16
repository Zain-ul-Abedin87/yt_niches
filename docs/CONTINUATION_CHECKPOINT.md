# Continuation checkpoint

For a new session picking this work up. Updated 16 Dec 2026, after milestone 3.

- Branch: `claude/phase-a`. Never merge, never force-push. Migration head: `f1b3d5e7a9c2`.
- The assignment: `docs/MASTER_EXECUTION_PROMPT_2026-12-16.md` (P0-P14). Status per requirement:
  `docs/MASTER_EXECUTION_TRACKER.md`. Milestone notes: `docs/DEVELOPMENT_PROGRESS_REPORT.md`.
- Owner's PC: full `validate.ps1` on 61b654f passed (534 passed, 1 skipped, 0 FAIL, 16
  Dec). His database was migrated to `f1b3d5e7a9c2` (23:21, backup first). His Day 2 `-SkipTests -LiveCheck` (23:23) failed two checks on the check's own timing (KNOWN_ISSUES row 2); fixed in the commit after 194281b. His next steps: pull, `validate.ps1 -LiveCheck` (full tests first, as the gate needs, after 00:00 on 17 Dec), then `-SkipTests -DailyRun` (see `docs/WINDOWS_PROCEDURE.md`). New master prompt saved as docs/MASTER_EXECUTION_PROMPT_2026-12-16b.md: Bugs A-C next.
  Don't mark anything verified on his PC without his output.
- Flags stay off: derived metrics, own analytics, local AI, MCP writes, comment sharing. No task
  scheduler registration, no quota or paid credits, no local AI work.

## What's left that can be done without him
- Row 31 (browser tests): the browser download is blocked in the cloud. Write Playwright tests only
  if a browser can run; otherwise leave it PARTIAL.
- Everything else in the tracker waits on his PC runs (rows marked VERIFIED needed), outside
  approvals (EXTERNAL) or his decisions (OWNER).

## How to test here
Make a virtual environment with the repo's requirements, then run
`python -m pytest -q -p no:cacheprovider backend/tests` on Python 3.12 (his version) and 3.13.
About 150 seconds each. Test files that start a subprocess use `backend/tests/subprocess_utf8.py`.
