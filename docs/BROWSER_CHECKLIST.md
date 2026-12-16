# Browser click-through checklist (owner, Windows)

Date: 2026-12-16. Branch: `pa-ui` (Phase A, tasks A6 to A8).

## Why this is a manual checklist

No real browser could run in the build environment, so the dashboard has **not** been
tested in a real browser yet. What was tried:

- `pip install playwright` worked, but `python -m playwright install chromium` fails with
  `connect ECONNREFUSED 127.0.0.1:1`. The environment sets `PLAYWRIGHT_DOWNLOAD_HOST=http://127.0.0.1:1`
  on purpose, so browser downloads are switched off there. It was not overridden.
- `/opt/pw-browsers` (the Playwright browser folder) is empty, and the Playwright MCP browser
  looks for `/opt/google/chrome/chrome`, which isn't installed.
- Ubuntu 24.04 only ships Chromium and Firefox as snaps, and its apt mirrors are plain HTTP,
  which the environment's proxy doesn't carry.

All UI tests (`backend/tests/test_phase3_ui.py`, `test_phase_a_ui.py`, `test_ui.py`, `test_redesign.py`)
check the server-rendered HTML only. Layout, JavaScript, theme and phone widths need this checklist
or the optional browser test below.

## Option A: automatic browser test (about 5 minutes, once)

In PowerShell, in the project folder:

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m playwright install chromium
$env:YTI_BROWSER_SHOTS = "$PWD\browser_shots"
.venv\Scripts\python -m pytest backend/tests/test_browser_optional.py -v
```

It serves the app from an in-memory database filled with made-up demo data (never `data\yti.db`,
no YouTube calls), opens every menu page at 375, 768 and 1280 px in light and dark, and checks:
HTTP 200, one page heading, the theme applied, no sideways scrolling, no JavaScript errors. It also
switches the research group on Trends and checks the date range survives, opens the phone menu,
and checks an empty state and a hidden subscriber count. Screenshots land in `browser_shots\`.
Send the pytest output (and a few screenshots) back; until then nothing counts as browser-tested.

## Option B: click through by hand on a demo database

Use a separate demo database so your real one is never touched:

```powershell
.venv\Scripts\python -m backend.tests.demo_data C:\Temp\yti_demo.db
$env:YTI_DATABASE_URL = "sqlite:///C:/Temp/yti_demo.db"
$env:YTI_YOUTUBE_API_KEY = ""
.venv\Scripts\python -m backend.app.cli serve --port 8001
```

Open http://127.0.0.1:8001. When done, press Ctrl+C and close that PowerShell window
(the two `$env:` lines only apply to that window). `demo_data` refuses to write to a file that exists.

Check each box at three widths: phone (DevTools device toolbar, 375 px), tablet (768 px) and
desktop (1280 px or wider), and in light and dark (moon/sun button, top right).

### Every page in the menu

| Page | Loads | 375 | 768 | 1280 | Light | Dark | Notes |
|---|---|---|---|---|---|---|---|
| Overview `/` | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Owned Channels | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | three cards: Survival Pulse Zone, The Survival Legacy, FuturesTech |
| Competitor Intelligence | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | none of your three channels listed |
| Global Discovery `/videos` | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Emerging Channels | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Topic Research | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Content Opportunities | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Audience Intelligence | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Research Reports | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Start here | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Suggestions | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Research groups | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Compare channels | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Keyword Research | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Trends | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Saved Research | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Creative References | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Automation | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| API Quota | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |
| Settings | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ | |

For each: the page has one heading and a help line, nothing scrolls sideways (tables may scroll
inside their own box), text is readable in dark mode, and there's no error in DevTools > Console.

### Research groups stay apart

- ☐ Pick **Technology** in the top bar. Overview, Owned Channels, Competitors, Emerging, Topics,
  Trends and Saved Research show FuturesTech and technology channels only. No Survival Pulse Zone,
  The Survival Legacy or firearms competitor anywhere.
- ☐ Pick **Firearms / Survival**: the reverse. FuturesTech appears nowhere.
- ☐ Pick **All research**: groups are shown as separate sections, never added together.
  On Trends each row names its research group.
- ☐ FuturesTech is never shown as a competitor or creative reference.

### Date range (top bar, second row)

- ☐ Shown only on Emerging, Global Discovery, Trends, Saved Research, Research Reports,
  Automation and API Quota.
- ☐ "Last 7 days" and "Last 30 days" fill the dates and filter the list; a blue line says which dates apply.
- ☐ Type From after To: a red message says no date filter was applied.
- ☐ With a date range set, switch research group: the dates (and any other filters) stay.
- ☐ "Any date" clears it.

### Emerging Channels filters (A6)

- ☐ Open Filters. Subscribers from 1000 to 20000: only channels in that raw range.
- ☐ "Hidden counts" = include: Demo Hidden Prepper also shows, with "hidden" (never 0).
- ☐ "Hidden counts" = only: just the hidden one.
- ☐ Videos from 20 to 100: only channels in that raw range. Demo Unseen Channel (no collection, "?")
  never matches a range.
- ☐ Type `abc` in a range box: a red message names the box; the rest of the list still shows.
- ☐ Order offers first found, title and channel created only (no subscriber, view or video order).

### Forms, empty and loading states

- ☐ Keyword Research: "Add a search" opens; saving with an empty field is blocked by the browser.
- ☐ Any filter button shows "Loading…" briefly; any POST button shows the "Working on …" banner.
- ☐ Automation: "Run the daily job now" asks for confirmation first (Cancel does nothing).
  **With the demo database and no API key, press Cancel.**
- ☐ Empty states: Reports, Trends, API Quota and Automation with From = 2099-01-01 each show an
  empty box with a "Show any date" button; Audience Intelligence (the demo has no comments) shows
  an empty box with a next step.

### Phone layout (375 px)

- ☐ Menu button opens the side menu; tapping outside or pressing Esc closes it.
- ☐ Search icon opens the search box.
- ☐ Tables on Keyword Research, Trends, API Quota and Automation turn into stacked rows with labels.
- ☐ The date range fits on screen (wraps onto two lines).

## Report back

Send: the pytest output from Option A, or this checklist with any unticked boxes and a screenshot
of each problem. Say which width and theme it was.
