# What only you can do

Updated 16 Dec 2026. Claude doesn't do any of these for you. Exact Windows commands, each marked
read-only, writes the database, uses quota, sign-in or automation, are in `WINDOWS_PROCEDURE.md`.
Run them in that order and send the output. Outside approvals: `EXTERNAL_APPROVALS_CHECKLIST.md`.

## On your PC (in order)
1. `git pull origin claude/phase-a`, then the targeted encoding check (seconds, read-only).
2. `.\scripts\validate.ps1` (read-only, full suite) only after step 1 shows 0 failed.
3. `.\scripts\validate.ps1 -SkipTests -Migrate`: backup first, then your database moves to `f1b3d5e7a9c2`.
4. `.\scripts\validate.ps1 -SkipTests -LiveCheck`: Day 2, keeps Day 1. Uses quota.
5. `.\scripts\validate.ps1 -SkipTests -DailyRun`: one manual daily run. Uses quota.
6. Only if step 5 passes: register Task Scheduler with `register_task.ps1`.
7. Look at the pages in your browser; ask Claude in Claude Code for one research workflow.

## Decisions
- `YTI_MCP_ALLOW_WRITES=true` in `.env` if you want Claude to save briefs and propose opportunities.
- `YTI_MCP_SHARE_AUDIENCE_QUESTIONS=true` only if you want comment text sent to Claude.
- vidIQ credits: your yes per request.
- AI Research Assistant with Claude: add `YTI_AI_ASSISTANT_ENABLED=true`, `YTI_AI_PROVIDER=anthropic` and
  `YTI_ANTHROPIC_API_KEY=...` to your own `.env` yourself (never paste the key in a chat), then
  `.venv\Scripts\python -m pip install -r requirements-ai.txt`. Limits default to $1 a day, $10 a month.
  Keep `YTI_AI_SHARE_YOUTUBE_DATA=false`. See `AI_ASSISTANT.md`.
- Claude subscription vs API: a Max plan includes monthly API credits, but you claim them yourself
  (claude.ai Settings > Billing > API credits, linked to a Claude Console organization) and make the API key
  in the Console. The subscription itself is never used by the app.
- Model choice: briefs use Sonnet 5.5 and drop to Haiku 5.5 if the budget is short. Opus 5.5 only with
  `YTI_AI_ALLOW_PREMIUM=true`. See `AI_COST_CONTROL.md`.
- Optional, free: `.venv\Scripts\python scripts\ai_benchmark.py` measures page speed and AI cost estimates
  on a copy of your database (no API call). Run it only after the live check and daily run, and after a pull.

## Outside approvals and sign-ins
| Action | Unblocks |
|---|---|
| Sign in once per owned channel for own analytics (after you switch the flag on) | impressions and CTR |
| Publish `public_site/` from a separate public repository | the Google application |
| Fill the blanks in `GOOGLE_DERIVED_METRICS_APPLICATION.md` and submit it | growth figures |
| Apply for Google Ads API Basic access | Google search volume as data (not YouTube) |
| Apply for the Google Trends API alpha | relative interest as data |
| Merge `claude/phase-a` when you are ready | the default branch |
