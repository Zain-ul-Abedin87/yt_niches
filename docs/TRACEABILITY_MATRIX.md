# Requirement traceability matrix

Final audit, feature matrix, filter audit and UAT setup (17 Dec): `docs/FINAL_RELEASE_REPORT_2026-12-17.md`.

Release candidate: branch `claude/phase-a`. Statuses: **complete** = proven on your PC; **unverified** = built and covered by automated tests (mocked or fake clients) but not yet seen working on your data; **partially complete**; **not implemented**; **externally blocked** = waits on Google, Anthropic or your approval.

Commit = the last commit that changed the main file. Mocked and fake-client tests are listed under automated tests only; they are never live evidence. Live evidence comes only from your PC and names the commit it ran on: evidence from 055fc2a or older is not evidence for the release candidate until you run validation on it.

The complete business vision is not achieved: the app is single-owner, and several core capabilities wait on Google approvals.

| # | Requirement | Status | File | Commit | Automated tests | Integration evidence | Live evidence | Remaining work | External dependency |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Your 3 channels owned, never competitors | complete | `backend/app/services/ownership_fix.py`, `config/channel_profiles.json` | fecdd1d, 2378457 | test_ownership_guard, test_ownership_safety, test_import_ownership | TestClient + CLI tests | acceptance on a copy of your DB (16 Dec) | — | — |
| 2 | Firearms-survival and technology kept apart | unverified | `backend/app/services/groups.py` | cf54bdd | test_groups_phase2, test_audit_findings (Bug B) | MCP client tests per group | none per group yet | look per group on your PC | — |
| 3 | Backup first, migrations, restore test | complete | `backend/app/services/backup.py`, `backend/app/services/restore_test.py` | ac9cd8b, a8fc307 | test_backup, test_backup_auto_prune | validate.ps1 stages | 16 Dec 23:21: backup, migrate to f1b3d5e7a9c2, restore test PASS | — | — |
| 4 | Niche research without an owned channel | unverified | `backend/app/services/research_workflow.py` | db0e47a | test_research_workflow, test_research_workflow_global | MCP get_research_workflow | none | use on real topic | — |
| 5 | Emerging channels by saved searches, filters, 6 categories | unverified | `backend/app/services/discovery.py` | 0861ccc | test_discovery, test_emerging_subniche | MCP list_emerging_channels | Day 1 + Day 2 discovery ran | your look on real discoveries | — |
| 6 | Growth / fast-growing figures | externally blocked | `docs/GOOGLE_DERIVED_METRICS_APPLICATION.md` | f8495ca | refusal tested in test_kept_text_figures | — | — | approval, then build | Google derived-metrics approval |
| 7 | Competitor compare, uploads, notes, tags | unverified | `backend/app/services/compare.py` | a199ba8 | test_master_milestone2, test_intelligence | TestClient pages | none | use on real competitors | — |
| 8 | Keyword workspace and saved lists | unverified | `backend/app/services/research.py` | 22101a6 | test_keyword_dashboard, test_master_milestone1 | MCP keyword list read | none | use on your seeds | — |
| 9 | Keyword search results per market, dated | complete | `backend/app/services/live_check.py`, `backend/app/services/markets.py` | b4fdc6a, a199ba8 | test_live_check, test_markets | — | Day 1 15 Dec, Day 2 17 Dec 11:57 PKT on db0e47a, 24 passed, 46 units | — | — |
| 10 | Search volume, difficulty | externally blocked | `backend/app/services/connectors.py` | db0e47a | test_connectors (off, refuses fake labels) | — | — | connector | Google Ads API Basic access |
| 11 | Trends with evidence | externally blocked | `backend/app/services/connectors.py` | db0e47a | test_connectors | — | manual readings only | connector | Trends API alpha |
| 12 | Provider status page | unverified | `backend/app/services/providers.py` | db0e47a | test_phase_a_tools | TestClient | none | your PC shows real call dates | — |
| 13 | Audience problems and viewer questions | unverified | `backend/app/services/audience.py` | db0e47a | test_unanswered_questions, test_privacy | MCP list_unmatched_audience_questions | none | real comments (switch off by default) | — |
| 14 | Opportunities with evidence and history | unverified | `backend/app/services/intelligence.py` | 22101a6 | test_opportunity_evidence, test_audit_findings (Bug A) | MCP propose_opportunity (writes off by default) | none | use on real evidence | — |
| 15 | Claude MCP research expert, 10-section brief, 7 titles | unverified | `backend/app/mcp_server.py`, `backend/app/services/research_brief.py` | cb0b1d6, a199ba8 | test_mcp_server, test_mcp_tool_coverage, test_brief_promises | in-process MCP client, refused write over real stdio | none | MCP inside Claude on Windows | — |
| 16 | Own analytics via OAuth, DPAPI, off by default | unverified | `backend/app/services/own_analytics` | a199ba8 | test_own_analytics, test_token_protection_windows | fixtures only | none | your sign-in per channel | your Google sign-in |
| 17 | Daily automation with retries | complete | `backend/app/services/automation.py`, `scripts/run_daily.ps1` | cf54bdd, 61b654f | test_daily_groups, test_daily_own_analytics | validate.ps1 -DailyRun | 17 Dec 15:09 PKT on 055fc2a: backup first, run #4 succeeded; retries not exercised | unattended runs | Task Scheduler needs your yes |
| 18 | Daily report with 12 sections | complete | `backend/app/services/reports.py` | cf54bdd | test_research_and_reports | — | report #10 on db0e47a says what changed | your reading of it | — |
| 19 | Task Scheduler registration | externally blocked | `scripts/register_task.ps1` | 7678b74 | — | — | — | register | your yes |
| 20 | Dashboard pages, 15-section menu, onboarding | unverified | `backend/app/templates` | e478c84 | test_redesign, test_onboarding, test_ui | TestClient: every page 200 | 25 pages returned 200 on your PC (16 Dec, older commit) | browser look on the release candidate | — |
| 21 | Functional browser tests | complete (demo data) | `scripts/e2e_browser.py`, `backend/tests/test_browser_optional.py` | 17 Dec release | test_e2e_browser_script (suite in step with the app, read-only DB, no owner settings) | first real Chromium run on owner's PC at dcbeb90: 110 of 115 passed; 5 failures were suite bugs (group-pick race, wrong selector), fixed in c31f6b3; c31f6b3 on owner's PC 17 Dec 18:16: 115 of 115 passed | runs on demo data, not his live data | rerun after UI changes | — |
| 22 | Security: keys hidden, MCP writes off, figures refused | unverified | `backend/app/mcp_server.py`, `backend/app/logging_setup.py` | cb0b1d6, 66aa25e | test_privacy, test_mcp_tool_coverage, test_ai_assistant (key never shown) | stdio write refusal | none | — | — |
| 23 | Google derived-metrics application (never submitted) | externally blocked | `docs/GOOGLE_DERIVED_METRICS_APPLICATION.md` | f8495ca | — | — | — | you fill blanks and submit | Google |
| 24 | Public privacy page | externally blocked | `public_site/index.html` | f8495ca | — | — | — | you publish it | your public repo |
| 25 | Export / import completeness | unverified | `backend/app/services/user_data.py` | 22101a6 | test_user_data, test_user_data_v2 | — | none for v3 | dry-run import on your PC | — |
| 26 | Acceptance scenarios A-H | partially complete | `scripts/acceptance.py` | 61b654f | test_expert_acceptance | — | G PASS on your PC (16 Dec, older commit); rest NOT YET | run on release candidate | — |
| 27 | Windows validation, zero failures | complete | `scripts/validate.ps1`, `scripts/validate.py` | 0294bbe, 055fc2a | test_validate_script, test_windows_paths | — | 055fc2a, 17 Dec: 628 passed, 19 PASS, 0 FAIL; dcbeb90, 17 Dec 16:55: 715 passed, 19 PASS, 0 FAIL | run again on c31f6b3 | — |
| 28 | Database SHA-256 unchanged by read-only validation | complete | `scripts/validate.py` | 055fc2a | test_validate_script | — | 055fc2a and dcbeb90 (061a58320e8650fe): SHA same before and after | run again on c31f6b3 | — |
| 29 | Outside testers (read-only, password) for UAT | unverified | `backend/app/services/tester_access.py`, `docs/TESTER_ACCESS.md` | ddbc939 | test_tester_access | TestClient | not tried through a tunnel | tunnel test | your yes for the tunnel |
| 30 | Multi-user / multi-tenant SaaS | not implemented | — | — | — | — | — | accounts, per-user data, isolation, billing: not designed | hosting, auth, API terms |
| 31 | AI assistant, rules by default, Claude only when enabled | partially complete | `backend/app/services/ai_assistant.py`, `scripts/ai_smoke_test.py` | 21c873b, 4e3fdab | test_ai_assistant, test_ai_routing | fake client; one real brief on your PC 17 Dec (Sonnet 5.5, 918 in / 1222 out, $0.014056) | not yet used from the dashboard on your data | Console usage match; Haiku vs Sonnet benchmark | your yes to spend for the benchmark |
| 32 | AI cache before budget (review 5) | unverified | `backend/app/services/ai_assistant.py` | 21c873b | test_ai_review_fixes: cache_hit_is_reachable, claude_brief_reuses, no_key_still_reuses, turning_ai_off, pausing | fake client | none | live check after you enable Claude | Anthropic API |
| 33 | Single-flight without a race (review 6) | unverified | `backend/app/services/ai_assistant.py` | 21c873b | answer_is_stored_before_the_hold, waiting_request_gets_the_answer | threads + fake client | none | — | — |
| 34 | Fallback inside the reserved worst case (review 7) | unverified | `backend/app/services/ai_finops.py` | 21c873b | worst_case_covers, usage_cost_adds_every_attempt, fallback_response_is_charged | fake client | none | real fallback routing is unpublished; ceiling used | Anthropic |
| 35 | Failures not assumed free (review 8) | unverified | `backend/app/services/ai_finops.py`, `backend/app/services/ai_assistant.py` | 21c873b | timeout_is_charged, server_errors, overloaded_is_retried, retries_stop, bad_request, sdk_retries_are_off | fake client | none | real error billing to confirm in the Console | Anthropic |
| 36 | No hold left when the client fails (review 9) | unverified | `backend/app/services/ai_assistant.py` | 21c873b | client_start_failure_leaves_no_reservation | — | none | — | — |
| 37 | Real token count for the input cap (review 2) | unverified | `backend/app/services/ai_assistant.py` | 21c873b | real_token_count, counted_tokens_set_the_route, count_failure_falls_back, counting_can_be_switched_off | fake counter | none | first real count | Anthropic API |
| 38 | Output limit per task (review 3) | unverified | `backend/app/services/ai_finops.py` | 21c873b | output_limit_is_per_task | fake client | none | — | — |
| 39 | Task-based model routing (review 1) | partially complete | `backend/app/services/ai_finops.py` | 21c873b | task_tier_override_picks_the_model | fake client | none | quality benchmark Haiku vs Sonnet | paid benchmark needs your spending yes |
| 40 | Cache invalidation tested (review 10) | unverified | `backend/app/services/ai_assistant.py` | 21c873b | cache_expires, policy_and_setting_changes, prompt_version_change, context_change, cache_off | fake client | none | — | — |
| 41 | MCP answer budget, paging, fields (review 4) | partially complete | `backend/app/mcp_server.py` | cb0b1d6 | test_mcp_response_budget | in-process MCP client | none | compact evidence references not done; MCP in Claude on Windows | — |
| 42 | Free benchmark on a DB copy | unverified | `scripts/ai_benchmark.py` | e478c84 | test_ai_benchmark | fixture DB | not run on your data | run on your PC | — |
| 43 | Local LLM | not implemented | `backend/app/services/research_brief.py` | a199ba8 | test_benchmark_llm (off) | — | Qwen 0/33 earlier | none (you said don't start) | — |
| 44 | RPM, revenue, demographics of other channels | not implemented | — | — | refusal tested | — | — | refused: no public source | — |

## Counts

- complete: 7
- unverified: 24
- partially complete: 4
- not implemented: 3
- externally blocked: 6
- total: 44

## Multi-user (review section 2)

Not built, on purpose. Every table holds one owner's research, the AI budget and cache in `data/ai` belong to
that one owner, and there are no user accounts. Adding a `tenant_id` column now would need a live migration of
your database and a design for sign-up, per-user isolation, per-user AI budgets, hosting and the YouTube API
terms for serving other people, so it isn't a safe, reversible step to take without your approval.

What exists for user testing is the tester mode (row 29): a password, look-only, admin and API closed, off by
default, never exposing your database path. It is a read-only demo of one owner's data. It is not multi-user and
must not be described as a multi-user SaaS platform. Tester mode refuses to switch on while the dashboard runs
on your own `data/yti.db`; testers only ever see a separate tester database (`docs/TESTER_ACCESS.md`).
