# Known issues

Updated 17 Dec 2026, branch `claude/phase-a`. Only issues that are real and still open.

| # | Issue | Effect | Status |
|---|---|---|---|
| 1 | No browser in the cloud | pages are checked by status code and content only; nobody has looked at them in a browser since Phase 3 | your look on Windows |
| 3 | AI assistant never called the real Claude API | tested only with a fake client; first real call happens when you add your key and turn it on (docs/AI_ASSISTANT.md) | your key and decision |

Closed 17 Dec: Day 2 live check passed on your PC (db0e47a, 17 Dec 11:57 PKT, 24 passed, 0 failed), and the first
manual daily run passed (055fc2a, 17 Dec 15:09 PKT, backup first). Day 2's "query ran again" check counts a run
from 16 Dec 16:18 PKT in an earlier try; no query was due on 17 Dec.

Closed in milestone 2 (mocked tests only): emerging-channel categories, provider last-verified call and data
kind, "skipped" daily runs and the daily run report, competitor tags.

Not issues, by design: no search volume, difficulty, RPM, revenue, demographics or growth figures; local
LLM off; own analytics, derived metrics and MCP writes off by default.

Closed 16 Dec: zero Windows test failures (validate.ps1 on 61b654f: 534 passed, 1 skipped, 0 failed), and the reader-thread fix confirmed on your PC. Your database migrated to `f1b3d5e7a9c2` (backup first) the same evening.

Day 2 on 16 Dec 23:23 (61b654f): every snapshot, duplicate and key check passed, and the daily job succeeded. Two checks failed:
"query #1 ran again on Day 2" (the query already had results from 2 runs, so it had run after Day 1, in an earlier Day 2 try,
and was not due again) and "daily report says what changed" (report #5 was still Day 1's first report, because Day 1 ran
just after local midnight and Day 2 fell on the same local date, when the daily job builds no second report). Fix: Day 2
now waits for 20+ hours and a later local day, and both checks are judged against Day 1 instead of against the current
try. New tests reproduce both cases and one shows the checks still fail when nothing ran after Day 1.

Closed 16 Dec (mocked tests only): Bugs A, B and C from the audit of 61b654f. Invented evidence such as Q999999 was
labelled "supported"; an opportunity could link a topic, note or evidence from the other research group; and
`audience_problem` skipped the figure check on create and import. Evidence now has to resolve to a stored record of
the same group, refs that stop resolving drop the label to "hypothesis", and imports skip figures and drop
other-group note links. Details: `docs/AUDIT_BUGS_ABC_2026-12-16.md`.

Closed 16 Dec (mocked tests only), from the (b) gap audit:
- `get_reference_channel_profile` (MCP) listed an owned channel when one of your channels had a reference
  classification. It now skips owned channels; a test covers it.
- A saved brief could promise views, virality or income in its report or titles. Saving now refuses such
  sentences unless they deny the promise, and the brief lists any of the 10 report headings it lacks.
- Audience questions found by a group's searches on channels not linked to the group were left out of the group.
  They are now in the group of the search that found the video.

Still open: browser tests (tracker row 31) can't run in the cloud. The word match behind "no upload of yours
shares its words" was improved on 17 Dec 2026 (F10: titles and tags, word endings, one-letter typos,
filler words dropped, questions with no topic words never listed as unmatched). It is still a word match:
treat it as a pointer, not a finding.

Closed 17 Dec (mocked tests only), found in the release review:
- Opening the app through ngrok meant adding the tunnel address to `YTI_ALLOWED_HOSTS`, which gave anyone with
  the address full owner rights: running searches on your quota, adding and deleting data, settings, and seeing
  the database path. A tunnel request also arrives from 127.0.0.1, so "local only" did not tell a stranger from
  you. Now a tunnel uses tester mode (`docs/TESTER_ACCESS.md`): password, look-only, admin pages and the API
  closed. Requests to localhost that carry tunnel headers are no longer treated as yours.
- `validate.ps1` compared only the database file's modified time. It now records the SHA-256 of the database
  (and its -wal and -journal) before and after the read-only stages, runs the read-only legacy niche check, and
  previews the 30-day rule and the backup clean-up without changing anything.

Still open 17 Dec: tester mode has not been tried through a real tunnel, and the cloud still cannot download a
browser (Playwright's download is refused here), so the browser look stays yours.

AI cost control (17 Dec, fake-client tests only): Claude's real output size, thinking tokens, pass rate and
timing are not known until you turn Claude on; the cost table on /assistant then shows real figures. Token
estimates before sending are an overcount (characters ÷ 3), so the limits err toward refusing. The dashboard
page runs 93 database statements per load, the same however many videos you have; not changed, because
nothing on your data shows it slow. Provider prompt caching isn't used because the fixed prompt is shorter
than the provider's minimum.
