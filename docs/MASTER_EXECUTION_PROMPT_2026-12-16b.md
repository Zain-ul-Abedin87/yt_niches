# Final master execution — complete yt_niches (16 Dec 2026)

The owner sent this prompt on 16 Dec 2026 at 23:32 PKT (message cmsg_017yHkRhU3SMU4NiFTBcRoCUAD9eh3E8jqv7RTwuNJDUQ7). It is kept here in short form, section by section, with every rule and bug report unchanged. It adds to docs/MASTER_EXECUTION_PROMPT_2026-12-16.md and replaces nothing in it.

## 1. Objective
Complete the whole original vision: audit, find what's missing, implement, test, fix, commit, push, and go on to the next task without stopping at milestones or reports.

## 2. Repository
github.com/Zain-ul-Abedin87/yt_niches, branch claude/phase-a. Read the original master prompt, docs, requirements matrix, tracker, acceptance criteria and audits. Keep existing work; no needless rewrites, duplicate features, destructive migrations or architecture changes.

## 3. Independent audit (ChatGPT, commit 61b654f)
533 passed, 0 failed, 3 skipped; 48 dashboard requests passed; migration, backup, restore, export v3 and dry-run import passed; MCP subprocess connection with 39 tools. Negative tests found:
- **Bug A, fabricated evidence:** in services/intelligence.py an opportunity citing a nonexistent reference such as `Q999999` can get `support.label = "supported"` with no audience questions stored. Resolve evidence against stored records (provenance, identity, group, availability, retention); reject or downgrade to an unsupported hypothesis; never call fabricated, expired or unresolved evidence supported; apply on create, update, import and read; keep clearly labelled hypotheses saveable.
- **Bug B, cross-group contamination:** a Technology opportunity can reference a Firearms topic and problem note. Enforce group isolation at service and persistence boundaries for topic IDs, problem-note IDs, evidence references and saved briefs, through dashboard, CLI, MCP and import, with regression tests for each.
- **Bug C, raw figures:** `audience_problem` accepts prohibited raw YouTube figures. Apply the policy and retention checks to every applicable field on create, update and import.
Reproduce each first; new tests must fail on the old code and pass on the fix.

## 4. Fresh full gap audit
Against the original master prompt, from code, routes, services, templates, migrations, models and tests. Classes: complete and tested; implemented not verified; partial; missing; blocked by external authorization; deferred by the owner. Correct wrong percentages; mocked tests are not live validation, manual workflows are not integrations, empty pages are not capabilities.

## 5. Finish all implementable features
A independent niche intelligence (global and sub-niche discovery, emerging channels, small-channel filter, region and language, newly found vs genuinely fast-growing, search history, research without an owned channel); B competitor intelligence (discovery, classification, group isolation, comparisons, history, tags, topics and publishing, coverage and gaps, observations vs hypotheses vs recommendations); C keyword and market (queries, related phrases, long-tail workflow, lists and clusters, country and language comparisons, provenance and dates, YouTube search vs Google Trends vs web demand vs third-party estimates, provider status, authorization and last verification; never invent volume, growth or access; build groundwork without unauthorized calls); D audience (questions, owner-recorded problems, evidence, coverage, unanswered questions, limits, within API and privacy rules); E opportunity engine (12-part records, evidence-backed support, comparison, intent, audience, competitor and owned coverage, gaps, angles, relevance, limits, history, review, approval, supported vs hypothesis); F research expert (niche overview, audience, keyword and market evidence, competitors, problems, opportunities, limits, seven original titles when evidence suffices, hooks, angles, differentiation, structure, next actions; disclose thin evidence; never guarantee views, revenue, virality or monetization); G owned channels (Survival Pulse Zone UC3mTsRpmU2NX3nlN2x1ojSA and The Survival Legacy UCjEnj2fYaflPDtcA5ZY-Rew in Firearms/Survival, FuturesTech UCz_Myes574ihap2wmMDd45Q in Technology, never competitors; analytics workflows, token security, identity, authorization status, errors, Reporting API; OAuth sign-in is the owner's step); H daily automation (collection, group separation, discovery refresh, quota, reports, failed and skipped runs, retries, Task Scheduler preparation, backups and retention, recovery, progress and errors); I dashboard (every page, navigation, buttons, filters, loading, empty and error states, desktop, tablet, mobile, dark mode, no needless redesign); J MCP (every tool, arguments, scoping, write permission, outputs, errors, real subprocess); K database and security (migration, backup and restore, export and import, isolation, ownership, evidence validation, API key and OAuth protection, retention, log redaction, flags, protection against destructive or unauthorized changes).

## 6. Testing
Run everything possible here: full and targeted suites, negative and adversarial, integration, real MCP subprocess, fresh and old-version migrations, backup and recovery, export/import round trip, routes, browser and responsive where a browser exists, Windows CI if a runner can be used, synthetic research workflow. Record exact blockers. Never change assertions, skip genuine failures, fabricate results or weaken security.

## 7. Restrictions
Local LLM deferred and off; derived metrics off until approval; no vidIQ or paid charges without permission; never expose keys, OAuth credentials or private data; no bypass of provider restrictions or YouTube API policy; never reset or overwrite the owner's database or Day 1 live-check records; no automatic external jobs before prerequisites pass; no merge into the default branch without approval.

## 8. Continuous execution
Per milestone: implement, test, fix, commit and push, update tracker, short report, continue. Blocked items are documented and skipped. No confirmation requests for routine in-scope work.

## 9. Done
Final audit with: latest commit and branch, feature inventory, requirement-by-requirement status, fixed bugs, real test results and skip reasons, open defects, external blockers, owner validation steps, usage guide, and separate percentages for (1) implementation, (2) independent automated validation, (3) live Windows and API validation, (4) original business vision. Never 100% while anything mandatory is missing, broken or partial; keep external blockers and owner deferrals apart from unfinished development.
