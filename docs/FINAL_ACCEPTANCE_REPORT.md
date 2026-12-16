# Final acceptance report

Status: **not accepted.** This file is filled in only from your real Windows and live output. Mocked cloud
tests never count here.

| Scenario (P13) | Result | Evidence |
|---|---|---|
| A: Independent niche research | not run | — |
| B: Firearms-survival research (owned group, competitors, 7 titles, saved brief, your review) | not run | — |
| C: Technology research (FuturesTech), isolated from firearms | not run | — |
| D: Own-channel analytics (needs your sign-in) | not run | — |
| E: Daily automation (manual run, backup, report, scheduled run, next day) | not run | — |
| F: Recovery (backup, restore, integrity, export, dry-run import) | not run | — |
| G: Security and policy | not run | — |
| H: Browser and MCP | not run | — |

How each scenario is checked on your PC:
- A, B, C, D, E, G: `scripts\acceptance.py` (also run inside `validate.ps1`) reads a copy of your database and
  prints PASS, NOT YET or FAIL per scenario. G there covers only flags and stored data; token protection is
  proven by the test run on your PC.
- F: `validate.ps1` (restore-test, migration rehearsal, export, dry-run import).
- H: you, opening the pages in a browser and asking Claude Desktop one research question through MCP.
  The script prints NOT CHECKED HERE for F and H; it never passes them.

Each result names its kind of proof: mocked test, simulated Windows, real Windows, browser, real API or
owner-reviewed research. One kind never stands in for another.

What must be true before "accepted":
- Zero failed tests on your PC on the final commit.
- Migration, Day 2 live check and a manual daily run pass on your PC.
- One real research workflow per group, with evidence you recorded, ending in a saved brief you reviewed.
- External approvals are listed as still outstanding where they are; the product is not called 100% while
  any are.
