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

## 2. Model routing (`services/ai_finops.py`), revised 17 Dec for the routing directive

Routing is fixed per task in `TASKS`. No model call picks the model.

| Task | Tier | Model (default) | Effort | Size: input / output tokens | When the budget is short |
|---|---|---|---|---|---|
| `brief` (research brief, 7 titles, hooks, thumbnails) | standard | `claude-sonnet-5-5` | medium | advanced: 6000 / 2500 | Nothing is sent; the rules make the brief and the page says why |
| `brief_repair` (reserved, not used yet) | standard | `claude-sonnet-5-5` | medium | standard: 3000 / 1200 | Same |
| `brief_deep` | premium | `claude-opus-5-5` | medium | advanced: 6000 / 2500 | Same. Also refused unless Opus was approved on the AI settings page |
| any task not listed | economy | `claude-haiku-5-5` | low | simple: 1500 / 500 | Same |

Rules:

- Nothing steps **up**. The brief does **not** step down to Haiku when money is short, because that would
  lower the quality of next-level ideas to save cost; a task can be marked `step_down=True`, and none is today.
- Opus 5.5 is only in the premium tier (`TIER_MODELS`), so no setting can put it on another tier. Premium needs
  `YTI_AI_ALLOW_PREMIUM=true` in `.env` (off by default). Since the 17 Dec audit (F3) the AI settings page can only switch Opus off, never on.
- No request asks for a fallback model. Until 17 Dec, Sonnet and Opus requests carried the API's server-side
  refusal fallback, which could re-run a declined request on Claude Opus 5 at $5 / $25. That was an automatic,
  more expensive model, which the directive prohibits, so it was removed. A refusal is recorded and the rules
  make the brief.
- Output limits include thinking tokens (Anthropic bills thinking as output). Every size limit is capped by
  `YTI_AI_MAX_INPUT_TOKENS` / `YTI_AI_MAX_OUTPUT_TOKENS` (6000 / 6000).
- Effort is `low`, `medium` or `high` per tier; `xhigh` and `max` aren't offered.

**Risk to check on the first real briefs:** the free rules brief alone is about 690 to 950 tokens of JSON
(estimate, two demo topics). A Claude brief will be richer and its thinking also counts against the 2500 output
limit, so some briefs may be cut off. A cut-off answer is not used (the rules answer, the page says so) and the
usage file records `cut off`. If that happens often, raise the advanced output limit on the AI settings page,
up to 6000. This is unmeasured until paid calls are approved.

**80% Haiku / 20% Sonnet:** today the only AI feature is the brief, which the owner placed on Sonnet. Titles,
keyword grouping, short summaries and audience grouping are done by the rules for free, not by Haiku. So the
real share is 0% Haiku until a Haiku task exists; the AI settings page shows the measured share from the usage
file and never a target figure.

Worst case held for one brief (about 1100 input tokens, 2500 output): about $0.027 on Sonnet 5.5 (estimate).
Before 17 Dec it was about $0.23, because it covered 6000 output tokens and a second fallback attempt.

## 2a. AI settings page (`/ai-admin`, owner only)

What the page changes is stored in `data/ai/admin.json` (git-ignored, beside the usage file):
tasks on or off, the model per tier (only from the approved list), effort per tier, the six token limits
(capped by the .env ceilings), and daily and monthly budgets **lowered** below the .env values. It can't raise a
budget, pick an unapproved model or pass a ceiling; `effective()` checks every value again when it is read, so
a hand-edited file can't either. Opus needs the typed approval, which is stored with its time. The API key,
turning AI on and the highest budgets stay in `.env`. The page is closed in tester mode (403).

Usage on the page comes from the ledger: cost, calls, reused answers and tokens by model, by task and by user
(always "owner" while the app has one user), the Haiku share, and the last ten requests.

## 2b. First live check (`scripts/ai_smoke_test.py`)

