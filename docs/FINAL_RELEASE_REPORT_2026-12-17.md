# Final product audit and UAT release report (17 Dec 2026)

Branch `claude/phase-a`. The release commit is the commit that adds this file; the message to you names it.
Nothing here was run against your database. Cloud results come from tests and a made-up demo database.

**What counts as evidence here**

- **Live** means it ran on your PC with your data, and the commit is named.
- **Automated** means it was covered by mocked tests or fake clients. It is never live evidence.
- **Browser** means a real Chromium run of `scripts/e2e_browser.py` on your PC (this cloud can't download a
  browser). HTTP-level page checks are not counted as browser tests.

Live evidence so far comes from 055fc2a on 17 Dec:

- validate.ps1: 628 passed, 19 PASS, 0 FAIL, database SHA-256 unchanged
- LiveCheck: 18 PASS, 0 FAIL, 6 NOT YET
- DailyRun: 20 PASS, 0 FAIL, backup `yti-20261217-150953.db`

None of that is re-counted for this release. The new commit needs its own `validate.ps1` run.

Evidence on dcbeb90 itself (his PC, 17 Dec 16:55 PKT, read-only):

- validate.ps1: pytest 715 passed (10m09s), 19 PASS, 0 FAIL, 4 NOT YET (Task Scheduler, browser look, MCP in Claude,
  scheduled task in doctor), database SHA-256 `061a58320e8650fe` before and after, 26 pages 200.
- 715 here vs 712 in the cloud: the same 715 tests. The cloud skips 3 that need Windows DPAPI, Chromium and so on;
  his PC runs them. Nothing was added or removed.
- doctor warned about 1 uncommitted file. `data/` and `logs/` are ignored by git, so it isn't a run report; which
  file it is still needs `git status --short` from his PC.

c31f6b3 (suite fixes) has no validate.ps1 run of its own yet.

## 1. Separate figures

| Measure | Figure | How it's counted |
|---|---|---|
| Business vision completion | **15%** | 1.5 of the 10 vision capabilities proven on your data (unchanged; tracker method) |
| Core feature completion (built) | **80%** | Section 2: 14 built + 4 partial (half) of 20 features |
| Advanced filter completion | **75%** | Section 3: 10 done + 4 partial (half) of 16 filters |
| Live API validation on your data | **25%** | 5 of 20 features seen working on your PC (055fc2a) |
| Actual browser E2E validation | **115 of 115 checks on c31f6b3** | Real Chromium run on your PC, 17 Dec 18:16 PKT, demo database, desktop and phone widths, no outside requests. The first run (dcbeb90) had 5 suite bugs, fixed in c31f6b3. This covers the demo data and the pages tested, not your live data or every click path |
| Multi-user readiness | **0%** | Single owner. Only a password-protected, look-only demo exists |
| External approval blockers | **7 open** | Section 7 |

This is not a production-ready multi-user SaaS. It is a single-owner local research tool, plus a restricted
read-only demo for testers.

## 2. Feature matrix

| Feature | Implementation | Browser test | Live API result | Known bugs / gaps | Remaining dependency | UAT ready |
|---|---|---|---|---|---|---|
| Your channels (collection, never competitors) | built | not run | proven: DailyRun 055fc2a | — | — | yes (demo data) |
| Competitor tracking and compare | built | not run | collected in DailyRun 055fc2a; compare not looked at | — | — | yes |
| Emerging-channel discovery | built | not run | Day 1 + Day 2 discovery ran | no growth figures (blocked) | derived-metrics approval for growth | yes |
| Video research (stored + live search) | built | not run | live search not run on your PC | duration only in live search | — | stored only (live search is a POST, closed to testers) |
| Niche and sub-niche research | built | not run | none | — | — | yes |
| Keyword research | partial | not run | results per market proven (LiveCheck) | no volume or difficulty | Google Ads API Basic, Trends alpha | yes |
| Topic compare | built | not run | none | — | — | yes |
| Audience problems | built | not run | none | comment collection off by default; empty until you record problems | your choice to collect comments | yes |
| Content gaps | built | not run | none | word match on stored records only | — | yes |
| Content opportunities | built | not run | none | — | — | yes |
| Daily ideas | partial | not run | daily report proven | Suggestions page and report only; no separate daily idea generator | — | yes |
| Next-level ideas | missing | — | — | not designed | Claude (paid) or a design decision | no |
| 7 titles, hooks, thumbnails | partial | not run | none | rules mode gives templates (section 4) | Claude, or audience problems you record | yes, labelled "made by rules" |
| AI Research Assistant | built (rules); Claude off | not run | no real Claude call made | — | key in .env + your spending yes | rules mode only |
| Creator strategy | partial | not run | none | your own notes + brief next actions; no strategy generator | — | yes |
| Own analytics | built, off | not run | none | — | your Google sign-in per channel | no (off) |
| Saved research (briefs, lists, notes) | built | not run | none | — | — | look only |
| Reports | built | not run | proven: report says what changed | — | — | yes |
| Daily automation | built | not run | proven: DailyRun 20 PASS | — | your yes for Task Scheduler | n/a |
| Growth / outlier scores | blocked | — | — | refused until approved | Google derived-metrics approval | no |

