# Development progress report

One section per milestone, newest first. Proof kinds are kept apart: "mocked" means cloud tests with an
in-memory database and a fake YouTube API; nothing here is a Windows, browser or live API result unless it
says so.

## Milestone 1 (16 Dec 2026): opportunities, titles, keyword lists, export v3
**Built**
- Opportunities carry all 12 parts of P6: problem, target audience, search intent, evidence, competitor
  coverage, owned coverage, content gap, angle, market relevance, evidence limitations, hypothesis,
  recommendation; plus a link to a saved brief of the same group. Each shows a support label (supported,
  partly supported, hypothesis) and its missing parts. Competitor coverage alone stays a hypothesis.
- Every change to an opportunity is logged (field, old, new, who, when). Status "used" added. Compare 2–6
  opportunities, same group only. Claude can edit an opportunity only while it is still proposed.
- Titles in a saved brief take target audience, reason, differentiation, structure and limitations. A
  title missing the first four is listed and the brief shows as incomplete. You review each title
  (approve, reject, used, feedback, published video ID); Claude has no tool for that.
- Keyword lists: seeds, related, long-tail, variations, questions, problems; clusters and intent labels;
  compare two lists of the same group. Page `/keyword-lists`, `yti research kwlist-*`, MCP read tools.
  Lists never show search volume.
- Export format version 3 carries all of the above; older exports still import. Migration `e7a9c1d3f5b7`.

**Verified (mocked)**: 520 passed, 2 skipped on Python 3.13 and 3.12. Migration up and down on a test
database. 8 new tests in `test_master_milestone1.py`.

**Not verified**: anything on your PC; the new pages in a browser.

**Scores** (method in `MASTER_EXECUTION_TRACKER.md`): built share 82%, live share 8%. These replace earlier
estimates made with a looser method; they are not a drop in quality.
