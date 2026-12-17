# AI Research Assistant

Dashboard page: **AI Research Assistant** (`/assistant`). Pick a research group and one of its topics, press
**Make the brief**, and you get a creator brief with these sections: topic summary, audience, audience problem,
evidence, what already covers it, angles, seven original titles, a hook for each, thumbnail concepts,
limitations and next actions.

## Two ways a brief is made

| Provider | When | Cost | What leaves your computer |
|---|---|---|---|
| Rules (default) | Always available | Nothing | Nothing |
| Claude (Anthropic API) | Only when every switch below is on | Your Anthropic account, capped by your limits | Your own words only (see "Data sent") |

The page always says which one made the brief. If Claude is off, paused, over a limit, refuses, times out,
returns something that fails the checks, or any other error happens, the rules make the brief instead and the
page says why in one line.

## Turning Claude on (you do this, on your PC)

1. Install the optional package: `.venv\Scripts\python -m pip install -r requirements-ai.txt`
2. Get credentials from the Claude Console (console.anthropic.com, a separate account from claude.ai).
   Create an API key there. **Never paste the key into a chat**, including this one.
   A claude.ai subscription is not an API key and can't run this app. Some plans (for example Max) include
   monthly API credits that you claim on claude.ai under Settings > Billing > API credits by linking a Console
   organization; they then pay for API keys made in that organization. Check that offer's terms yourself.
