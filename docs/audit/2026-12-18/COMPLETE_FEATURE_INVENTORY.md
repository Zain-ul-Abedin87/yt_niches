# Complete feature inventory, 18 Dec 2026

Sources recovered: docs/DEVELOPMENT_TRACKER.md, docs/REQUIREMENTS_MATRIX.md, docs/TRACEABILITY_MATRIX.md,
docs/NICHE_RADAR_AND_DISCOVERY_EXPANSION.md (the 23 UTubeRadar items, spec §2), docs/UTUBE_RADAR_GAP_ANALYSIS.md,
the earlier audit files (AUDIT_FINDINGS_2026-12-16, AUDIT_BUGS_ABC_2026-12-16, DISCOVERY_ENGINE_AUDIT_2026-12-17),
git history on claude/phase-a, and the code itself (52 GET routes in backend/app/ui.py, 50 service modules plus own_analytics).

The original scope (the owner's own requirements and the 23 UTubeRadar items he listed) is kept apart from
features found later on competitor products. Nothing here was added to the scope by this audit.

## How to read the status

| Status | Meaning |
|---|---|
| PASS (cloud browser) | Clicked through in headless Chromium in this audit, on the live-shaped or demo database, and it did what it should. **Not** the owner's Windows PC, **not** real data |
| PASS (mocked) | Covered only by pytest with a fake YouTube API |
| PARTIAL | Works but has a stated gap |
| NOT TESTED | Exists, no check this audit |
| NOT IMPLEMENTED / POLICY RESTRICTED / DEFERRED | As named |

Live (real-data, Windows) verification at this commit: **0 features**. The owner's earlier live checks were made
on code that has changed since, so they no longer count.

## A. Original scope: owner's custom requirements (13)

| # | Feature | Page | Status this audit | Evidence |
|---|---|---|---|---|
| C1 | Saved searches, discovery runs (search.list → videos/channels) | /keywords | PASS (cloud browser: create, duplicate, bad region; run mocked) | KW-1, KW-2, KW-3; pytest |
| C2 | Search-to-niche mapping (by niche name or seed words) | /niches/{slug} | PASS (cloud browser) | F12, F14, GN-* |
| C3 | Quota tracking and cost shown before a run | /quota, /research, /niches/{slug}/refresh | PASS (cloud browser); wording fixed (BUG-06) | PG-quota, F14 |
| C4 | Backup before writes | CLI | PASS (mocked) | pytest backup tests |
| C5 | Own channels never listed as competitors | /competitors, /emerging | PASS (mocked + e2e) | e2e, pytest |
| C6 | Relevance rules (not relevant, ignored) | tables | PASS (cloud browser) | CM-1, e2e feedback buttons |
| C7 | Research from one input (URL, @handle, video, keyword, niche) | /research | PASS (cloud browser) after BUG-01 | OI-* (11 input types), SC-A |
| C8 | Keyword suggestions, observed vs generated | /keywords, /niches/{slug}/ideas | PARTIAL: labelled correctly, phrase quality weak (OPEN-04) | KW-4, F11 |
| C9 | Content opportunities, rules-based titles | /opportunities, /topics/gaps | PASS (cloud browser) | CO-1, PG-opportunities |
| C10 | Feedback buttons (relevant, not relevant, ignore) | tables | PASS (e2e) | e2e |
| C11 | MCP read tools (local, read-only) | mcp_server.py | PASS (mocked only) | pytest |
| C12 | Daily research runs | /automation | PARTIAL: runs only by hand until Task Scheduler is approved | PG-automation |
| C13 | Research groups kept apart (Technology vs Firearms/Survival) | group picker | PASS (cloud browser) after BUG-02, BUG-05 | GI-*, SC-C, NAV-BF |

## B. Original scope: the 23 UTubeRadar items

Full detail in UTUBERADAR_PARITY_REPORT.md. Summary: 15 PASS (cloud browser), 6 PARTIAL, 1 POLICY RESTRICTED
(U9 breakout label), 1 DEFERRED (U23 templates).

## C. Other app features (built over Phases 0-3 and Stages 1-2)

| Feature | Page | Status this audit | Evidence |
|---|---|---|---|
| Overview dashboard | / | PASS (cloud browser) | DB-1, e2e |
| Start here onboarding checklist | /start | PASS (cloud browser) | ON-1 |
| My Channels (owned, 3) | /my-channels | PASS (e2e); duplicate toggle forms (OPEN-06) | e2e |
| Channel profile, calendar, history, notes | /channels/{id} | PASS (cloud browser) | CD-1, CD-2 |
| Competitors and classification | /competitors | PASS (cloud browser) | CM-1 |
| Compare channels | /compare | PASS (cloud browser) | CM-2 |
| Discover Channels (emerging) with raw filters | /emerging | PASS (cloud browser) after BUG-04, BUG-09 | DC-COUNTRY, DC-COUNTRY2, 22 e2e filter steps |
| Video Research | /videos | PASS (cloud browser) after BUG-05 | GI-*, e2e |
| Video Lab (niche) | /niches/{slug}/videos | PASS (cloud browser) | VL-* (8), BUG-VL (56 loads) |
| Topic Research, gaps, compare | /topics | PASS (cloud browser) after BUG-08 | TP-1, TP-2 |
| Audience Research (owner's own analytics, off by default) | /audience | PASS (page loads; analytics off) | AU-1 |
| Keyword Lists | /keyword-lists | PASS (cloud browser) | SR-1 |
| Keyword markets (international) | /keywords/markets | PASS (cloud browser) | U18 |
| Keyword side-by-side | /keywords/side-by-side | NOT TESTED this audit | none |
| Keyword evidence (owner-recorded) | /keyword-evidence | NOT TESTED this audit | none |
| Saved research, briefs | /saved, /briefs | PASS (page loads) | PG-saved, PG-briefs |
| Creative references | /creative | PASS (page loads) | PG-creative |
| Trends (stored data, no predictions) | /trends | PASS (cloud browser) | TR-1 |
| Reports | /reports | PASS (cloud browser) | RP-1 |
| Research workflow | /research-workflow | PASS (page loads) | PG-research-workflow |
| Suggestions | /suggestions | PASS (page loads) | PG-suggestions |
| Global search | header box | PASS (e2e) | e2e |
| Privacy policy and consent gate | /privacy | PASS (e2e) | e2e "Privacy" |
| Settings | /settings | PASS (page loads) | PG-settings |

## D. AI features

| Feature | Status | Evidence | Note |
|---|---|---|---|
| AI Research Assistant, rules mode (free) | PASS (cloud browser) | AI-1 | No provider call with AI off |
| AI Research Assistant, Claude API mode | PASS (mocked only) | pytest ai_* | No paid call made in this audit. Owner's one live smoke test ($0.014056) was on older code |
| AI cost control: budgets, ledger, tier routing, Opus premium-only and off by default, no automatic fallback | PASS (mocked) | ai_finops.py, pytest | Code check: Opus is reachable only when `ai_allow_premium` is on |
| AI settings page | PASS (page loads) | PG-ai-admin | |

## E. Local ML

| Feature | Status | Note |
|---|---|---|
| Lexical matching (word stems + RapidFuzz), nothing stored | PASS (cloud browser, through OI-* and F11) | semantic.py backend "lexical" |
| Embedding backend | POLICY RESTRICTED | Interface only. No stored embeddings until the derived-metrics question is settled |
| Local LLM (Ollama qwen3:4b) | DEFERRED / off | `YTI_LLM_ENABLED=false`; 33 benchmark trials gave 0 usable outputs (docs/LOCAL_AI_SETUP.md) |

## F. Admin and operations

| Feature | Status | Evidence |
|---|---|---|
| CLI: init-db, serve, backup, restore test, doctor | PASS (mocked) | pytest |
| Host allowlist, cross-origin POST guard | PASS (cloud probe) | SECURITY_AUDIT.md |
| Security headers | PASS (cloud probe) after BUG-11 | curl -I |
| Automation page and schedules | PARTIAL | Task Scheduler not registered (owner's approval) |

## G. Future SaaS (6)

| Feature | Status |
|---|---|
| Tester mode: read-only demo behind a password | PASS (e2e: 5 closed-path steps, "a tester can't save anything") |
| Multi-user accounts, isolated workspaces | DEFERRED (OPEN-03) |
| Public exposure (ngrok) | DEFERRED: owner's decision, not done |
| Hosted deployment | DEFERRED |
| Billing | DEFERRED |
| Video production, templates | DEFERRED (Stage 3) |

## H. Competitor features found later (not in scope; listed for the parity reports only)

From the NexLev and vidIQ tool catalogues (see NEXLEV_PARITY_REPORT.md and VIDIQ_PARITY_REPORT.md):
revenue and RPM estimates, outlier scores, faceless detection, view forecasts, title and thumbnail scoring,
thumbnail generation, transcripts, comment insights, keyword search volume, AI video generation, voiceover,
publishing to social networks, A/B test reads. None of these is in the agreed scope. Most are blocked by policy
for this app (derived metrics, scraping, no permitted data source) or are production features (Stage 3).
