# Phase 3 – UI audit and design plan (2026-12-16)

Base: `claude/user-data-export` @ e525468 (297 tests passing). Work branch: `claude/phase3-ui`.
Policy flags unchanged: `derived_metrics_approved=false`, `llm_enabled=false`. No database, `.env` or API-key changes.

## 1. Current frontend architecture

- FastAPI + Jinja2, server-rendered. One router (`backend/app/ui.py`, 1,258 lines) renders 31 templates in
  `backend/app/templates/`. Two extra form routes live in `main.py` (`/ui/channels`, `/ui/channels/{id}/toggle`, `/ui/collect`).
- No build step, no JS framework, no static folder. All CSS (≈170 lines) and the only JS (busy banner, chart tooltip)
  are inline in `base.html`. Shared Jinja macros: `_macros.html` (snap, n, dt, dur, ytc, notes, review buttons, raw chart)
  and `_audience.html`.
- Every page goes through `_page()`, which adds the research-group list, the current group (cookie `yti_group`
  or `?group=`), nav, help line, flash message, key/alert flags and the database path.
- Data sources: SQLAlchemy models (Channel, ChannelSnapshot, Video, VideoSnapshot, DiscoveryQuery/Hit/Event,
  ResearchTopic, Report, ResearchJob, Alert, ResearchNote, ChannelGroupLink …). Every visible figure is either a raw
  YouTube Data API value with its collection time or a count of this tool's own rows.

## 2. Audit findings

| # | Area | Finding | Fix in Phase 3 |
|---|------|---------|----------------|
| A1 | All pages | CSS inline in base.html; every page restyles with ad-hoc `<p class=muted>` blocks; no component layer | Move to `static/app.css` + `static/app.js`, add `_ui.html` component macros |
| A2 | Visual | Violet→pink→orange gradient on active nav, buttons, stat tiles and hero: loud, "template" look | One indigo accent; gradient only on the logo mark |
| A3 | Layout | No top bar. Group selector is a bare form above every page; no global search; no theme switch | Sticky top bar: group selector, search, alerts bell, theme toggle, mobile menu |
| A4 | Navigation | 19 links in 5 groups; names don't match the product (Owned Channels, Competitor Intelligence…) | Spec's 10 main items + a "Workspace" group so no page is removed |
| A5 | Navigation | Active link uses `startswith`, so `/topics/gaps` lights up two items | Longest-prefix match computed in Python |
| A6 | Overview | Mostly bullet lists; "Unread alerts" tile links to the page it's on; "Waiting for review" ignores the selected group | Card sections per spec; alerts anchor; group-scoped lists |
| A7 | Competitors | One table per classification per group; no search, filter or select-to-compare | Cards/table tabs, live search, classification filter, per-group "compare selected" |
| A8 | Emerging | **Bug:** pagination markup sits inside `{% block title %}` (renders in the browser tab title). 14 filters always open | Bug fixed; filter bar collapses; emerging card component |
| A9 | My Channels | Wide 9-column table, unusable on phones | Owned-channel cards |
| A10 | Topics | Plain table | Evidence-backed topic cards with "?" for unknown values |
| A11 | Channel page | ~10 stacked sections, hard to scan | Header card + working tabs (Overview, Videos, Discovery, Audience, Notes & profile) |
| A12 | Destructive actions | Ignore, Stop tracking, remove relationship/search/evidence, unlink group, disable channel run with no confirmation | `data-confirm` + native `<dialog>` confirmation |
| A13 | Mobile | Sidebar wraps into a block of links at the top | Off-canvas drawer; tables scroll; key tables stack into cards under 640 px |
| A14 | Avatars | `thumbnail_url` is stored but never shown | Avatar component with initials fallback (http(s) URLs only) |

Not broken, kept as is: every POST handler, the busy banner, raw-value charts, privacy gate, host/CSRF middleware.

## 3. Design system (tokens in `static/app.css`)

- **Colour:** neutral slate surfaces; one accent (indigo `#4f46e5` light / `#8b8cf8` dark); status colours
  success/warning/danger/info/neutral, each with a tinted background. No gradients except the logo.
- **Theme:** light and dark. Follows the system until the user picks one in the top bar (saved in localStorage).
- **Type:** system UI stack; scale 12 / 13 / 14 (body) / 16 / 20 / 24; weights 400/500/600/700; tabular numbers.
- **Spacing:** 4-px scale (4, 8, 12, 16, 20, 24, 32, 40).
- **Radius:** 6 (inputs, buttons), 10 (cards), 999 (badges). **Shadows:** `sm` on cards, `md` on menus/dialogs.
- **Icons:** inline SVG sprite (own simple strokes, 18 px in nav, 16 px inline). No icon dependency.
- **Buttons:** primary, secondary (default), ghost, danger; sizes sm/md.
- **Inputs:** one style for input/select/textarea, visible focus ring.
- **Cards:** `card` (generic), `ccard` (channel/competitor/emerging), `tcard` (topic), `stat`, `panel` (section with header).
- **Tables:** `.tbl` wrapper, sticky header, `table.stack` collapses rows into labelled blocks on phones.
- **Badges:** `badge` + tone (`ok`, `warn`, `bad`, `info`, `muted`, `accent`); review status and classification map to fixed tones.
- **States:** busy banner (loading), `empty` component with a next action, `msg` (info/warn/error).

