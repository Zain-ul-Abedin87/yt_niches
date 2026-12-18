# Phase 2: faceless-first creator intelligence (19 Dec 2026)

Branch `claude/magical-ritchie-t8iy3l`, on top of the Phase 1 commit `33ac5f4`. The Phase 2 commit is named in
the tracker.

## What already existed (not rebuilt)

- One-input research for a channel, handle, video, title, keyword or niche, with research groups kept apart.
- Explore Niches, the user's own niche library, keyword evidence and Video Lab (24h to 30d).
- Next-Level Ideas evidence packs: facts and rule suggestions, a format preference (Faceless default) and format filters.
- The rules creator brief and the Claude brief, with budget, cache and ledger.

## What Phase 2 added

| Area | Change |
|---|---|
| Creator profile | New page `/profile`. Fields: channel, niche, sub-niches, format, audience, language, country, style, objectives, competitors. Stored per research group, so switching groups never mixes profiles. A typed channel is "declared" only: it never grants private analytics. In tester copies the default format is "All formats"; Faceless is the owner's default. |
| Recent windows | 1h, 6h, 12h and 48h added to Video Lab and the niche video tables (24h, 7d, 14d, 30d and custom were already there). Each row now shows how long after publishing its counts were collected. The page says counts are "what YouTube reported when collected, not today". |
| AI Next-Level Ideas | New `services/next_ideas.py`. Claude Sonnet writes the creative layer for the first 3 evidence packs: 3–5 titles, hook, thumbnail concept, structure, production for the creator's format, viewer, why it could work (citing evidence ids), difference from the references, phrases to test, limitations and next action. Together with the app's facts (topic, niche/sub-niche, fit, evidence, references, overlap) that covers all 14 elements. One button press, with the worst-case cost shown first. Same budget, reservation, cache and ledger as the brief. Never routed to Opus or down to Haiku; refused for testers. |
| Answer checks | An answer is refused (never shown or cached) if it contains any of these: an evidence id that wasn't sent, a link or video URL, a promise of views or money, a figure for views, searches, CPC, RPM or $, a title close to a stored or reference title, the wrong idea order, or fewer than 3 or more than 5 titles. |
| AI plumbing | `ai_assistant` now takes a per-task spec (prompt, schema, version), so any task reuses the same safeguards. The ideas task gets a 4,500-token output floor, still under the 6,000-token hard cap (see "Found by live testing"). |
| Unfamiliar inputs | A stored channel with no uploads now says so and explains the next step. Unknown handles still offer a costed lookup and fetch nothing on their own. |

## Found by live testing (fixed)

1. **Cross-group leak.** Channels found by searches filed under no group appeared in every group's research. "budget phone" in Technology returned "Personal finance" and "Budget travel" ideas because of the single shared word "budget". Inside a group, an unclaimed channel now counts only on a close match (more than one shared word), and the page says how many were left out and why. Group-less saved searches follow the same rule.
2. **Spanish function words** ("el", "la", "de", "los" …) counted as meaningful words, so they could form junk phrases. They are now stopwords. Ambiguous ones ("sin", "son", "con", "más") are left out on purpose.
3. **Output limit.** At the shared 2,500-token output limit, 2 of 7 live idea calls were cut off and still billed ($0.06). Ideas now get a 4,500-token floor. Both reruns completed.

## Live API use (authorized amounts)

**YouTube** (`youtube_quota_ledger.json`). Run on the isolated copy `data/phase2_live.db`; your `yti.db` was not touched.
- 5 of the 10 authorized searches: history documentary, budget travel, personal finance, Spanish ancient history, new creator.
- 10 default units for detail reads, plus 1 unit for an `@kingsandgenerals` lookup.
- Total: 5 search units and 11 default units. 5 authorized searches are left unused.

