# Implementation roadmap: Phases 2–8

> **History only (superseded 16 Dec 2026).** Current status: `docs/REQUIREMENTS_MATRIX.md`; what's left: `docs/REMAINING_WORK_PLAN.md`.

Status as of 2026-12-14. The product is **not complete** until every acceptance test in §4 passes against real API data.

## 1. Where we are

| Phase | State |
|---|---|
| 0: Audit | Done (`docs/PHASE0_AUDIT.md`) |
| 1: Foundation | Code done. Live validation in progress: day 1 pending, day 2 due after 2026-12-15 06:36 UTC. Windows untested. |
| 2–8 | Not started. Gated on Phase 1 validation (day 1 + day 2) **and** your review of `docs/POLICY_COMPLIANCE.md`. |

## 1a. Decisions of 2026-12-14 that override the phase plans below

- **No LLM output.** Qwen 3 4B is installed but unused (`YTI_LLM_ENABLED=false`).
- **Topic cards are built by code from raw YouTube API data** (`docs/TOPIC_CARDS.md`). Each card's topic is a search query you type yourself. The tool never extracts topics automatically.
- **All derived calculations are off until Google's approval is confirmed:** averages, sums, counts, views per day, ratios, scores, rankings and cross-channel figures. Only raw API figures are shown, subject to the storage rules. Every phase item below that relies on scoring, tiers, clustering, outlier detection, NLP on comments or automatic topic extraction is **on hold** until that approval. It will be rewritten when Stage B is planned.
- **Audience questions** come from the literal "?" filter only, with no NLP or AI.
- **No Phase 2** until Day 1 validation, Day 2 validation and your policy review are complete.

## 2. Hard constraints every phase designs around

API facts below were verified on 2026-12-14 against developers.google.com pages fetched directly.

| Constraint | Fact | Consequence |
|---|---|---|
| Search budget | `search.list`: own bucket, **100 calls/day**, 1 unit each | Every "search YouTube for X" across Modules 02/03/04/05/08 shares ~100 calls. Needs a central scheduler. |
| Cheap expansion | `channels.list`, `videos.list`, `playlistItems.list`: 1 unit from 10,000/day | After a search finds IDs, everything else is cheap. |
| Stats refresh | `videos.batchGetStats`: own bucket, 10,000 calls/day, 50 IDs each, API key OK | Up to 500k video stat refreshes a day without touching the main bucket. |
| Comments | `commentThreads.list`: 1 unit, 1–100 per page | Audience questions for content gaps are affordable. |
| Transcripts | `captions.download` "requires permission to edit the video's captions" | **No competitor transcripts via the API.** Content gaps use titles, descriptions, tags and comments only. Scraping transcripts violates the YouTube ToS. |
| Retention | Non-authorized statistics: max 30 days | Growth windows capped at 30 days unless approved (36 months after approval). |
| Derived metrics | Developer Policies III.E: must not "create new or derived data or metrics" | **All** derived calculations (averages, sums, views per day, ratios, scores, rankings) stay off until approval under III.L is confirmed (decision 2026-12-14). See §3, risk R1. |
| Aggregation | "Do not aggregate API Data" across content owners | Cross-competitor niche rankings need approval. See R1. |
| Keyword volume | No official public source | Keyword scores are our own estimates from observable signals, always labelled as such. |
| Google Trends | Official API is a limited alpha; `pytrends` archived 2025-04-17 | Optional input only if accepted. Never a dependency. |
| RPM | No public per-niche or per-country source | Module 09 outputs sourced tiers, never dollar figures for other creators. |

## 3. Risks, ranked