## 3. Filter audit (Discover Channels and video search)

I only built filters that rest on raw YouTube values or your own labels. The **Total channel views** range is
new in this release. It uses the latest raw `viewCount`, with inclusive bounds. A channel that was never
collected never matches, and isn't treated as 0. Tests: `test_total_views_range_*`.

| Filter | Status | Note |
|---|---|---|
| Keywords | partial | Stored and live video search take a query; Discover Channels has no free-text box (use candidate niche/sub-niche) |
| Niche / sub-niche | done | your own labels, exact match |
| Research group | done | top-bar group picker; groups never mixed |
| Subscriber range | done | raw value; hidden counts handled explicitly |
| View range | done (new) | channel total views |
| Channel creation date | done | from / before |
| Upload date | done | "has a video on/after"; live search: published within N days |
| Duration | partial | live video search only (YouTube's any/short/medium/long) |
| Country | partial | the search region, not the channel's country |
| Language | partial | the language the search asked for; YouTube doesn't report a channel's language |
| Long-form vs Shorts | not supported | no reliable API field; the old guess was removed on purpose |
| Owned / competitor exclusion | done | your channels are never listed; status and classification filters |
| Sorting | done | found date, title, creation date; never by a YouTube count |
| Pagination | done | 50 per page; a page past the end is empty, not an error |
| Saved filters | not built | filters live in the address, so a browser bookmark keeps them |
| Reset | done | Clear link when any filter is on |

**Edge cases**

| Case | Behaviour | Covered by |
|---|---|---|
| Bad input (not a number, below 0, from above to) | Reported on the page and not applied | tests + browser suite |
| Empty results | Shown as "no rows", not an error | tests + browser suite |
| Combinations of filters | Work together | browser suite |
| Same channel twice | Not listed twice | browser suite |
| Freshness | Every figure shows its collection date; nothing is re-fetched for a filter | design |

## 4. Brief quality (rules mode, demo data)

I tested a firearms-survival topic ("72-hour kit") and a technology topic ("Drone under $300").

What works:

- Every section is present: audience problem, evidence, what already covers it, angles, seven titles, hooks,
  thumbnails, limitations and next actions.
- Evidence lists real stored records with dates.
- A topic asked for in the wrong group is refused ("never mixes research groups").
- No promises of views or growth.

What fails your "reject generic output" bar:

- Titles, hooks and thumbnail concepts are fixed templates around the topic name. Examples: "Drone under $300:
  what to check first" and "Is Drone under $300 worth it? What I found".
- The audience problem reads "No audience problem recorded" until you record one with a source.

Two honest ways to raise the quality:

1. Record audience problems and notes per topic. That is free, and it changes the brief's problem, gap and
   angles.
2. Switch on Claude with your key and a spending yes.

I did not make the templates look clever, because that would be invented insight. I couldn't test your three
real channels in the cloud. A rules brief is read-only, so you can try it on your own dashboard (section 6,
step 4).

## 5. AI cost controls

- Normal searches and pages use **zero LLM tokens**. Only the assistant's "Use Claude" box can call Claude, and
  it is disabled.
- The browser suite records every request that leaves the computer. A pass means none went out.
- Claude stays off until three things are all true: `YTI_AI_ASSISTANT_ENABLED=true`, `YTI_AI_PROVIDER=anthropic`
  and a key in `.env`. There are $1/day and $10/month caps, checked before sending.
- No new paid provider was added. There were no benchmark calls and no vidIQ spend.

## 5b. First real browser run (your PC, dcbeb90, 17 Dec 16:49 PKT)

110 passed, 5 failed, in Chromium 160 on Windows, on a new demo database; no request left the computer.

- **Research groups, /competitors (2 failures):** the suite picked a group and opened the next page at once, which cut off the group choice before the app saved it. The app itself was checked over HTTP with each group saved: technology shows only Demo Gadget Desk; firearms-survival shows only the firearms channels. The suite now waits for the choice to be saved and checks it.
- **AI assistant briefs (3 failures):** the suite's selector `select[name=group]` matched the page-wide group picker in the top bar, which reloads the page when changed. It now picks the assistant form's own field inside the page content.

Neither was an app bug. The fixed suite then passed **115 of 115** on c31f6b3 (17 Dec 18:16 PKT, report
`data\e2e\20261217-181612\report.md` on your PC), including both group checks and all three assistant briefs.

## 6. Your PC: start, check, browser E2E

**Local URL:** http://127.0.0.1:8000

**Start the dashboard:**

```
.\.venv\Scripts\python.exe -m backend.app.cli serve
```

**Stages:**

1. `git pull`, then `.\scripts\validate.ps1`. This is read-only. Send me the output.
2. Install the browser. It downloads Chromium once (about 150 MB):
   ```
   .\.venv\Scripts\python -m pip install -r requirements-dev.txt
   .\.venv\Scripts\python -m playwright install chromium
   ```
3. Run the browser suite:
   ```
   .\.venv\Scripts\python scripts\e2e_browser.py
   ```
   - It makes a new demo database under `data\e2e\<time>\` and starts its own dashboard on a free port, with no
     YouTube key and AI off.
   - It drives Chromium, then writes `report.md`, `results.json` and `screenshots\` there.
   - It never opens `data\yti.db`.
   - Add `--headed` to watch it.
4. Optional: try a rules brief on your own dashboard (Assistant page), one topic per group.

## 7. External blockers

1. Google derived-metrics approval: growth and outlier figures.
2. Google Ads API Basic access: search volume and difficulty.
3. Google Trends API alpha: trends.
4. Your Google sign-in per channel: own analytics.
5. Anthropic key and your spending yes: Claude briefs.
6. Your yes: ngrok tunnel for testers, and Task Scheduler.
7. Publishing the privacy page on a public repo.

## 8. Team UAT: restricted read-only demo

Tester mode serves only a **separate database**. It refuses to switch on over `data\yti.db`.

What testers can do:

- Testers only look. Every save, search or AI button returns "Look only".
- Settings, automation, your private channel page, the API and the API docs are closed to them.

What tester mode is not:

- There are no accounts, so there's no session expiry and no per-user isolation to test.
- Everyone with the password sees the same demo. This is not multi-user.

**Setup** (a new PowerShell window; made-up data, never a copy of your database):

```
.\.venv\Scripts\python.exe -m backend.tests.demo_data data\uat_demo.db
$env:YTI_DATABASE_URL="sqlite:///data/uat_demo.db"
.\.venv\Scripts\python.exe -m backend.app.cli serve --port 8001
```

Then follow `docs/TESTER_ACCESS.md` for the password, the host name and the tunnel. The tunnel needs your yes
first.

**Tester guide** (send this to testers):

- Open the link and enter the password. Any user name works.
- This is a look-only demo with invented channels. Saving and searching are switched off on purpose.
- Walk through each menu section on a computer and on a phone.
- Try the Discover Channels filters, the group picker and the theme switch.
- Report anything broken with: the page address, what you did, what you expected, what happened and a
  screenshot.
- Don't share the link or the password.
