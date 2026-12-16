# Independent audit findings, 16 Dec 2026

Each finding was reproduced **before** any fix, against commit 6afbfe8, with mocked data (fake YouTube
client, in-memory SQLite). Nothing here was run on the owner's PC or against the live API.
Regression tests: `backend/tests/test_audit_findings.py` (one or more per finding).

| # | Finding | Reproduced? Actual result before the fix | Fix |
|---|---|---|---|
| 1a | Group isolation only in the UI for channel comparison | **Confirmed.** `compare_channels([firearms competitor, technology competitor])` returned 2 columns, no error. The check lived only in `ui.py`. | Check moved into `services/compare.py` (`require_same_research`), so UI, CLI, API and MCP get it. Ungrouped channels still don't block. |
| 1b | Side-by-side searches across groups | **Confirmed.** `compare_queries([firearms search, technology search])` returned 2 columns. | `markets.compare_queries` refuses searches of two different groups (global searches may sit beside one group). |
| 1c | (found during this audit) Market comparison merges one search text across groups | **Confirmed.** "lever action" US in firearms + GB in technology were merged into one comparison. | `compare_markets(..., group=)`; refused when the runs belong to two groups and no group is given. UI, CLI (`--group`), API, MCP pass it. |
| 2 | DPAPI failure fell back to plain text | **Confirmed.** With protect raising OSError, `save()` returned `file-permissions` and wrote `{"protection": "none", "token": {...}}` with the refresh token readable. | `TokenProtectionError`; nothing is written. On Windows a plain-text token is refused even without DPAPI. A new grant that can't be stored is revoked. A refreshed token that can't be stored is not written (old one kept). |
| 3 | Provider status reported config flags as "connected" | **Confirmed.** Own analytics flag on with 0 authorizations → `connected`. Data API with a key that was never used → `connected`. | `providers_status(settings, session)` reports `enabled`, `configured`, `authorized_channels` (authorized and re-verified within 30 days), `last_verified`, `last_successful_call` (newest non-failed job that spent quota) and `access` = not_configured / configured_not_verified / working / off_by_flag / enabled_not_authorized / authorized_partly / authorized. |
| 4 | Evidence IDs silently changed between reading and saving | **Confirmed.** V1 was video NNNNNNNNNN1 when read; after a new search run V1 was XXXXXXXXXX1. The save was accepted and stored V1 → watch?v=XXXXXXXXXX1. | Brief returns `evidence_keys` and `evidence_fingerprint`; `save_brief` needs the fingerprint and refuses a changed brief. Each saved evidence item keeps its `key`. |
| 5a | Unsupported evidence accepted | **Confirmed.** Seven titles citing only S1 (a saved search's definition) were saved. | Each title must cite at least one V, P, C, Q, G or A item. |
| 5b | Stale evidence | **Confirmed** (by code reading and test): no age check existed. | Cited YouTube data older than 30 days is refused; older than 7 days is saved with a warning. |
| 5c | Irrelevant evidence | **Confirmed**: a kayak title citing a lever-action video was accepted silently. | Saved with a warning (no shared words). A word check can't judge relevance, so it warns and doesn't refuse. |
| 5d | Fewer than seven titles impossible | **Confirmed**: always refused, so weak evidence forced padding. | 1 to 6 titles allowed with `insufficient_evidence_reason`; brief marked `complete: false`; acceptance stage 7 counts only complete briefs. |
| 6a | Saved briefs could carry API figures past 30 days | **Confirmed.** "40 views … 1,230 subscribers" in a report was stored. | Reports, titles, hooks and angles quoting view, subscriber, like or comment figures are refused. |
| 6b | Retention ignored saved briefs | **Confirmed.** `enforce_retention` on a 40-day-old brief returned no brief key; evidence `collected_at` stayed. | After 30 days the cited evidence keeps only ID, section and public link and the brief is marked `expired` (`saved_brief_evidence_expired` count). The owner's report and titles stay. |

What is still not proven: none of this ran on Windows or against the live API. DPAPI itself (the real
CryptProtectData call) can only be exercised on the owner's PC; the tests inject a failing protector.