**Claude** (`data/ai/usage.jsonl`, the app's own ledger, so it counts toward your limits):

| # | Scenario | Result | In / out tokens | Cost | Seconds |
|---|---|---|---|---|---|
| 1 | Tech, "budget phone", Technology group | 3 ideas | 2,394 / 2,220 | $0.0270 | 19.6 |
| 2 | Survival, "survival knife", Firearms group | 2 ideas (only 2 packs) | 2,359 / 1,666 | $0.0214 | 14.0 |
| 3 | Faceless history documentary | cut off at 2,500 | 2,510 / 2,500 | $0.0300 | 20.8 |
| 4 | Travel, "budget travel europe", mixed format | 3 ideas | 2,312 / 2,156 | $0.0262 | 18.5 |
| 5 | Business/education, personal finance | 3 ideas | 2,474 / 2,307 | $0.0280 | 18.0 |
| 6 | New channel with no uploads | 3 ideas | 2,600 / 2,168 | $0.0269 | 18.4 |
| 7 | Spanish-language profile, history | cut off at 2,500 | 2,481 / 2,500 | $0.0300 | 19.3 |
| 8 | History, rerun with the floor | 3 ideas | 2,488 / 2,377 | $0.0287 | 20.1 |
| 9 | Spanish profile, rerun with the floor | 3 ideas in Spanish | 2,459 / 2,943 | $0.0343 | 22.4 |
| 10 | Browser button press, travel, all research | 3 ideas | 2,402 / 2,441 | $0.0292 | 19.7 |
| 11 | Same press again | cache hit | 0 / 0 | $0.0000 | – |

- **Total:** $0.2818 for 10 billed calls, of the $5 authorized. All Sonnet (`claude-sonnet-5-5`, verified against the official model page); no Haiku or Opus.
- Effective limits: $5.00 a day, $20.00 a month. This month's total including the earlier brief: $0.296.
- Raw outputs are in `claude_outputs/<scenario>.json`. Each file holds what was sent, the app's facts, the rule suggestions and Claude's ideas side by side. The creator profiles are synthetic test personas, labelled `profile_synthetic`.

## AI quality: Claude mode vs rules mode (read by hand, all 7 scenarios)

| Criterion | Rules (free) | Claude Sonnet |
|---|---|---|
| Relevance to the profile | Phrase-driven; ignores audience and objectives | Uses audience and objectives, e.g. "first job" money, "students buying a first phone" |
| Originality of titles | Template patterns | Distinct and specific; none matched a stored or reference title (checked) |
| Grounding | Facts only | Cites only real evidence ids; every "why" ties to a stored count |
| Invented facts | None | None found. Assumptions start with "guess:"; unclear facts are flagged ("what 'class 9' refers to … the facts do not say") |
| Honesty about demand | Fixed limitation lines | Every idea says demand is unknown and evidence is thin where it is |
| Faceless production | Generic steps | Concrete steps (voice-over, licensed or own b-roll, archive maps, captions); stresses legal footage |
| Language | English only | Spanish titles, hooks and production steps when the profile says Spanish |
| Weak spots | Weak packs ("Smart idea", "Using ai", "Class 9") pass through | Claude writes around weak packs instead of rejecting them. Two ideas in the new-channel set overlap, and Claude said so in limitations. |

**Verdict:** Claude is clearly better for titles, hooks, structure and production; the rules stay as the free baseline.
The main remaining weakness is upstream: some rule packs come from generic shared phrases, so pack quality limits idea quality.

## Scenario coverage

- Tech, survival, faceless history, travel, business/education and a new channel: covered live.
- Non-English: the Spanish search found 25 videos but no two-word phrase shared by 2 channels. The app honestly says "No idea can be built". A Spanish profile on the history packs produced Spanish output.
- Unfamiliar handle: looked up live (1 unit). The channel was stored as unclassified and not owned. Unknown channels stay Unknown.
- Missing metadata: the looked-up channel declares a country, but many stored channels don't. The country filter keeps those as "unknown" (existing behaviour).
- Insufficient evidence: "underwater basket weaving" gives an honest empty state, and no AI button is offered.
- Multiple channels and groups: the Technology profile and Firearms profile are kept apart, checked in the browser.

## Verification

- **Visible-browser acceptance** (`scripts/phase2_browser.py --headed`, server 8015 on `data/phase2_browser.db`): **22 PASS, 0 FAIL**. Covers:
  - profile save, isolation and length limit;
  - short windows; invalid window; collected-age column;
  - no leak and leak note; ideas facts; worst-case cost shown;
  - live Claude press and labelled AI block; Back and Forward after POST; empty-input POST;
  - thin evidence; channel with no uploads; unknown handle; Spanish input;
  - 390 px phone width (no sideways scroll); 0 console errors; no 5xx.
  - Screenshots are in `screenshots/`.
- **New tests:** `backend/tests/test_phase2_creator_intelligence.py`, 28 tests, all with a fake Claude client. Covers:
  - windows; profile isolation and validation;
  - context without reference titles unless sharing is on;
  - every answer check; Sonnet routing, cost, ledger and cache; refusal never cached;
  - testers and AI-off; no Opus even when premium is allowed; output floor;
  - the no-uploads note; leak regression.
- **Full pytest (final code, Phases 2 and 3 together):** 1126 passed, 0 failed (`logs/phase2/pytest_full_2.txt`).

## Competitor study (public pages, 18 Dec 2026; nothing copied)

| Product | Public claims relevant here | What we do instead |
|---|---|---|
| vidIQ | Search volume, competition score, 7-day rising keywords, AI daily ideas with a "view prediction", outliers. Partly paid. The AI-coach URL in the instruction returns 404. | No volume, competition or prediction: none of that is available from the official API. Phrases are counted from stored titles; AI ideas are labelled suggestions. |
| TubeBuddy | Keyword Explorer (volume and "low competition"), topic planner, AI titles, revenue calculator. | Topic planning (Video Ideas, keyword lists) and AI titles from evidence; no revenue or volume. |
| Viewstats | Outlier search, competitor tracking, alerts, thumbnail search, research boards. Pro. | Competitor tracking and saved research exist. Outlier scores are not shown, because no approved formula exists. |
| NexLev | Video Lab idea engine: outlier ranking, date windows, faceless filter, language/country facets; niche finder with revenue potential. Paid only. The URL in the instruction moved to `/docs/mcp/video-lab-idea-engine`. | Video Lab with date windows (now 1h–30d), a faceless filter based on your own classifications (no auto-detection), and a country filter. No outlier or revenue. |
| UTubeRadar | Free niche library; each statement labelled verified, estimate, editorial or pending. | The same principle: fact vs suggestion labels on every idea. |

The paywalled features above are **externally unverified**; only the public pages were read. The existing baselines
(UTubeRadar 23, NexLev 9, vidIQ 24) are unchanged. TubeBuddy and Viewstats are listed separately and are not added to
those denominators.

## Not done in Phase 2 (honest)

- **Automatic niche and sub-niche discovery beyond the existing phrase method.** Sub-niches still come from phrases shared by 2 or more channels. No AI clustering was added: it would need its own approval and spend.
- **Keyword intelligence beyond counts.** No volume, competition, CPC or RPM exists, by policy. AI phrases are labelled "to test by hand".
- **AI ideas show without being saved.** The AI part isn't stored with an idea. "Save as video idea" saves the evidence pack. A copy-to-idea for the AI text is a follow-up.
- **Rule-pack quality.** Some packs come from generic phrases ("Smart idea"). A stricter generic-phrase filter would help, but needs care so it doesn't drop real niche phrases.

## Decision

**Creator Intelligence beta: CONDITIONAL GO.** It works end to end on real data, with honest labels, live AI inside
budget, and leaks found and fixed.

Conditions:
- the full regression stays green;
- the owner reviews the saved Claude outputs;
- the owner accepts that idea quality is bounded by stored-phrase quality until pack filtering improves.