| # | Risk | Impact | Mitigation | Owner |
|---|---|---|---|---|
| R1 | **Policy.** The current Developer Policies (III.E.4.h, III.E.2, III.L) forbid custom scores, ratios, categorization, cross-channel ranking and financial estimates unless Google approves the client. The Policies Guide still lists simple sums and averages as "acceptable metrics", but the binding Policies text and the derived-metrics page (both re-read 2026-12-14) tie acceptable metrics to the amendment, so **all derived calculations stay off until approval** (decision 2026-12-14). Full clause-by-clause classification in `docs/POLICY_COMPLIANCE.md`. | Without approval, competitor scoring, niche categorization and RPM estimates can't run. Some items are unclear even with approval (III.E.2.b). | Derived metrics sit behind `YTI_DERIVED_METRICS_APPROVED=false`, so Phase 2 can ship the allowed parts first. You decide whether and when to apply through the Audit and Quota Extension Form, and nothing is submitted for you. | **You** |
| R2 | Search budget too small for "discover everything daily" | Shallow discovery | Search scheduler with per-module allocation, rotate topics across days, de-duplicate queries, cache results 7 days, expand via 1-unit calls | Me |
| R3 | Local LLM quality | **Realised.** 4 benchmarks, 33 trials, 0 usable outputs (`docs/LOCAL_AI_SETUP.md`). | **Decision 2026-12-14:** no LLM ideas or titles. Code-built topic cards (`docs/TOPIC_CARDS.md`). Qwen stays installed, unused, `YTI_LLM_ENABLED=false`. | Done |
| R4 | No keyword volume data | Keyword scores could mislead | Estimates from result counts, recency, view distribution and repetition across competitors, labelled as estimates with confidence | Me |
| R5 | RPM tiers can't be fully sourced | Module 09 weakest | Ship it only with a cited source table (publisher, date, URL). Unsourced cells show "no data". | Me + your review |
| R6 | I can't run live API tests myself (key isn't in this session's environment) | Slow validation loop | Either add the key as an env var `YTI_YOUTUBE_API_KEY` on environment **yt_niches** (new sessions pick it up), or keep running `scripts/validate_*.py` in Codespaces | **You** |
| R7 | Windows untested | Scheduler or reporting may break locally | First local run is the Windows test. Every phase adds Windows-specific checks you run. | Both |
| R8 | Ollama can't be tested here (model registry blocked) | AI features validated only on your PC | Stub LLM in CI-style tests; real-model acceptance run on your machine | Both |
| R9 | 30-day window limits trend durability scoring | "Evergreen vs fad" is weak in month 1 | Report durability as "insufficient history" until 30 days; better after approval | Me |

## 4. Phases, dependencies, acceptance tests

Each phase ends with a **live validation gate**: a `scripts/validate_phaseN.py` run against the real API, output reviewed before the next phase starts. Time-based metrics need at least two collection days; trend metrics need at least 7.

### Phase 2: Competitor intelligence (Module 02 + search infrastructure)
Depends on Phase 1 validated. Strongly depends on R1 (apply before go-live).

Build:
- **Search scheduler:** shared 100/day budget, per-module allocation, query de-duplication and a 7-day result cache.
- **Topic extraction:** from my channels' recent titles, descriptions and tags, using TF-IDF n-grams. No LLM yet.
- **Competitor discovery:** search the topics, collect the channels that appear, then score each one. Score inputs are topic overlap, search-appearance frequency and recency. The weights are visible.
- **Tiers:** direct / emerging / small-with-breakout / established leader / adjacent.
- **Approval states:** approve / ignore / track. Approved competitors join the daily collection.
- **Breakout feed:** new uploads from tracked competitors, plus outlier detection.
- **Visibility:** dashboard page, and quota report per module.

Acceptance:
- For each of your 2 channels, at least 10 discovered competitors with evidence: which queries found them, and the overlap terms.
- You manually rate the top 10 as relevant or not. Target: at least 7 rated relevant.
- Search usage at or under the allocation.
- Re-runs reuse cached searches.

### Phase 3: Keywords and content gaps (Modules 05, 06, 07-lite)
Depends on Phase 2: the competitor corpus.

Build:
- **Keyword extraction:** from competitor titles, descriptions and tags.
- **Clustering:** TF-IDF plus agglomerative clustering, using scikit-learn.
- **Keyword fields:** intent classification by rules, and a competition estimate (result density, top-result view distribution, recency).
- **Comment mining:** question extraction from comments on top competitor videos.
- **Content gaps:** demand signals (views, comment questions) without good coverage (few recent or high-performing videos).
- **Title analysis:** length, structure and keyword presence, plus a similarity check.

Acceptance:
- Every keyword shows its evidence and the label "estimate".
- At least 10 gaps per channel, each citing demand evidence and coverage evidence.
- Zero gaps with no demand evidence.

### Phase 4: New channels and niche discovery (Modules 03, 04)
Depends on Phase 2's scheduler and Phase 3's clustering.

Build:
- **Seed rotation:** a broad category list (blueprint §4 categories).
- **Recent searches:** `publishedAfter` filtered searches with `order=viewCount`. The docs warn these give incomplete results, so they're treated as a sample.
- **New-vs-old separation:** channel age (`publishedAt`) kept separate from video age.
- **Breakout criteria:** at least 2 outlier uploads, and growth sustained over at least 3 snapshots.
- **Niche scoring:** the blueprint §6 weights, with transparent sub-scores.
- **Trend labels:** fad / seasonal / evergreen / emerging / saturated.

Acceptance:
- A single viral video never qualifies a channel.
- Every niche shows at least 3 creators and at least 5 recent videos as evidence.
- Fad vs durable shows "insufficient history" before 7 days.

### Phase 5: Countries and languages (Module 08, Module 09)
Depends on Phase 4's niches.

