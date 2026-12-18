# YouTube creator quality audit, 18 Dec 2026

The question here isn't "does the page load". It's "would a working creator act on what it says?" Judged on
the live-shaped data (realistic shapes, invented channels), so it rates the **logic** of the output, not the
quality of the owner's real research.

## Creator scenarios

| Scenario | Path walked in the browser | Result | Verdict |
|---|---|---|---|
| A. New creator picking a niche | /niches → Technology → Channels (US, 1k+ subs) → Video Lab 90 days → Ideas → one-input research → reload | SC-A PASS: 14 channels, 45 videos, ideas with evidence, research results, input kept after reload | Usable. Every step answers with stored evidence and says where it came from |
| B. Existing creator (FuturesTech) | own channel link in /research → /topics/gaps → research ideas | SC-B PASS: recognised as his channel; gaps and ideas load | Works, but the gap list is only as good as the stored searches. With a few searches it's thin |
| C. Creator with two niches | Technology → Firearms → back, plus wrong-group links | SC-C, GN-* PASS after BUG-02, BUG-03, OPEN-01 | Before this audit, switching groups gave confident zeros. Now it says where the research is |
| D. Non-technical tester | tester mode: password, look around, try to change something | e2e tester steps PASS (5 closed paths, "can't save anything"); curl probes S7-S13 | Safe. But a tester can only look at the owner's research; they can't try it on their own niche |

## What a creator gets, item by item

| Output | Example from this run | Would a creator use it? | Why |
|---|---|---|---|
| Channel tables with raw YouTube numbers and dates | 49 channels, filters by country, language, size, age | **Yes** | Checkable, filterable, links straight to YouTube. Better filters than UTubeRadar's table |
| Video Lab by publish window | 7d: 14 videos; 365d: 60, every row inside its window | **Yes** | Correct windows, lifetime views clearly labelled as lifetime |
| Competition assessment | "Smaller channels take most of the stored results", with counts | **Yes, with care** | Honest and explained, but it describes **your searches**, not the niche. A creator will read it as the niche. The page says so; most won't read that line |
| Observed keywords | "ai gadgets" (20 titles, 17 channels), "future technology ideas" (7, 7) | **Some** | The top rows are real. Further down: "10 future technology", "technology ideas part": title fragments, not keywords |
| Sub-niche suggestions | "2026 can buy", "gadgets 2026 can", "pin phone worth" | **No** | Word-window n-grams. A creator laughs and closes the tab. This is the weakest output in the app (OPEN-04) |
| Live-search offer | was "2026 can buy"; now "ai gadgets 2026" (BUG-12 fixed) | Now yes | Before the fix it offered to spend a daily search on junk |
| Content opportunities | Form with 15 fields, or "ask Claude"; CLI hint on the page | **Owner only** | A tester won't fill 15 fields. It's a notebook, not a generator (OPEN-08) |
| Market overview | Labelled counts: subscriber bands, new channels, languages, countries | **Yes** | Honest. Drier than UTubeRadar's editorial write-up |
| Search volume, RPM, revenue, outlier score | "not available", with the reason | Creators will ask for it | Right call under policy. Must be explained before testers arrive (see PRIVATE_BETA_PRIORITY_GAPS.md) |

## Policy and honesty checks (all PASS)

| Rule | Evidence |
|---|---|
| No fabricated search volume or competition scores | KW-4: 0 invented figures; Ideas page says volume, difficulty, CPC and RPM are not available |
| No revenue or RPM estimates | Market overview: no `$` or RPM figure (U14-U15 check) |
| No viral or trend predictions | TR-1: no "viral", "will trend", "predicted", "guaranteed" |
| No unauthorized derived metrics | No breakout, outlier, views-per-day; lifetime views labelled as such |
| Quota cost stated before any spend, and correct | BUG-06 fixed against Google's quota page (search.list: 1 per call, own 100/day bucket) |
| No AI call without the owner's setup | AI-1: rules mode, no provider call; Opus premium-only and off |

## Blunt verdict

The research **evidence** is solid and honest. The research **words** (phrases, sub-niche suggestions, low keyword
rows) are mechanical and will cost trust in the first five minutes. Fix OPEN-04 before testers see the Ideas and
Research pages, or point them away from those pages.
