# AI cost control and token use

Written 17 Dec 2026 for the owner's "expert-level AI architecture and token optimization" directive. This is a
single-owner app on one Windows PC with SQLite, so the design is file-based and small on purpose: no Redis,
no queue, no vector database, no extra service.

Every number below says what kind it is:

- **Measured**: something that actually ran and was timed or counted.
- **Simulated**: measured, but on the test fixtures (a few fake channels and videos), not on the owner's data.
- **Estimate**: computed from the real prompt text, not from an API answer.
- **Projection**: an estimate multiplied by stated assumptions.

No Anthropic API call has been made for any of this. No percentage saving is claimed, because no "before" bill
exists to compare with.

## 1. Zero-AI paths (deterministic first)

Searches, lists, filters, statistics, topic research, competitor lists, emerging-channel discovery, keyword
evidence, opportunities, reports, saved briefs, MCP tools and data collection never call a model. The only
code that can call Claude is `services/ai_assistant.py` -> `claude_brief`, reached only from the AI Research
Assistant page when every gate is open.

Proof (simulated, `test_ordinary_searches_never_touch_the_ai_module`): 14 ordinary pages are loaded with the
Claude client factory and the model router replaced by tripwires; neither is touched. The benchmark (section 8)
checks the same on a copy of real data.

The rules provider still makes a full brief with seven titles for free whenever Claude is off.

## 2. Model routing (`services/ai_finops.py`)

| Task | Tier | Model (default) | When it changes |
|---|---|---|---|
| `brief` (creator brief, 7 titles) | standard | `claude-sonnet-5-5` | Steps down to economy if the standard worst case doesn't fit the budget left |
| `brief_repair` | standard | `claude-sonnet-5-5` | Same (reserved; not used yet) |
| `brief_deep` | premium | `claude-opus-5-5` | Only with `YTI_AI_ALLOW_PREMIUM=true` and the budget covering the Opus worst case; otherwise steps down |
| economy fallback | economy | `claude-haiku-5-5` | Never chosen first; only a step down |

Rules: a task never steps **up** on its own. Each step down is written on the page ("Model note: …") and in
the usage file (`tier`, `model`). Model names and prices live in config and `ai_finops.PRICES`, not in the
brief code. Sonnet 5.5 and Opus 5.5 requests carry the server-side refusal fallback; Haiku 5.5 has none, so
none is sent.

Before this change the brief used Opus 5.5. Per brief the worst case drops from about $0.12 to about $0.06
(estimate, same 6000-token output cap; Opus $4 / $20, Sonnet $2 / $10 per million tokens).

## 3. Bounded context

The brief's context is only the owner's own words unless `YTI_AI_SHARE_YOUTUBE_DATA=true` (then at most 20 stored
video titles are added). `fit_context` cuts lists in a fixed order (shared videos, audience problems, audience
notes, sub-niches, markets), each by half, until the estimate (characters / 3, an overcount) fits
`YTI_AI_MAX_INPUT_TOKENS` (6000). Owner preferences are cut to 1000 characters. If the topic and group text alone
don't fit, the request is refused before sending. The page lists what was cut.

## 4. Caching

| Level | What | Key | Life |
|---|---|---|---|
| App answer cache | A Claude brief that passed every check | SHA-256 of prompt version, schema hash, model, tier, effort, output cap and the whole context (group, topic, notes, markets, whether YouTube data was shared) | `YTI_AI_CACHE_HOURS` (72 h); expired files are deleted on the next save; **Forget saved AI briefs** removes all |
| Single-flight | The same request already running | Same key | Up to the request timeout; the second request waits for the first answer instead of paying twice |
| Provider prompt cache | Not used | n/a | The fixed prompt (instructions + schema) is under the provider's 512-token minimum, so it can't be cached. Cache read/write tokens are still recorded if the API ever reports them |

A failed or refused brief is never cached. Groups never share a cache entry (the group is in the key; tested).
Briefs made by the rules aren't cached: they're free and fast already.

Batch API (50% off) isn't used: the brief is asked for interactively and the owner waits for it.

## 5. Budgets, reservations, concurrency, breaker

- Each request first **reserves** its worst case (estimated input + full output cap at list price) in
  `data/ai/reservations.json`, under a file lock (`O_CREAT | O_EXCL`, stale after 30 s). The daily and monthly
  limits count spent money **plus** open reservations, so parallel requests can't jointly pass a limit.
  The reservation is replaced by the real cost when the answer comes back, in the same lock. A reservation left
  by a crash stops counting after timeout × (retries + 1) + 60 s.
