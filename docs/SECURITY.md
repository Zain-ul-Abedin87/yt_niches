# Security

- **Local only.** The dashboard listens on 127.0.0.1. Requests whose Host isn't in
  `YTI_ALLOWED_HOSTS` (default 127.0.0.1, localhost, [::1]) are refused, so a web page that
  points its own name at your PC can't talk to the app.
- **Keys stay in .env.** `.env` is not in git. The API key is never printed (`repr=False`).
  `doctor`, `db-info` and `validate.ps1` output is meant to be pasted and holds no key;
  validate.py also redacts the key and tokens in its logs.
- **OAuth tokens (own analytics)** are stored with Windows DPAPI. If DPAPI isn't available the
  app refuses (TokenProtectionError). There is no plain-text fallback.
- **Ownership.** Your three channels are owned and are never stored as competitors.
  `add-channel` refuses a channel that `config\channel_profiles.json` doesn't list as owned.
  Tags can't be put on an owned channel.
- **Group isolation.** Firearms-survival and technology never share competitors, gaps,
  comparisons or reports unless you ask for a cross-niche analysis.
- **MCP.** Claude can read but not write unless `YTI_MCP_ALLOW_WRITES=true`. Comment text is
  not shared over MCP unless `YTI_MCP_SHARE_AUDIENCE_QUESTIONS=true`. Claude can't record
  audience problems, approve opportunities or mark a title factually verified.
- **Flags that stay off:** derived metrics, own analytics, local AI. See
  EXTERNAL_APPROVALS_CHECKLIST.md.
- **Nothing is submitted for you.** No application, form, publication or scheduled task is made
  by Claude.
