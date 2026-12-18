# Creator intelligence quality pass (18 Dec 2026)

Branch `claude/magical-ritchie-t8iy3l`, on top of `3fc0e43` (Phases 2 and 3). Every test ran on isolated
copies (`data/phase2_live.db`, `data/phase2_browser.db`, `data/quality_migcheck.db`). The owner's `yti.db` was
only read, to copy it.

## 1. Research evidence quality

**What changed**
- A gate now runs before any idea is built, and every pack it drops is listed with its reason:
  - **vague:** no word names a topic ("smart idea", "7 days", "no repeat");
  - **sentence fragment:** "using ai", "min body";
  - **off-topic:** not about the input or the profile's niche ("class 9" for personal finance, "tech gifts"
    for budget phone);
  - **thin evidence:** fewer than 2 videos from 2 other channels;
  - **overlap:** the same words as an earlier idea, or 2+ shared reference videos.
- Relevance ignores generic audience words, so "personal finance beginners" no longer matches "beginner home
  workout" through the shared word "beginner".
- Claude is never asked to write around a weak pack. When nothing passes, the page says why ("No idea passed
  the evidence checks"), lists each phrase with its reason, and offers no Claude button.
- Function words in Portuguese, French, Italian, German and romanized Hindi/Urdu ("kaise", "banaye", "pour",
  "della", "und") no longer appear as keywords or sub-niches. English "die" stays a word.
- The same vague filter applies to the observed sub-niche suggestions.

**Before and after, real stored data**
Full comparison: [before_after.md](before_after.md). Outputs: `after/*.json` (before = `../2026-12-19-phase2/claude_outputs/`).

| Input | Before: packs | After: kept | After: left out (reason) |
|---|---|---|---|
| budget phone | Tech gifts, Smart watches, Black friday | none: Claude not called | all 3: not about the input |
| survival knife | Smart idea, Survival skills | Survival skills | smart idea: vague |
| history documentary | Faceless history, Ai history, Using ai | Faceless history, Ai history, History channel | using ai: fragment; ai history documentary: overlap |
| budget travel europe | Budget travel tips, Travel tips, Cheap europe | Budget travel tips, Cheap europe, Budget trips | travel tips: overlap |
| personal finance for beginners | Managing personal finances, **Class 9**, Personal finance 101 | Managing personal finances, Personal finance 101, Finance basics beginners | class 9: off-topic |
| start a youtube channel | Create youtube channel, Create youtube, Youtube channel 2026 | Create youtube channel, Start faceless youtube | 7 overlaps |
| beginner home workout *(new, unrelated)* | — | Body workout, Calisthenics workout | personal finance beginners, easy exercises, military calisthenics: off-topic; 3 overlaps |
| vegetable gardening for beginners *(new, unrelated)* | — | Gardening ideas | nothing |

**Claude, before and after (first title of each idea)**
- **Before, personal finance:** "Class 9 Money Lessons You Can Still Use at Your First Job". That idea was
  written around an off-topic school phrase.
- **After, personal finance:** "Finance Basics for Beginners: Start Here".
- **Before, tech:** three ideas built on gift and Black Friday phrases.
- **After, tech:** no call and no cost, with the reason shown.
- **New, gardening:** "7 Small Yard Veggie Garden Layouts a Beginner Can Copy". It is faceless, cites the
  evidence ids I1-E1 and I1-E2, and says the faceless advantage "is not proven".
- **Spanish profile, after:** Spanish titles and structure as before, built on cleaner packs.

## 2. Saving a complete AI idea

- **What is saved.** "Save this complete idea" under each Claude idea saves:
  - topic, sub-niche and the rules' angle;
  - titles, hook, thumbnail concept, structure and production;
  - viewer, why it could work, and how it differs from the references;
  - keyword suggestions, labelled as AI suggestions with no volume data;
  - evidence and reference video IDs;
  - limitations (AI and rules) and the next action;
  - provenance: provider, model, prompt version, generated and saved times, research input, group, profile
    scope and format.

  It goes into the new column `opportunities.creative_json` (migration `c6e8a0b2d4f6`).
- **No new call or cost.** Saving reads the answer already stored for that exact research. It never calls
  Claude and writes no ledger row. If the stored answer has expired, nothing is saved and the page says so.
- **What reopening shows.** Reopening `/opportunities/N` shows the full idea with no call. References keep
  only their video IDs; titles are looked up from the stored videos, and a deleted video shows as "no longer
  stored here". YouTube data retention is unchanged, and only the creator's own creative text is stored.
- **Duplicates.** Saving the same answer twice opens the idea already saved ("Already saved as video idea N").
- **Testers** cannot save AI ideas, because AI is off for them.

**Persistence results**
- **Browser:**
  - Q-save-ai PASS;
  - Q-saved-complete 11/11 parts;
  - Q-reopen-free PASS: 24 ledger rows before the save, and still 24 after the save and 2 reopens;
  - Q-no-double-save PASS.
- **Tests:** save from cache with the client forced to fail on any call; refuse when nothing is stored; no
  double save.

## 3. Niches, sub-niches and channel profiles

- **Separate per-channel profiles.** Each owned channel in a group can have its own profile (the picker on
  `/profile`).
  - A channel without one uses the group's, and the page says so.
  - Saving one channel never changes the group's profile or another channel's.
  - Research started from an owned channel uses that channel's profile.
  - Browser check: Pulse = "survival gear for beginners", Legacy = "firearms history", group unchanged.
- **Sub-niches you confirm.** Sub-niches found in shared wording are labelled "Observed: shared wording".
  - They are added to a profile only when you tick them, and are then marked "confirmed by you" apart from
    the ones you typed.
  - Nothing is added without a tick (browser check Q-subniche-needs-tick).
- **What is not stored.** No embeddings, demand figures, volumes or predictions. AI text stays labelled as AI
  suggestions.

## 4. Live checks and costs

**Claude (Sonnet)**

| | Calls | Cost |
|---|---|---|
| Live script, 9 scenarios | 8 (tech left out, so not sent) | $0.1836 |
| Browser runs | 3 paid, 1 cache hit | $0.0397 |
| **This pass** | **11** | **$0.2236** |

- Running total across Phases 2 and 3 and this pass: **$0.5054 of the $5 limit**.
- The ledger total for all time is $0.5194.
- Opus was never used.

**YouTube searches**
- 2 searches on the copy: "beginner home workout no equipment" and "vegetable gardening for beginners".
- They used 2 search units and 4 detail units; 7 of the 10 authorized searches are now used.

## 5. OAuth

- **Status: still not verified live.** No consent has been given and no authorized request made.
- The code is unchanged, and the owner checklist is in [../../OAUTH_OWNER_GUIDE.md](../../OAUTH_OWNER_GUIDE.md).
- The guide covers Cloud Console, test users, read-only scopes, the Desktop client, consent per channel and
  the first fetch. It also says exactly what counts as verified.

## 6. Acceptance

**Tests**
- New: `backend/tests/test_quality_pass.py` (29 tests).
- Full suite on the final code: **1155 passed**, 0 failed (`logs/phase2/pytest_full_quality_final.txt`). The baseline was 1126.

**Browser**
- Visible Windows Chromium via `scripts/quality_browser.py --headed`: **16/16 PASS** (`logs/phase2/browser_quality_run4.log`).
- The bugs below were found and fixed by earlier runs of the same script.
- Screenshots: `screenshots/q01..q04`.

**Bugs this pass found and fixed**
1. The profile page has a free-text field named `channel`. It overrode the new channel id, so per-channel
   saves landed on the group. The id field is now `channel_id`.
2. The idea history table overflowed a 390 px phone by 3 px. It now scrolls inside its own box.
3. Saving the same Claude answer twice made duplicate ideas.
4. Vague phrases ("smart idea", "7 days", "no repeat") were offered as observed sub-niches.

**Migration dry run on a copy of `yti.db`**
- `a2c4e6f8b0d1` → `c6e8a0b2d4f6`, with a backup made first.
- Integrity ok; 367 videos kept.

## 7. Remaining limitations

- The relevance check uses word stems: two phrases with the same meaning but no shared words count as
  different, and a phrase can still be on-topic yet weak. The reasons are shown so you can judge.
- Thin data still gives few ideas (gardening: 1). That is honest, not a defect. A saved search adds channels,
  and spends YouTube quota only when you run it.
- A stored Claude answer expires with the AI cache. After that, saving needs a new paid press.
- Live OAuth analytics wait on your Google consent.
- The owner dashboard on port 8000 still runs the old code. On restart, run `init-db --apply` (backup first) and
  accept the updated privacy notice.

## 8. Private beta decision

- **GO for the private beta with 3–5 trusted testers on the public-research features.** They get research,
  ideas with the evidence gate, per-channel profiles and sub-niche confirmation.
- AI and paid API stay off for testers. The owner keeps the AI features.
- OAuth analytics stay owner-only and pending.
- No public exposure (ngrok) without your separate authorization.
