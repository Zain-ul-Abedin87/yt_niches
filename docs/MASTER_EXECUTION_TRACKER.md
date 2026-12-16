# Master execution tracker

Source: `docs/MASTER_EXECUTION_PROMPT_2026-12-16.md` (your 16 Dec prompt, saved word for word).
Branch `claude/phase-a`. Updated after each milestone. The capability matrix in `REQUIREMENTS_MATRIX.md`
and the owner steps in `REMAINING_WORK_PLAN.md` are kept; this file is the requirement inventory.

## Statuses (from section P0 of the prompt)
- **VERIFIED**: implemented and verified on your Windows PC (your output).
- **BUILT**: implemented, covered by mocked tests in the cloud, not yet run live on your PC.
- **PARTIAL**: some of the requirement exists; what is missing is named.
- **NOT BUILT**: nothing yet.
- **MANUAL**: works when you record the evidence yourself; never labelled automated.
- **EXTERNAL**: blocked by an outside approval (Google, a paid provider).
- **OWNER**: blocked by a step only you can take.
- **DEFERRED**: deliberately not built now (local LLM, by your section 17).

## Scoring method (section E)
Every row below counts once. No weights, no estimates.
- *Built share* = (VERIFIED + BUILT + MANUAL) ÷ (all rows − DEFERRED). PARTIAL counts 0.5.
- *Live share* = VERIFIED ÷ (all rows − DEFERRED − EXTERNAL).
- Adding tests or fixing defects does not change either share; only a row changing status does.
- Final acceptance (section 13) is a separate yes/no per scenario A–H, never a percentage.

## Inventory