3. Open your own `.env` in Notepad and add these lines yourself (don't replace the file, only add):
   ```
   YTI_AI_ASSISTANT_ENABLED=true
   YTI_AI_PROVIDER=anthropic
   YTI_ANTHROPIC_API_KEY=<your key>
   YTI_AI_DAILY_LIMIT_USD=1.00
   YTI_AI_MONTHLY_LIMIT_USD=10.00
   ```
4. Restart the app. The page shows "Claude is on" and today's and this month's spend.

To switch off: press **Pause AI** on the page (works at once, nothing else changes), or set
`YTI_AI_ASSISTANT_ENABLED=false` and restart.

## Settings (all in `.env`, all optional)

| Setting | Default | Meaning |
|---|---|---|
| `YTI_AI_ASSISTANT_ENABLED` | false | Master switch for Claude |
| `YTI_AI_PROVIDER` | rules | `anthropic` to use Claude |
| `YTI_ANTHROPIC_API_KEY` | empty | Read on the server only; never shown on a page, in a log or in the usage file |
| `YTI_AI_MODEL_STANDARD` | claude-sonnet-5-5 | Model for the brief (standard tier) |
| `YTI_AI_MODEL_ECONOMY` | claude-haiku-5-5 | Simple tasks (any task not listed); the brief never moves to it to save money |
| `YTI_AI_MODEL_PREMIUM` | claude-opus-5-5 | Used only for premium tasks, and only with the next switch on |
| `YTI_AI_ALLOW_PREMIUM` | false | Allow the premium model at all |
| `YTI_AI_EFFORT_ECONOMY` / `_STANDARD` / `_PREMIUM` | low / medium / medium | Effort per tier: low, medium or high |
| `YTI_AI_SIMPLE_INPUT_TOKENS` / `_OUTPUT_` | 1500 / 500 | Simple tasks |
| `YTI_AI_STANDARD_INPUT_TOKENS` / `_OUTPUT_` | 3000 / 1200 | Standard tasks |
| `YTI_AI_ADVANCED_INPUT_TOKENS` / `_OUTPUT_` | 6000 / 2500 | Advanced research (the brief). Output includes thinking |
| `YTI_AI_MAX_INPUT_TOKENS` / `YTI_AI_MAX_OUTPUT_TOKENS` | 6000 / 6000 | Ceilings no limit or page can pass |
| `YTI_AI_TIMEOUT_SECONDS` | 120 | A request is stopped after this |
| `YTI_AI_MAX_RETRIES` | 2 | Retries on rate limits and server errors (done by the SDK) |
| `YTI_AI_DAILY_LIMIT_USD` | 1.00 | Spending limit per day (UTC) |
| `YTI_AI_MONTHLY_LIMIT_USD` | 10.00 | Spending limit per month |
| `YTI_AI_MAX_CONCURRENT` | 1 | Requests to Claude at the same time; more are refused, the rules answer |
| `YTI_AI_CACHE_HOURS` | 72 | How long a brief that passed the checks is reused for the same context (0 = never) |
| `YTI_AI_BREAKER_ERRORS` / `YTI_AI_BREAKER_MINUTES` | 3 / 15 | After this many provider errors in a row, Claude stays off this many minutes |
| `YTI_AI_SHARE_YOUTUBE_DATA` | false | Keep false unless YouTube's policies allow sending their data to an AI service |
| `YTI_AI_STATE_DIR` | data/ai | Usage record (`usage.jsonl`), reservations, saved briefs (`cache/`) and the pause switch; not in the database, not in Git |

`YTI_AI_EFFORT` was replaced by the per-tier settings on 17 Dec; if it is still in `.env` it is ignored.
Most of these can also be changed (within the same limits) on the **AI settings** page (`/ai-admin`).

`YTI_AI_MODEL` and `YTI_AI_PRICE_INPUT_PER_MTOK` / `..._OUTPUT_...` were removed on 17 Dec 2026. If they are
still in your `.env` they are ignored (nothing breaks). Prices now live in code, in
`backend/app/services/ai_finops.py` (`PRICES`, `PRICING_VERSION`), copied from Anthropic's pricing page.

## Spending control

See `docs/AI_COST_CONTROL.md` for the full design. In short:

- **Which model:** the brief is advanced research and uses Claude Sonnet 5.5. If its worst case doesn't fit the
  budget left, nothing is sent and the rules make the brief; it never moves to Haiku to save money and never
  steps up. Opus 5.5 is used only for the premium task, after your typed approval on the AI settings page.
- **Before sending:** the app works out the most the request could cost (context estimate plus the full output
  limit) and holds that amount as a reservation, so two requests at once can't pass a limit together. If it
  could pass today's or this month's limit, **nothing is sent**.
- **After:** the real token counts (including provider cache reads/writes) and cost replace the reservation in
  `data/ai/usage.jsonl` (time, task, tier, model, tokens, dollars, price version, seconds, outcome; never the key
  or the brief). Errors and refusals are recorded too.
- **Reuse:** a brief that passed the checks is saved for `YTI_AI_CACHE_HOURS` and reused for the same group,
  topic, notes, model, effort and prompt version, at no cost. **Forget saved AI briefs** on the page removes them.
- **Breaker:** after `YTI_AI_BREAKER_ERRORS` provider errors in a row, Claude stays off for
  `YTI_AI_BREAKER_MINUTES`; the rules answer meanwhile.

## Data sent to Claude

With `YTI_AI_SHARE_YOUTUBE_DATA=false` (default) the request holds only what you typed: the topic and its
description, the research group's name and description, niche and sub-niche labels, audience notes and
audience problems you wrote, your target markets, and which kinds of evidence exist (present / none, no
figures). Stored YouTube titles, channel names, numbers and comments are not sent.

The **Evidence** section is always filled by the app from its own records, never by the model, and each item
is labelled: verified fact (your note with a primary source), observed evidence (a stored YouTube record or
what you saw), hypothesis, or suggestion.

## Checks every brief must pass

All sections present; exactly seven distinct titles with one hook each; no promise of views, virality or money
(the same check saved briefs use); no title that copies a stored video title (same words, or 80% of the same
words). A Claude brief that fails is thrown away and the rules make one.

## No fallback model

No request asks the API for a fallback model (removed 17 Dec: it could re-run a declined request on a dearer
model). If Claude declines, the usage file says "refused" and the rules make the brief.

## What this is not

No search volume, keyword difficulty, growth score, outlier score, view prediction or revenue figure is made
by the rules or asked of Claude. Titles are ideas to rewrite in your own voice. A brief is not saved by this
page; Saved Briefs (made through Claude Code) are a separate, checked workflow.