- `YTI_AI_MAX_CONCURRENT` (1) requests at once; more are refused with a plain message and the rules answer.
- After `YTI_AI_BREAKER_ERRORS` (3) provider errors in a row, Claude stays off for `YTI_AI_BREAKER_MINUTES` (15).
- One structured response per request (JSON schema output), validated, then the brief checks. Retries are the
  SDK's own (`YTI_AI_MAX_RETRIES` = 2, rate limits and server errors only); a bad answer is not retried, the
  rules answer instead.

The usage file records per request: time, task, tier, model, model that served it, input / output / cache-read /
cache-write tokens, cost, the reservation, price version, seconds and outcome (ok, cache hit, refused, cut off,
bad json, error). The page shows this month's totals: requests, reused share, pass rate, cost per brief that
passed, average and slowest-5% time.

## 6. MCP

Every MCP tool answer is measured (bytes and milliseconds, last 500 calls, `mcp_server.size_report()`). An answer
over 120,000 bytes (roughly 30-40K tokens) is refused with a message asking for a smaller limit, an offset or a
narrower filter. List tools were already paged (`limit` max 200, `offset`) and channel lists capped at 200.

Simulated sizes (test fixtures): `list_research_groups` about 3.3 KB; the other no-argument list tools are
smaller. Real sizes: run the benchmark.

## 7. Database performance (simulated)

Counted SQL statements per page on the fixtures, then again after adding 30 more videos: every page ran the
same number of statements both times (dashboard 93, audience 28, emerging 22, competitors 19, groups 15, search
10, topics 9, videos 8, assistant 7, opportunities / keyword evidence / reports 5). So no per-video query loop
was found. The dashboard's 93 statements are a fixed cost that could be batched later; it wasn't changed
because nothing measured on the owner's data says it's slow.

## 8. Benchmark (`scripts/ai_benchmark.py`, free)

Copies the database with SQLite's backup (read-only on the original), works on the copy, makes no YouTube or
Anthropic call, and prints measured timings, MCP answer sizes, the AI estimate and projections.

```
.venv\Scripts\python scripts\ai_benchmark.py
.venv\Scripts\python scripts\ai_benchmark.py --repeats 10 --briefs-per-user 2 --cache-hit-rate 0.3
```

Simulated run (fixtures, 2 repeats, 17 Dec):

| Task | p50 | p95 | AI calls |
|---|---|---|---|
| Channel search (stored data) | 36 ms | 57 ms | 0 |
| Competitor list | 34 ms | 50 ms | 0 |
| Emerging channel discovery | 42 ms | 66 ms | 0 |
| Topic research list | 18 ms | 24 ms | 0 |
| Audience research | 29 ms | 38 ms | 0 |
| Opportunities / strategy | 17 ms | 24 ms | 0 |
| Keyword evidence | 16 ms | 20 ms | 0 |
| Creator brief with 7 titles (rules) | 41 ms | 54 ms | 0 |

Estimate for one Claude brief on the fixture topic: about 1,100 input tokens; output 911 tokens (the brief's
text alone) up to 6,000 (the cap, which also holds the model's thinking, billed as output). Per brief:
Haiku 5.5 $0.0006-$0.0031, Sonnet 5.5 $0.011-$0.062, Opus 5.5 $0.023-$0.124.

Projection, 2 briefs per user per day, 25% reused, 30 days (not a measurement):

| Daily users | Calls / month | Sonnet 5.5 (default) | Haiku 5.5 | Opus 5.5 |
|---|---|---|---|---|
| 10 | 450 | $5-$28 | $0.25-$1.40 | $10-$56 |
| 100 | 4,500 | $51-$280 | $2.55-$14 | $102-$560 |
| 500 | 22,500 | $255-$1,400 | $13-$70 | $509-$2,799 |
| 1,000 | 45,000 | $509-$2,799 | $25-$140 | $1,018-$5,599 |

The app has one owner. These rows only show what more use would cost; serving other users would also need
accounts, hosting and API terms this app doesn't have.

## 9. What is not done, and why

- No paid benchmark: real output size, thinking tokens, pass rate and latency of Claude are unknown until the
  owner turns Claude on and makes briefs. The usage table on the page then shows measured values.
- No provider prompt caching (prompt too short), no Batch API (interactive), no embeddings or local models.
- A claude.ai subscription is not API access and is never used as a runtime. The app uses only an API key the
  owner puts in `.env` (`YTI_ANTHROPIC_API_KEY`).
