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

## Milestone 2 (16 Dec 2026): provider status, emerging categories, daily report, tags
**Built**
- Provider status shows, per source: configured, authorized, connection, last verified successful call,
  kind of figure (observed, estimated, relative, unavailable), source, markets and limits. Readings you
  recorded yourself (for example Google Trends) are shown apart and never count as a connection. Keyword
  Research page and `yti providers`.
- Emerging channels: six categories per channel (newly discovered, recently created, small, recently
  active, verified growing, insufficient growth evidence). You choose each window; a window you leave empty
  is shown as "not set", never as "no". Hidden subscriber counts never count as small. "Verified growing"
  is always unavailable while derived metrics are off, so every channel sits in "insufficient growth
  evidence". Page `/emerging` and MCP `list_emerging_channels`.
- Daily run: a run that isn't started (already succeeded today, one in progress, daily limit) is recorded
  as "skipped" with the reason; skips never count toward the 3-runs-a-day limit. Each run saves a "Daily
  run report" with the 12 sections of P9. Next actions come only from failures, skipped steps and missing
  evidence; with nothing to go on it says so instead of suggesting videos.
- Your tags on research channels, per research group: add, remove, filter on the Competitors page, logged
  in the channel's history, exported (format 3, optional key). Your own channels can't be tagged.
  Migration `f1b3d5e7a9c2`.

**Verified (mocked)**: 530 passed, 2 skipped on Python 3.13 and 3.12. 10 new
tests in `test_master_milestone2.py`. Migration up and down on a test database.

**Not verified**: anything on your PC; the pages in a browser; a real daily run report.

**Scores**: built share 88% (was 82%), live share 8% (unchanged). Method in `MASTER_EXECUTION_TRACKER.md`.

## Milestone 3 (16 Dec 2026): acceptance A-H, own analytics steps, handover docs
**Built**
- `scripts/acceptance.py` now checks scenarios A-H on a temporary copy of the database and labels each
  one with what kind of proof it is. A, B, C, E and G are checked from your data; D needs your own
  analytics sign-in; F (Windows) is checked by `validate.ps1`; H is your own review.
- Scheduled tries that find nothing to do now record a "skipped" run (`daily --check --record-skip`,
  used by `run_daily.ps1`). Plain `--check` stays read-only. `doctor` and the Start page ignore
  skipped tries when they show the last run.
- `OWN_ANALYTICS_SETUP.md`: one step list for all three channels; the DPAPI line now matches the code
  (no plain-text fallback).
- Handover docs: `WINDOWS_PROCEDURE.md`, `USER_GUIDE.md` (built from the pages' own help lines),
  `DAILY_AUTOMATION_GUIDE.md`, `BACKUP_GUIDE.md`, `SECURITY.md`, `KNOWN_LIMITATIONS.md`,
  `EXTERNAL_APPROVALS_CHECKLIST.md`, `TROUBLESHOOTING.md`.

**Verified (mocked)**: 533 passed, 2 skipped on Python 3.13 and 3.12. 3 new tests in `test_master_milestone2.py`
(13 in all). acceptance.py run on a fresh migrated test database.

**Not verified**: anything on your PC; the docs against your PC's real output.

**Scores**: built share 92% (was 88%), live share 8% (unchanged). Most of the change is documents, which
say nothing about research quality.