Step 1 is free: Anthropic's Models API is asked whether each configured model exists for the key. Step 2 makes
one paid brief through the app's own path, only with `--paid`, and refuses to start if the largest possible
cost is over `--max-usd` (at most $0.25, the owner's cap).

Result on the owner's PC, 17 Dec 2026 18:38 PKT, commit 4e3fdab, approved by the owner ("Approve $0.25 test"),
Claude enabled only in that PowerShell window (his .env unchanged):

- Step 1: claude-haiku-5-5, claude-sonnet-5-5 and claude-opus-5-5 all available for his key.
- Step 2: one brief on Sonnet 5.5, input 918 tokens, output 1222 tokens (under the 2500 cap, not cut off),
  7 titles, cost $0.014056 by the app's price table (918 x $2 + 1222 x $10 per million), worst-case hold $0.0268.
- Not yet checked: the same figure on the Anthropic Console usage page (the owner's step). One brief on a
  made-up topic is a working-path check, not a quality benchmark; Haiku vs Sonnet quality is still untested.

## 3. Bounded context

The brief's context is only the owner's own words unless `YTI_AI_SHARE_YOUTUBE_DATA=true` (then at most 20 stored
video titles are added). `fit_context` cuts lists in a fixed order (shared videos, audience problems, audience
notes, sub-niches, markets), each by half, until the estimate (characters / 3, an overcount) fits
the task's input limit (advanced: 6000). Just before sending, the app asks Anthropic's token-counting endpoint for the
real count of the system prompt and message (free, with its own rate limit; Anthropic calls the result an
estimate) and adds the schema overhead; if that is over the limit, nothing is sent. If counting fails or
`YTI_AI_COUNT_TOKENS=false`, the character estimate stands in. The usage file records the tokens used for the
check and whether they were counted (`input_counted`). Owner preferences are cut to 1000 characters. If the topic and group text alone
don't fit, the request is refused before sending. The page lists what was cut.

## 4. Caching

| Level | What | Key | Life |
|---|---|---|---|
| App answer cache | A Claude brief that passed every check | SHA-256 of prompt version, schema hash, model, tier, task, effort, output limit, the data-sharing permission and the whole context (group, topic, notes, markets) | `YTI_AI_CACHE_HOURS` (72 h); expired files are deleted on the next save; **Forget saved AI briefs** removes all |
| Single-flight | The same request already running | Same key | Up to the request timeout; the second request waits for the first answer instead of paying twice |
| Provider prompt cache | Not used | n/a | The fixed prompt (instructions + schema) is under the provider's 512-token minimum, so it can't be cached. Cache read/write tokens are still recorded if the API ever reports them |

The cache is looked up **before** the budget, the key and the package are checked (review finding 5): reusing a
stored answer costs nothing, so a used-up budget doesn't hide it. Turning the assistant off, setting the
provider to rules or pausing it does hide it. A stored answer that fails today's checks (for example, a title
now matches a video saved since) is skipped. The answer is stored **before** the running request lets go of
its hold, so a request waiting on it always finds it (finding 6).

A failed or refused brief is never cached. Groups never share a cache entry (the group is in the key; tested).
Briefs made by the rules aren't cached: they're free and fast already.

Batch API (50% off) isn't used: the brief is asked for interactively and the owner waits for it.

## 5. Budgets, reservations, concurrency, breaker

- Each request first **reserves** its worst case: the input tokens plus the task's full output limit at the
  model's list price (one attempt: no fallback model is requested since 17 Dec). It is held in
  `data/ai/reservations.json`, under a file lock (`O_CREAT | O_EXCL`, stale after 30 s). The daily and monthly
  limits count spent money **plus** open reservations, so parallel requests can't jointly pass a limit.
  The reservation is replaced by the real cost when the answer comes back, in the same lock. A reservation left
  by a crash stops counting after (timeout + 10 s) × (retries + 1) + 60 s.
- `YTI_AI_MAX_CONCURRENT` (1) requests at once; more are refused with a plain message and the rules answer.
- After `YTI_AI_BREAKER_ERRORS` (3) provider errors in a row, Claude stays off for `YTI_AI_BREAKER_MINUTES` (15).
- One structured response per request (JSON schema output), validated, then the brief checks.
- Retries are the app's own; the SDK's are off, so every attempt is counted (finding 8). Only 429 and 529
  (refused before running, not billed) are retried, up to `YTI_AI_MAX_RETRIES` (2), waiting 1, 2, ... up to 10 s.
  Other 4xx refusals cost nothing and aren't retried. A timeout, dropped connection or 5xx may have run on
  Anthropic's side, so it is **charged at the reserved worst case** with the note "check the Anthropic Console",
  and not retried. A bad answer is not retried; the rules answer instead.
- The real cost adds up every attempt in `usage.iterations` if the API ever reports more than one. An attempt or served model with no price in the table is costed at the fallback ceiling, never at
  the cheaper requested model.
- The client is made before anything is reserved, so a client that can't start leaves no hold (finding 9).

The usage file records per request: time, task, tier, model, model that served it, input / output / cache-read /
cache-write tokens, cost, the reservation, price version, seconds and outcome (ok, cache hit, refused, cut off,
bad json, error). The page shows this month's totals: requests, reused share, pass rate, cost per brief that
passed, average and slowest-5% time.

## 6. MCP

Every MCP tool answer is measured (bytes and milliseconds, last 500 calls, `mcp_server.size_report()`) against a
budget (finding 4): `YTI_MCP_MAX_RESPONSE_BYTES`, 32,000 by default (very roughly 8-11K tokens), or a per-tool
figure in `YTI_MCP_TOOL_BYTE_LIMITS={"list_tracked_channels": 16000}`, never above the hard cap of 120,000 and
never below 4,000. Paged tools now default to 20 items (was 50) with a maximum of 100 (was 200). A paged answer
over budget is cut to the leading items that fit, with `paging.cut_to_fit` and `paging.next_offset` set and a
line in `limitations`; nothing is reordered. Any other answer over budget is refused with a plain message.
Paged tools also take `fields="title,youtube_channel_id"` to keep only those item fields (an unknown field is a
readable error); the context, paging and limitations are always kept whole.

Not done: compact evidence references (evidence is still returned in full inside items); `fields` and the cut
cover that in practice, but a shorter reference format would need its own design.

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

## 9. Review of 17 Dec: findings and outcome

| # | Finding | Outcome | Tests |
|---|---|---|---|
| 1 | Brief default Sonnet, Haiku only on budget | Confirmed. Kept (no free benchmark); per-task override added | `test_task_tier_override_picks_the_model` |
| 2 | Input cap uses a character estimate | Confirmed. Anthropic's free count used, estimate as fallback | `test_real_token_count_*`, `test_count_failure_*` |
| 3 | One 6000 output limit | Confirmed. Per task, capped by the setting | `test_output_limit_is_per_task_*` |
| 4 | 120 KB MCP cap too big | Confirmed. 32 KB default, per-tool, cut to fit, `fields`, pages of 20 | `test_mcp_response_budget.py` |
| 5 | Cache after budget | Confirmed. Cache first | `test_cache_hit_is_reachable_*`, `test_claude_brief_reuses_*` |
| 6 | Single-flight race | Confirmed. Store before release; last read after the hold ends | `test_answer_is_stored_before_*`, `test_waiting_request_*` |
| 7 | Fallback could exceed the hold | Confirmed. Fixed then; on 17 Dec the fallback itself was removed, so the hold is one attempt | `test_worst_case_is_one_attempt_*`, `test_usage_cost_*`, `test_fallback_response_*` |
| 8 | Failures assumed free | Confirmed. Ambiguous errors at worst case; app-side retries only for 429/529 | `test_timeout_*`, `test_server_errors_*`, `test_overloaded_*` |
| 9 | Hold left when the client fails | Confirmed. Client made first | `test_client_start_failure_*` |
| 10 | Invalidation untested | Tests added: expiry, data sharing, effort, output limit, prompt version, context, off, paused | `test_ai_review_fixes.py` |

All of these use fake clients. None is live evidence that the Anthropic API behaves this way.

## 10. Routing directive of 17 Dec: what was already there, what was added

Already there (e478c84 and 287efbd): tiers and per-task routing, Haiku 5.5 / Sonnet 5.5 / Opus 5.5 prices, Opus
behind `YTI_AI_ALLOW_PREMIUM`, $1 / $10 limits with worst-case holds, one request at a time, 72-hour cache with
single flight, breaker, free token count, usage ledger, pause switch, zero-AI paths, rules fallback, free
benchmark.

Added: no automatic fallback model; no budget step-down for the brief; Opus limited to the premium tier;
effort per tier (Haiku low, Sonnet medium); three size classes with the owner's limits; tasks switchable;
the AI settings page with checked overrides that can only lower budgets; usage by model, task and user with the
Haiku share; the free model check and $0.25-capped smoke test script; tests in `test_ai_routing.py`.

## 11. What is not done, and why

- No paid benchmark: real output size, thinking tokens, pass rate and latency of Claude are unknown until the
  owner turns Claude on and makes briefs. The usage table on the page then shows measured values.
- No provider prompt caching (prompt too short), no Batch API (interactive), no embeddings or local models.
- A claude.ai subscription is not API access and is never used as a runtime. The app uses only an API key the
  owner puts in `.env` (`YTI_ANTHROPIC_API_KEY`).
