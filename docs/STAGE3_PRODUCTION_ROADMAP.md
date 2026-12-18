# Stage 3: video production roadmap (documentation only)

Status: **Future development.** Nothing in this file is built. Stage 3 was
approved as a roadmap only (spec §24, docs/NICHE_RADAR_AND_DISCOVERY_EXPANSION.md).
No Template Studio, video creation, automated editing or rendering code is in
the app, and none should be added until the owner approves a Stage 3 build.

## 1. What Utube Radar shows publicly (checked 18 Dec 2026)

Source: docs/UTUBE_RADAR_GAP_ANALYSIS.md, from the public pages
https://utuberadar.com and https://utuberadar.com/templates/.

| Item | What the public page shows | Status of our check |
|---|---|---|
| Template catalog | 11 templates, each marked "Demo": Stick Story, Case File, Source Cards, Route Line, Archive Reel, Big Number, Level Climb, Blueprint, Data Pulse, Gallery Light, Caption Punch | Confirmed on the page |
| Price | Sold one at a time (PKR 1,500 each, as listed); membership PKR 6,500 for 4 months | As listed; not bought |
| Technology | Only "Claude Code" is named | No Remotion, React, FFmpeg or SVG tool named. Do not assume one. |

How the spec's concept list maps to that catalog:

| Spec §24 concept | Closest listed template |
|---|---|
| Stick-figure storytelling | Stick Story |
| Investigative case files | Case File |
| Source cards | Source Cards |
| Animated route maps | Route Line |
| Historical archive reels | Archive Reel |
| Animated numbers | Big Number |
| Countdown and level-based videos | Level Climb |
| Engineering blueprints | Blueprint |
| Animated data charts | Data Pulse |
| Cinematic gallery styles | Gallery Light |
| Animated word-by-word captions | Caption Punch |

Difference from the spec: the catalog has no separate "transition presets" or
"sound design" product; those would be parts of our own Template Studio.
We have not seen the templates' contents, so nothing here describes how they
are built.

## 2. Rules for any future Stage 3 build

- Make original templates. Copy no Utube Radar template, branding, wording or
  asset, and use no undocumented API.
- Check every library's licence before adding it, and record it in
  docs/OPEN_SOURCE_RESEARCH.md. Some video tools have company licence terms
  that depend on team size; read the current terms at build time.
- Reuse the owner's existing production workflow. Integrate it; do not rebuild
  steps that already work.
- No paid AI, voice or rendering service without the owner's spending approval.
- Keep firearms content inside the owner's firearms YouTube policy rules.
- Keep technology and firearms-survival production separate.
- Production reads research from YT Intelligence; it never writes YouTube API
  data into an external model unless the policy allows it.

## 3. Proposed Template Studio parts

Each part is a folder of original, versioned files that a Claude skill can
use.

| Part | What it holds |
|---|---|
| Claude skills | One skill per template: when to use it, inputs, scene order |
| Scene libraries | Reusable scenes (title card, source card, number reveal, map step) |
| Animation presets | Named timings and easings |
| Transition presets | Cuts, wipes, match moves |
| Typography | Font pairs, sizes, safe areas for 16:9 and 9:16 |
| Sound design rules | Where hits, risers and silence go; loudness target |
| Caption settings | Word-by-word style, line length, highlight colour |
| Style references | Still frames that define the look |
| Preview projects | One short sample render per template |
| Quality checks | Text inside safe area, no clipped captions, audio level, frame rate |

## 4. Production pipeline (future)

Steps in order. "Exists" means the owner already does this outside the app
today; "New" means it would be built.

| Step | Input from YT Intelligence | Note |
|---|---|---|
| Script generation | Niche page, ideas page, references | Exists outside the app (his script workflow) |
| Research and fact check | Evidence links stored per item | Exists outside the app |
| Voiceover generation or import | Script | Exists outside the app; import only |
| Word alignment (Whisper or similar) | Voiceover audio | New; check licence and local hardware first |
| Storyboard | Script + alignment | New |
| Visual sourcing and B-roll matching | Storyboard | New; licensed or own footage only |
| Template selection | Storyboard | New |
| Original animations | Template Studio | New |
| Automated edit | All of the above | New |
| Multilingual versions | Script per language | Exists outside the app for German |
| Thumbnail | Packaging page | Exists outside the app |
| Audio mastering | Edit | New |
| Render and export | Edit | New |
| Quality check | Render | New |

## 5. Technology to evaluate later (not chosen)

Candidates named in the spec: Remotion, React, FFmpeg, SVG. Evaluate each in
a spike on the owner's laptop (Core i5-13420H, 32 GB RAM, RTX 3050 6 GB):
render time for a 10-minute 1080p video, licence terms, and Windows support.
Pick only after measured results.

## 6. Milestones if Stage 3 is approved

| Milestone | Deliverable | Needs owner approval for |
|---|---|---|
| S3-A | Template Studio folder layout, one original template (Source Cards style), preview render | Library licences |
| S3-B | Alignment + storyboard from an imported voiceover | Local model download |
| S3-C | Automated edit of one 60-second sample | None beyond S3-A/B |
| S3-D | Link from niche ideas page to "start a production" (read-only handoff) | None |
| S3-E | Quality checks and export | None |

Until then, the niche pages only link research; they start no production.
