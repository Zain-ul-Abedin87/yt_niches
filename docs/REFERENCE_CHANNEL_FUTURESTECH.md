# Creative reference: FuturesTech

**Status (2026-12-14): profile set up, analysis not done yet.** This file doesn't contain
any observations about FuturesTech's videos, because nobody has studied them yet. Writing
"their hooks do X" without watching the videos would be invented. The two blockers, and
how to clear them, are in section 2.

## 1. What this channel is to us

- URL supplied by the owner: https://www.youtube.com/@futurestech
- Classification: **creative reference**, not a competitor (owner's brief). Purpose: study
  editing, storytelling, presentation, thumbnails, narration, animation, sound design and
  production.
- Channel ID: **not confirmed yet.** A URL alone doesn't prove identity. `seed-profiles`
  resolves the handle through the YouTube Data API (`channels.list?forHandle=@futurestech`)
  and prints the channel ID and title it gets back. The owner confirms that this is the
  channel they meant, and records the ID here:
  - Resolved channel ID: _pending_
  - Resolved title: _pending_
  - Confirmed by owner on: _pending_
- Rule for everything below: extract **techniques**, then adapt them originally. Never copy
  scripts, thumbnails, branding, music, graphics or footage.

## 2. Blockers

1. **Identity and public metadata need the API key**, which is only on the owner's PC.
   Run `python -m backend.app.cli seed-profiles`. The channel is added as a tracked creative
   reference, so the daily collection stores its recent uploads (titles, publish dates,
   durations, thumbnails, descriptions, raw views). These then show on the dashboard's
   **Creative References** page as a thumbnail grid.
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

One technique we could adapt (originally) for SurvivalPulseZone / TheSurvivalLegacy:
```

## 4. Technique library (to be filled from completed worksheets)

| Technique | Seen in (video + time) | Why it works (hypothesis) | Our original adaptation | For which channel |
|---|---|---|---|---|
| _none yet_ | | | | |

Each "why it works" is a **hypothesis** until it's tested on our own videos with
first-party analytics.
