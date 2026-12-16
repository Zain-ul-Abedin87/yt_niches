# yt_niches: remaining work plan (16 Dec 2026)

Checked on 16 Dec 2026 against the remote repository. Mocked tests are not Windows, browser or live API validation.

## 1. Repository state
| Branch | Head | Note |
|---|---|---|
| claude/kind-fermi-mkyyf2 | 72a6a44 (14 Dec) | default branch, nothing merged into it |
| claude/user-data-export | e525468 (16 Dec) | Phase 2.1 |
| claude/phase3-ui | 8100154 (16 Dec) | Phase 3 UI |
| claude/phase-a | this plan's commit (after ac9cd8b) | Phase A + fixes + Phase E report format; all work goes here |

No merges. Policy flags: `derived_metrics_approved=false`, `llm_enabled=false`, own analytics off by default.

## 2. Remaining requirements by phase
**Phase B (your PC):** pytest rerun on ac9cd8b+; Day 2 live check; manual daily run; backup clean-up in a real run; ownership refusal; group separation, compare, emerging, audience questions, markets in the browser; responsive check; MCP in Claude; Task Scheduler (after the manual run passes); own analytics authorization and first Reporting API report.

**Phase C (research intelligence):** already built: emerging discovery with your own filters (created date, subscriber range, video-count range, hidden counts, region, group), 6 English + 3 German markets side by side, competitor linking per group, compare, audience questions, content-gap word match, upload calendar, topics and pins. Missing:
- Google Trends: official Trends API is an **alpha with an application form** (Google, July 2025). Not connected. Needs your application. Unofficial scrapers are not used.
- Keyword volume: Google Ads Keyword Planner via the Google Ads API needs **Basic access or higher**, applied for on the Google Ads API Overview page in Google Cloud (API Center developer tokens were sunset on 9 Sep 2026) (Explorer access refuses planning services; Basic needs brand verification). Not connected.
- vidIQ: paid credits, waits on your yes.
- Growth vs newly discovered: the code already keeps them apart; real "fast-growing" figures need Google's derived-metrics approval (Phase D).

**Phase D (Google approval):** application pack written (GOOGLE_DERIVED_METRICS_APPLICATION.md). Still needed from you: public URL for the privacy page, screenshots from your dashboard, Cloud project number, the OAuth answer, and the submission itself (never done for you). Privacy page now describes the off-by-default own-analytics OAuth accurately.

**Phase E (AI research expert):** `get_research_brief` now also returns `report_sections` (the 10-part report you asked for), `evidence_inventory` (counts of what was looked at) and `missing_evidence` (research still needed). The skill writes the 10-section report with 7 titles, each with hook and angle and evidence IDs, and must call evidence weak when it is. Not validated with real data yet. Local LLM stays off.

## 3. Can be done now (no PC, no approval)
- More MCP tools per owned channel (which stored topics fit which channel, from the group only).
- Trends/Keyword Planner connectors built behind off flags, with mocked tests, ready for when access is granted.
- Acceptance test scripts (section 7) as checklists.

## 4. Needs your PC
All of Phase B, plus the own-analytics sign-in for each of the 3 channels (separate Google accounts / Brand Accounts each sign in once).

## 5. Needs Google or other external access
Derived-metrics approval; Trends API alpha acceptance; Google Ads API Basic access; a public host for the privacy page; vidIQ credits (your call).

## 6. Dependencies
pytest on PC → Day 2 → manual daily run → Task Scheduler. Live data (Day 2 + a few daily runs) → meaningful research briefs → Phase E validation. Privacy URL + screenshots → Google application → derived metrics/growth. Own-analytics sign-in → Reporting API job → impressions/CTR ~48 h later.

## 7. Acceptance plan (each needs real output, not mocked tests)
| Area | Pass means |
|---|---|
| Niche discovery | a search you typed finds channels you didn't know, stored with date and source |
| Small-channel discovery | Emerging filters by created date and subscriber range return real channels |
| Competitor research | compare page shows group competitors only; owned channels never listed as competitors |
| Keyword/market | same search in US/GB/CA/AU/NZ/IE shows per-market results; no volume shown |
| Audience problems | questions collected from real videos, no author names |
| Content gaps | gap check names searches with no upload of yours |
| Recommendations | Claude brief cites real evidence IDs with URLs and dates, says when evidence is weak |
| Daily automation | scheduled run recorded that you didn't start |
| Historical data | data older than 30 days removed from DB and backups; your own data kept |
| Dashboard | every page loads on desktop and narrow window |
| MCP | Claude lists groups and returns a brief for one group only |
| Backup/recovery | backup + restore-test PASS |
| Security/policy | key never in logs/summary; flags false; ownership lock refuses other channels |

## 8. Priority
1. Phase B stage 1–3 on your PC (unblocks everything live).
2. A real research brief + 7 titles from live data, reviewed by you (validates Phase E).
3. Own analytics sign-in for the 3 channels.
4. Privacy page hosting + screenshots → you decide on submitting the Google application.
5. Apply for Trends API alpha and decide on Google Ads API Basic access; connectors are built after access exists.
