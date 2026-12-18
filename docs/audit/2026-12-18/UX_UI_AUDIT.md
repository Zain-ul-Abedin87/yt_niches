# UX and UI audit, 18 Dec 2026

Judged in headless Chromium at 1366×900 on the live-shaped database, from the screenshots in `screenshots/` and
the audit runs. Mobile and real Windows rendering (fonts, scaling at 125%/150%) were **not** checked.

## What works

- **Every number says where it came from and when.** Raw YouTube values are marked, computed ones carry †, and each
  table shows collection dates. That's rare in this category and it's the product's best trait.
- **Empty states explain themselves.** "Nothing stored for this niche yet. Save one of the searches below. Saving
  uses no quota; running a search uses 1 of the 100 daily searches." A beginner knows what to do and what it costs.
- **Group isolation is now visible.** The wrong-group notice ([screenshot](screenshots/final_025_GN_technology_selector_technology_entry_plain_Firearms_o.jpg))
  says where the research is and links there.
- **Filters keep their values** across back, forward and reload (NAV-BF PASS).
- **No JavaScript errors** on any of the 90 checks after BUG-09. The audit fails any check that logs one.

## Problems, most harmful first

| # | Problem | Where | Effect | Fix |
|---|---|---|---|---|
| UX1 | The "No YouTube API key yet" banner sat on top of **every** page | all pages | In tester mode testers thought the app was broken | **Fixed for testers** in this audit. The owner still sees it everywhere; consider Overview and Start here only |
| UX2 | Junk phrases in prominent places (see quality audit) | /research, /niches/{slug}/ideas | Kills trust | OPEN-04 |
| UX3 | Main inputs folded away: "Add a search", "New topic", the Notes tab | /keywords, /topics, channel page | First-time users don't find the main action | Open the panel when its list is empty (OPEN-05) |
| UX4 | 15-field opportunity form plus a CLI hint | /opportunities | Overwhelming; the CLI hint is wrong for testers | Short form (title, evidence, note), rest under "More"; drop the CLI text (OPEN-08) |
| UX5 | Two "search" boxes on Explore Niches (header search and page search) both named `q` | /niches | Easy to type in the wrong one; my own checker did | Label the page one "Filter categories" |
| UX6 | Sidebar has 28 links: 15 under Research, 13 under More tools | all pages | A new creator doesn't know where to start | Collapse to Research, Niches, Channels, Ideas, Settings; move the rest under More |
| UX7 | The niche page repeats the "Research of the group…" message and the wrong-group notice one under the other | /niches/{slug} under the wrong group | Two boxes say related things | Merge into one message when `elsewhere` is set |
| UX8 | Discover Channels Filters panel collapsed by default | /emerging | The new Channel country filter is one click deeper | Open the panel when any filter is set (it does), keep closed otherwise; acceptable |
| UX9 | Video Lab has no country filter | /niches/{slug}/videos | Inconsistent with Channels and Discover | OPEN-02 |

## Accessibility (spot checks only)

- Tabs use `role=tab` with `aria-controls`; busy states set `aria-busy`. Good.
- Right-to-left titles get `dir="auto"`. Good.
- Not checked: colour contrast measured, keyboard-only walk of every page, screen reader.

## Verdict

Clear, honest and calm. Too many pages for a first-time user, and the main actions hide in folded panels. For a
private beta, UX1 is fixed; fix UX2, and give testers a 5-page route (Explore Niches → niche → Channels → Video Lab →
Methodology) instead of the whole sidebar.
