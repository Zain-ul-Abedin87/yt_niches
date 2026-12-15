# Owned channel: FuturesTech

**Status (2026-12-15): owned channel in the technology niche; review of its videos not done
yet.** Until 2026-12-15 this file treated FuturesTech as a creative reference. The owner has
confirmed it is one of his own channels, so it is now stored as owned (`fix-ownership`
corrects databases that were seeded with the old role). This file still has no
observations about its videos, because nobody has studied them yet.

## 1. What this channel is to us

- URL: https://www.youtube.com/channel/UCz_Myes574ihap2wmMDd45Q
- Channel ID: `UCz_Myes574ihap2wmMDd45Q` (owner's brief, 2026-12-15). `seed-profiles`
  stores nothing if the API answers with a different ID.
- Classification: **owned**, niche **technology**. It is not a competitor and not a
  creative reference.
- Its competitors are external technology channels. They are kept apart from the
  firearms-survival research for SurvivalPulseZone and TheSurvivalLegacy: don't compare
  FuturesTech with survival channels, and don't use survival channels as its competitors.
- Rule for any outside channel studied for it: extract **techniques**, then adapt them
  originally. Never copy scripts, thumbnails, branding, music, graphics or footage.

## 2. Blockers

1. **Identity and public metadata need the API key**, which is only on the owner's PC.
   Run `python -m backend.app.cli seed-profiles`. The channel is added as owned, so the
   daily collection stores its recent uploads (titles, publish dates, durations,
   thumbnails, descriptions, raw views), shown on its channel page.
2. **Editing, narration, sound and motion can only be judged by watching the videos.** The
   official API doesn't expose video or audio content, and this project doesn't download
   videos or extract captions (unofficial caption extraction is ruled out). So:
   - **Option A, no cost:** the owner watches 5 recent videos and fills in the worksheet
     below (about 10–15 minutes per video). Claude then turns the notes into the technique
     library in section 4.
   - **Option B, needs your approval:** the vidIQ and NexLev connectors in this Claude account
     include video-watching tools. They are third-party services that spend credits, and
     their output isn't official YouTube data. Not used without your explicit go-ahead.
     Price as listed by vidIQ's own tools on 2026-12-14: 5 credits to list a channel's recent
     uploads, 25 credits per long video watched, so 5 videos come to about 130 credits.
     NexLev's watch tool lists no price, so it isn't proposed until its cost is known.

## 3. Worksheet (one per video)

```
Video: <title> — https://www.youtube.com/watch?v=<id>   Published: <date from API>   Length: <from API>
Watched by: <name> on <date>

Opening (0:00–0:30)
- First line spoken (paraphrase, don't transcribe):
- What's on screen in the first 3 seconds:
- What promise or question is set up, and how fast:

Narration
- Voice: pace / tone / pauses (describe, don't time unless measured):
- How technical terms are explained:

Story structure
- Sections in order (one line each):
- Where the next section is teased (open loops):
- How the payoff lands:

Visuals
- Ratio of motion graphics / stock / original footage (rough impression):
- Recurring graphic devices (maps, labels, diagrams, text animation):
- Transitions used and where:

Sound
- Music: when it starts, drops, swells:
- Sound effects on cuts / graphics:
- Silence used for emphasis? Where:

Thumbnail and title
- Thumbnail composition (subject, text, colour, focal point):
- How the title and thumbnail split the information:

One thing to keep, and one to change, in FuturesTech's next videos:
```

## 4. Technique library (to be filled from completed worksheets)

| Technique | Seen in (video + time) | Why it works (hypothesis) | Our original adaptation | For which channel |
|---|---|---|---|---|
| _none yet_ | | | | |

Each "why it works" is a **hypothesis** until it's tested on our own videos with
first-party analytics.
