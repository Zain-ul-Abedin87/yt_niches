# External approvals checklist

These steps need your own accounts, signature or decision. Claude prepares the papers but
submits, signs and publishes none of them. Each flag named here stays off until the approval
is received **and** you check it yourself.

| # | What | Who decides | What's ready in the repo | Flag that stays off until then |
|---|------|-------------|--------------------------|--------------------------------|
| 1 | Publish the privacy page at a public address | You (a separate public GitHub repo with Pages) | `public_site/`, `docs/PUBLISHING_PRIVACY_PAGE.md` | none, but items 2-5 need the address |
| 2 | OAuth consent screen (own analytics) | You in Google Cloud Console | `docs/OWN_ANALYTICS_SETUP.md` stage 2 | `YTI_OWN_ANALYTICS_ENABLED=false` |
| 3 | Google derived-metrics approval (growth, differences) | Google, after your application | `docs/GOOGLE_DERIVED_METRICS_APPLICATION.md` (blanks marked) | `YTI_DERIVED_METRICS_APPROVED=false` |
| 4 | Google Trends API (alpha) access | Google, after your application form | `docs/RESEARCH_PROVIDERS.md` | no Trends provider is built; Trends evidence is typed by you |
| 5 | Google Ads API developer token at Basic access (Keyword Planner) | Google Ads, after brand verification | `docs/RESEARCH_PROVIDERS.md` | no Keyword Planner provider is built; Explorer access refuses planning |
| 6 | MCP writes (Claude saving briefs and opportunities) | You | `docs/MCP_SETUP.md` | `YTI_MCP_ALLOW_WRITES=false` |
| 7 | Comment text over MCP | You | `docs/MCP_SETUP.md` | `YTI_MCP_SHARE_AUDIENCE_QUESTIONS=false` |
| 8 | Task Scheduler | You, after a passing manual daily run | `docs/DAILY_AUTOMATION_GUIDE.md`, `scripts/register_task.ps1` | not registered |
| 9 | Local AI | You, after a model passes benchmarks on your PC | `docs/LOCAL_AI_SETUP.md` (history) | `YTI_LLM_ENABLED=false`; no local AI work in this phase |

## How to check an approval yourself

- Items 2-5: the approval is an email or a console status from Google. A forwarded message or a
  page that only says "approved" is not enough. Open the console yourself.
- After an approval, change one flag in `.env` by adding one line. Don't replace the file.
- Run `.venv\Scripts\python -m backend.app.cli doctor` and `providers` afterwards. Both are read-only.