| # | Requirement (prompt section) | Implementation | Status | Missing / next |
|---|---|---|---|---|
| 1 | Owned channels fixed: Survival Pulse Zone, The Survival Legacy, FuturesTech; never competitors (P1) | `channel_profiles.json`, ownership lock in `add-channel`, classification refuses owned IDs | VERIFIED | — |
| 2 | Groups separate: firearms-survival vs technology unless you ask (P1) | group isolation in compare, opportunities, keyword lists, briefs, export | BUILT | live check per group |
| 3 | Database, migrations, backup first, restore-test (P1) | `backup`, `restore-test`, migrations to `e7a9c1d3f5b7` | VERIFIED to `c2e4a6b8d0f1` | migrate to `e7a9c1d3f5b7` on your PC |
| 4 | Independent niche research without an owned channel (P2) | `research workflow`, `/research-workflow`, MCP `get_research_workflow` | BUILT | — |
| 5 | Emerging channels found by saved searches with created date, ranges (P2) | discovery + filters (language, created range, subscriber/video ranges) | BUILT | — |
| 6 | Emerging-channel categories: newly discovered, recently created, small, recently active, verified growing, insufficient growth evidence (P2) | filters exist; the six labels are not shown | PARTIAL | label every emerging channel; "verified growing" stays empty without approval |
| 7 | Growth figures / "fast-growing" (P2) | refused by design | EXTERNAL | Google derived-metrics approval |
| 8 | Competitor research per group: compare, uploads, review history (P3) | compare within group, uploads collected | BUILT | — |
| 9 | Competitor notes, tags, profile, history (P3) | channel notes exist; tags and change history missing | PARTIAL | tags, history of classification changes |
| 10 | "Competitor not covering a topic is not proof of demand" (P3) | opportunity support label returns "hypothesis" for coverage-only evidence | BUILT | — |
| 11 | Keyword workspace: seeds, related, long-tail, clusters, intent, saved lists, compare lists (P4) | keyword lists (milestone 1): kinds, cluster, intent, compare, CLI, page, MCP read | BUILT | — |
| 12 | Keyword search results per market, dated (P4) | YouTube search runs per market | VERIFIED (Day 1 only) | Day 2 |
| 13 | Markets US, UK, CA, AU, NZ, IE, DE, AT, CH (P4) | market list | BUILT | — |
| 14 | Search volume, difficulty (P4) | not built; you may record what a tool showed, with source | EXTERNAL | Google Ads API Basic |
| 15 | Trends with evidence (P4) | manual Trends readings with source | MANUAL | Trends API alpha |
| 16 | Provider status: configured, authorized, connected, last verified call, observed/estimated/relative/unavailable (P4) | configured vs working vs authorized | PARTIAL | last verified successful call, data kind label |
| 17 | Audience problems with source links; a question mark is not proof (P5) | owner-recorded problems, Claude can't record | MANUAL | — |
| 18 | Viewer questions from comments (P5) | switch, off by default | BUILT | — |
| 19 | Opportunities with 12 parts (P6) | milestone 1: audience, intent, gap, angle, market relevance, limitations, evidence, brief link | BUILT | — |
| 20 | Opportunity create/compare/save/review/accept/reject/used/history/evidence updates/link to brief (P6) | milestone 1 | BUILT | — |
| 21 | Claude MCP research expert, 10-section brief (P7) | MCP tools + skill, `report_sections` | BUILT | MCP inside Claude on Windows |
| 22 | 7 titles each with hook, angle, problem, audience, evidence, reason, differentiation, structure, limitations; fewer than 7 = incomplete (P7) | milestone 1 adds the detail fields and a missing-detail list | BUILT | — |
| 23 | Saved research: review, approve/reject, mark titles used, feedback, published-video link, export (P7) | milestone 1 per-title review (owner only) + export v3 | BUILT | — |
| 24 | Own analytics via OAuth, DPAPI, off by default (P8) | Reporting API behind flag, DPAPI fail-closed | BUILT | your sign-in per channel |
| 25 | One owner setup guide for the three channels (P8) | `OWN_ANALYTICS_SETUP.md` | PARTIAL | single step list covering all three channels |
| 26 | Daily automation with retries (P9) | `run_daily`, retries 13:30 / 19:00 | BUILT | your manual daily run |
| 27 | Job statuses success / partial / failed / skipped (P9) | success / partial / failed | PARTIAL | "skipped" |
| 28 | Daily report (P9) | run log only | PARTIAL | report page and file |
| 29 | Task Scheduler commands only, never registered by Claude (P9) | `register_task.ps1` | OWNER | after manual daily run passes |
| 30 | Dashboard pages, empty states, help per page (P10) | 25 pages with help | BUILT | browser look on your PC |
| 31 | Functional browser tests (P10) | status-code checks only; no browser in the cloud | PARTIAL | Playwright tests if a browser can run here |
| 32 | Security: no keys/tokens exposed, MCP writes off by default, raw figures refused (P11) | `_writes_allowed`, `raw_figures`, redaction in logs | BUILT | — |
| 33 | Google derived-metrics application prepared, never submitted (P11) | `GOOGLE_DERIVED_METRICS_APPLICATION.md` | OWNER | you fill blanks and submit |
| 34 | Public privacy page (P11) | `public_site/` | OWNER | you publish it |
| 35 | Backup/export/import completeness (P12) | export v3: briefs + title reviews, keyword evidence, opportunities + history, keyword lists | BUILT | dry-run import of v3 on your PC |
| 36 | Acceptance scenarios A–H (P13) | `scripts/acceptance.py` stages | PARTIAL | map stages to A–H |
| 37 | Docs and handover (P14) | this tracker and section 15 files | PARTIAL | user guide per page |
| 38 | Windows validation with zero failures | `validate.ps1` | OWNER | targeted check on fef8e6a, then full run |
| 39 | Local LLM (section 17) | exists, off | DEFERRED | — |
| 40 | RPM, revenue, demographics of other channels | refused, no public source | DEFERRED | — |

## Counts after milestone 1
VERIFIED 3, BUILT 21, MANUAL 2, PARTIAL 10, EXTERNAL 2, OWNER 4 (incl. row 38), DEFERRED 2. Total 40 (rows 1–40; row 12 counted VERIFIED).

- Built share = (3 + 21 + 2 + 10×0.5) ÷ 38 = 31 ÷ 38 = 82%.
- Live share = 3 ÷ 36 = 8%.

These two numbers replace the earlier "technical ~88% / live ~25%" estimates, which used a different, less
strict method. Neither is a promise of when work finishes.
