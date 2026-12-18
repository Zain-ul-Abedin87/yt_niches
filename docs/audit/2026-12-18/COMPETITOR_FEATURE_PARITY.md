# Competitor feature parity summary, 18 Dec 2026

Details: UTUBERADAR_PARITY_REPORT.md, NEXLEV_PARITY_REPORT.md, VIDIQ_PARITY_REPORT.md. Row-level data:
MASTER_FEATURE_COMPARISON.csv.

## Evidence quality, by competitor

| Competitor | Website read this audit? | What the comparison rests on | Tested by calling it? |
|---|---|---|---|
| UTubeRadar | No (blocked here) | Repo reads of 17 and 18 Dec 2026 (6 public pages) | No (no API) |
| NexLev | No (blocked here) | Vendor's MCP tool catalogue (names and descriptions) | No (account and credits needed) |
| vidIQ | No (blocked here) | Vendor's MCP tool catalogue | No (account and credits needed) |

Paywalled competitor features are marked "externally unverified". None of their figures (database size, revenue,
volume, forecasts) were checked.

## Scores (our side checked in a cloud browser; nothing live on the owner's data)

| Comparison | Scope | Numerator | Denominator | Weighted result |
|---|---|---|---|---|
| UTubeRadar | 23 original items, PARTIAL at half | 18 | 23 | 78% |
| UTubeRadar | in scope (without 1 policy, 1 deferred) | 18 | 21 | 86% |
| NexLev | 9 original items | 6 | 9 | 67% |
| NexLev | in scope (without 3 policy) | 6 | 6 | 100% |
| vidIQ | 24 catalogue groups | 8.5 | 24 | 35% |
| vidIQ | research only, without 4 policy | 8 | 13 | 62% |
| Any of the above, live on owner's data at this commit | all | 0 | 56 | 0% |

## What the gaps are made of

| Kind of gap | Examples | Can we close it? |
|---|---|---|
| Policy (YouTube derived metrics, no invented figures) | breakout, outlier score, RPM, revenue, view forecast, faceless label, search volume | Only with Google's derived-metrics approval or Keyword Planner access. Never by estimating |
| Not built, permitted | comments insights, Shorts vs long split, sponsor detection, Video Lab country filter | Yes, ordinary work |
| Production (Stage 3) | templates, thumbnails, voiceover, video generation, publishing | Deferred by the owner |
| Data scale | NexLev's "50,000+ channel" database (unverified) vs our own saved searches | Not without large quota spend; and copying a competitor's database is excluded |

The honest position for a private beta: parity is good on **research evidence and filters**. It's weak on the
**numbers creators are used to seeing** (volume, revenue, outlier scores), on purpose. Testers need to be told that
up front, or the first feedback will be "where's the search volume?".