Build:
- **Regional search:** `regionCode` and `relevanceLanguage` searches for US/UK/CA/AU/DE/CH/FR/NL, with EN/DE/FR/NL.
- **Language detection:** offline language ID library for titles.
- **Local competitors:** discovery per market.
- **Localization difficulty:** a checklist.
- **Monetization:** RPM/market tier table, sourced, with confidence. Low-priority markets are deprioritized by config, per blueprint.

Acceptance:
- Each market opportunity lists local competitors and recent videos.
- No market is recommended on views alone.
- Every tier cell cites a source or says "no data".

### Phase 6: Topic cards replace the AI recommendation engine (decision 2026-12-14)
**The plan below this paragraph is superseded and kept only as a record.** No LLM writes ideas, titles, causes, trends or conclusions. The output is a deterministic topic card per search query **that you type yourself** (`docs/TOPIC_CARDS.md`). Building it is "Stage B". It is blocked until Day 1 and Day 2 validation and your policy review are complete, and it needs its own approval.

Superseded plan:
Depends on Phases 2–5 data, and on R3: your approved Ollama config plus benchmark results (`docs/LOCAL_AI_SETUP.md`).

Build:
- **Ollama client:** concurrency 1, 8k context, the model that passed `benchmark_llm.py` (provisionally `qwen3:4b-instruct-2507-q4_K_M`).
- **Prompts:** fed only structured evidence JSON.
- **Output check:** the output must reference evidence IDs. Uncited claims are rejected.
- **Recommendation outputs:** titles (5–10 per idea, with keywords and angle), next-video recommendations, and new-channel recommendations, each with a confidence level.

Acceptance:
- Hallucination test: claims that don't trace to a DB record count as failures; target zero.
- Titles avoid the banned patterns listed in blueprint Module 07.

### Phase 7: Automation and reporting (Module 11)
Depends on all modules.

Build:
- **Daily pipeline:** with per-step checkpoints, so a resumed run skips finished steps.
- **Daily report:** the 10-section report in HTML. PDF via headless Microsoft Edge `--print-to-pdf`, which ships with Windows, so no extra install.
- **CSV exports.**
- **Telegram:** optional.
- **Report archive.**

Acceptance:
- 7 consecutive scheduled runs on your Windows PC.
- A killed mid-run job resumes without repeating finished steps.
- Reports generated each day.

### Phase 8: Hardening
Covers:
- quota audit
- duplicate detection
- LLM hallucination regression tests
- scoring stability, i.e. rank changes from noise alone
- DB size and the SQLite→PostgreSQL decision
- Windows resource usage

## 5. Milestones (realistic)

I can't promise calendar dates: three gates depend on things outside the code (Google's approval timing, your live test runs, elapsed days for snapshots). What can be estimated is **build effort** plus the **minimum calendar wait** each gate imposes.

| Milestone | Build effort | Minimum calendar wait | Blocking dependency |
|---|---|---|---|
| M1: Phase 1 validated | done | day 2 run (2026-12-15) | your day1/day2 runs |
| M2: Competitor discovery live | ~1–2 sessions | 2 collection days | M1; R1 application submitted |
| M3: Keywords and content gaps | ~2 sessions | 2 days | M2 corpus |
| M4: New channels and niches | ~2–3 sessions | **7 days** of snapshots for durability | M2, M3 |
| M5: Countries, languages, RPM tiers | ~2 sessions | 2 days + your review of the source table | M4 |
| M6: Topic cards (Stage B; replaces AI recommendations) | ~2 sessions | 2 collection days + your manual check of 2 real cards | M1 gates, your approval of Stage B, policy decisions in `docs/POLICY_COMPLIANCE.md` |
| M7: Daily automation and reports | ~1–2 sessions | **7 consecutive days** on Windows | M6 |
| M8: Hardening, product complete | ~1–2 sessions | — | M7 |

Earliest honest "complete": about 3–4 weeks of calendar time after M1. That assumes fast live-test turnaround and no blocking surprises from Google's policy review. If Google refuses approval, Modules 02/04/09 must be redesigned or the product limited to personal use. That decision would be yours.

## 6. What I need from you

1. **Now:** paste `day1.json`. Run day 2 after 2026-12-15 06:36 UTC.
2. **Now:** review `docs/POLICY_COMPLIANCE.md` and decide whether to apply (Audit and Quota Extension Form, Analytics & Reporting). The decision and the submission are yours.
3. **Done:** the LLM benchmarks are complete and the LLM is not used (decision 2026-12-14). Nothing more is needed from you here.
4. **Optional, speeds everything up:** put the API key on environment **yt_niches** as variable `YTI_YOUTUBE_API_KEY`, so I can run live validations myself.
