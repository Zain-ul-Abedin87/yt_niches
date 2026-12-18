# Security audit, 18 Dec 2026

Scope: the dashboard as it runs today (one owner, localhost, optional read-only tester mode through a tunnel the
owner opens himself). Probes were run with curl against two servers in the cloud container: the owner server on
port 8000 (live-shaped DB) and a tester-mode server on port 8001 (its own copy of the DB, password and tester host
set). No real credentials, no real database and no public exposure were involved.

## Results

| # | Check | How | Result |
|---|---|---|---|
| S1 | Cross-site POST (another site submits a form to the dashboard) | POST with a foreign `Origin` | 403. PASS |
| S2 | POST from a script without Origin (CLI, curl) | POST, no Origin | Allowed by design (303). Acceptable on localhost only |
| S3 | DNS rebinding / wrong Host | `Host: evil.example` | 400. PASS |
| S4 | Request through a proxy with tester mode off | `X-Forwarded-For` set | 403 "testing from outside is off". PASS |
| S5 | Reflected XSS in search box | `q=<script>…` | Escaped in the page. PASS |
| S6 | Clickjacking, MIME sniffing, referrer leaks | `curl -I` | Before: no headers. **Fixed (BUG-11)**: X-Frame-Options DENY, X-Content-Type-Options nosniff, Referrer-Policy same-origin |
| S7 | Tester without password / wrong password | tester host | 401 both. PASS |
| S8 | Tester closed pages | /api/channels, /docs, /settings, /automation, /ai-admin, /my-channels/private | 403 on all six. PASS |
| S9 | Tester tries to change anything | POST /ui/queries | 403. PASS (e2e: "a tester can't save anything") |
| S10 | DB file path shown to testers | page footer | Not shown. PASS |
| S11 | Owner reached through the tunnel | localhost + X-Forwarded-For | Treated as tester (401). PASS |
| S12 | Password guessing | 11 wrong tries | 429 after 10, the right password also waits. PASS |
| S13 | Lockout bypass with a new X-Forwarded-For per guess | 12 wrong tries, rotating first entry | Before: never locked out. **Fixed (BUG-13)**: keyed on the proxy's own (last) entry; now 429 after 10 |
| S14 | Tester mode on the owner's own DB | docs/TESTER_ACCESS.md, `personal_database()` | Refuses to switch on for `data/yti.db` (covered by pytest) |
| S15 | Secrets in git | `git ls-files`, .gitignore | `.env`, `data/`, `*.db` ignored; no key or DB tracked. PASS |
| S16 | OAuth token storage (own analytics) | code + Windows token tests | Token store with file protection; tests pass (mocked). Not checked on Windows |
| S17 | API keys shown in pages or logs | Server started with fake YouTube and Anthropic keys; 9 pages (/, /settings, /ai-admin, /start, /quota, /automation, /api/channels, /docs, /openapi.json) and the server log searched | Fake key text found 0 times. PASS |
| S18 | Owner's API and docs | /api, /docs on localhost | Open to the local owner by design; closed to testers |

## Remaining risks (not fixed)

| Risk | Severity | Note |
|---|---|---|
| No login for the owner. Anyone who can reach localhost:8000 on his PC is the owner | Low on a single-user laptop | Never bind to 0.0.0.0. The CLI binds to 127.0.0.1 |
| One shared tester password, sent by message | Medium once a tunnel is open | Rotate it after each test round; close ngrok after each session (docs already say so) |
| Whether ngrok appends or replaces X-Forwarded-For was **not verified** (ngrok.com is blocked here) | Low | Either way, the last entry is the proxy's own, so BUG-13's fix holds for one proxy. Two proxies in a row would need a trusted-proxy count |
| No CSP header | Low | The pages use inline scripts, so a CSP needs nonces. Not worth it before a multi-user build |
| Session-less privacy consent per tester (cookie) | Low | By design |

## Verdict

For a **private, read-only, owner-hosted** beta, nothing open blocks release. Don't open the tunnel for longer than
a test session, and never point tester mode at a copy of `data\yti.db`. Copies still hold his research. The docs
already require a separate file.