## 4. Component inventory (`templates/_ui.html`)

`icon(name)`, `avatar(channel)`, `badge(text, tone)`, `status_badge(status)`, `class_badge(classification)`,
`page_head(title, help, actions)`, `panel_head(title, link, count)`, `stat(label, value, note, href)`,
`metric(label, value)`, `snap_metrics(snapshot)`, `channel_card(c, snapshot, links, group_names)`,
`competitor_card(c, snapshot, link, latest_upload)`, `emerging_card(view, …)`, `topic_card(t, n_results)`,
`empty(text, href, action)`, `tabs`/`tabpanel` markup + JS, `confirm` via `data-confirm`.

## 5. Page-by-page plan

| Page | Route | Plan | Data |
|------|-------|------|------|
| Layout | all | Sidebar (10 main + Workspace), top bar, footer | `_page()` context |
| Overview | `/` | Stat tiles; owned channel cards; competitors per group; waiting for review; recently discovered; recent videos; topics; latest audience questions; alerts, jobs, reports | stored rows only, scoped to the group |
| Owned Channels | `/my-channels` | Add form; channel cards; collection; jobs | unchanged handler |
| Competitor Intelligence | `/competitors` | Add form; per group: search box, class filter, cards/table tabs, select 2–5 → Compare (same group only) | handler + latest upload per channel |
| Compare | `/compare` | Restyled; column headers with avatars | unchanged |
| Global search | `/search` (new, GET, read-only) | Stored channels, topics, saved searches, stored videos matching the words | SQL `LIKE` on stored text; group-scoped where the row has a group |
| Emerging | `/emerging` | Collapsible filters, emerging cards, pagination fixed | unchanged |
| Topic Research | `/topics` | Create form; topic cards | + stored result count per search |
| Content Opportunities | `/topics/gaps` | Restyled coverage table (no scores) | unchanged |
| Audience Intelligence | `/audience` | Restyled cards | unchanged |
| Reports | `/reports` | Restyled | unchanged |
| Channel detail | `/channels/{id}` | Header card + 5 tabs | unchanged |
| Other pages | all | Pick up the new tokens/components automatically | unchanged |

## 6. Files

New: `backend/app/static/app.css`, `backend/app/static/app.js`, `backend/app/templates/_ui.html`,
`backend/app/templates/search.html`, `backend/tests/test_phase3_ui.py`, this document.
Changed: `main.py` (mount `/static`, privacy gate lets `/static` through), `ui.py` (nav, active link, overview
data, competitors/topics extras, `/search`), `base.html`, `overview.html`, `my_channels.html`, `competitors.html`,
`emerging.html`, `topics.html`, `topic_gaps.html`, `channel.html`, `compare.html`, `_macros.html`, `_audience.html`,
`audience.html`, `reports.html`.

## 7. What the UI will not show (policy)

No outlier, velocity, trend, competition, opportunity or growth scores; no growth %, RPM/CPM, search volume,
demographics or sponsor counts (all appear in the reference screenshots). Unknown values show "?" or "—" with the
reason, never 0. Groups are never added together; comparisons stay inside one group.

## Status (2026-12-16)

Implemented on branch `claude/phase3-ui`:

- Design system: `backend/app/static/app.css` (tokens, light/dark, layout, components, responsive),
  `backend/app/static/app.js` (theme, mobile menu, tabs, confirm dialog, list filter, card/table
  switch, compare picking, chart tooltips), `backend/app/templates/_ui.html` (icons and macros).
  Served by the app itself under `/static/`; no CDN, no new Python or JS dependency.
- New shell: grouped sidebar with the spec's menu, top bar with research-group selector, stored-data
  search, alerts link and theme switch.
- Pages redesigned: Overview, Owned Channels, Competitor Intelligence, Compare, Emerging Channels,
  Topic Research, Content Opportunities, Audience, Research Reports, channel page (tabs).
- New: `GET /search` (stored rows only, group-scoped, no quota).
- Compare refuses channels whose research groups don't overlap; the competitor page only lets you
  pick channels from one group at a time.
- Quota-spending and destructive buttons ask first (confirm dialog; plain submit without JS).
- Fixed: Emerging Channels page put its pagination links inside the page `<title>`.

Not done / limits: no account menu or notification centre (single local user; alerts stay on the
Overview), no screenshots (no browser in the build sandbox), not yet run on Windows.
