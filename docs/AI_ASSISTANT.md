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
| `YTI_AI_MODEL` | claude-opus-5-5 | Model name |
| `YTI_AI_EFFORT` | medium | low / medium / high |
| `YTI_AI_MAX_OUTPUT_TOKENS` | 6000 | Largest answer; also sets the worst-case cost check |
| `YTI_AI_TIMEOUT_SECONDS` | 120 | A request is stopped after this |
| `YTI_AI_MAX_RETRIES` | 2 | Retries on rate limits and server errors (done by the SDK) |
| `YTI_AI_DAILY_LIMIT_USD` | 1.00 | Spending limit per day (UTC) |
| `YTI_AI_MONTHLY_LIMIT_USD` | 10.00 | Spending limit per month |
| `YTI_AI_PRICE_INPUT_PER_MTOK` / `..._OUTPUT_...` | 4 / 20 | Dollars per million tokens, for the cost record |
| `YTI_AI_SHARE_YOUTUBE_DATA` | false | Keep false unless YouTube's policies allow sending their data to an AI service |
| `YTI_AI_STATE_DIR` | data/ai | Usage record (`usage.jsonl`) and the pause switch; not in the database, not in Git |

## Spending control

Before each request the app works out the most it could cost (your context plus the full output limit at the
prices above). If that could pass today's or this month's limit, **nothing is sent**. After each request the
real token counts and cost are added to `data/ai/usage.jsonl` (time, model, tokens, dollars, outcome; never
the key or the brief). Errors and refusals are recorded too.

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

## Server-side fallback

Claude requests use the API's server-side fallback (`fallbacks: "default"`), so if the model declines a request
the API can retry it on a fallback model. If it still declines, the rules make the brief.

## What this is not

No search volume, keyword difficulty, growth score, outlier score, view prediction or revenue figure is made
by the rules or asked of Claude. Titles are ideas to rewrite in your own voice. A brief is not saved by this
page; Saved Briefs (made through Claude Code) are a separate, checked workflow.
