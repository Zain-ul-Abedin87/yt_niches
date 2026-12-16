# User guide

Start the app with `.venv\Scripts\python -m backend.app.cli serve` and open http://127.0.0.1:8000. Every page has one line at the top
saying what it shows. Below is the same line for each page, by menu section.

Your two research groups stay apart: firearms-survival (Survival Pulse Zone, The Survival Legacy)
and technology (FuturesTech). Your own channels are never competitors.

## Research

- **Overview** (`/`): A quick look at alerts, your channels and recent runs.
- **Owned Channels** (`/my-channels`): Your own YouTube channels. Add them here so the tool can track them next to your competitors.
- **Competitor Intelligence** (`/competitors`): Channels you chose to watch. The daily run saves their public numbers so you can see changes over time.
- **Global Discovery** (`/videos`): Search YouTube for videos on any topic and see which channels show up.
- **Emerging Channels** (`/emerging`): New channels that your saved searches found. Open one and decide: track it or ignore it.
- **Topic Research** (`/topics`): Group searches under one video idea to see which videos and channels already cover it.
- **Content Opportunities** (`/topics/gaps`): Topics your searches cover and which of your own channels have a stored video on them. Coverage counts your own records only; no demand or opportunity score.
- **Audience Intelligence** (`/audience`): Questions viewers asked in comments on videos you collected, kept apart by research group, channel and video. No names, no counts.
- **Research Reports** (`/reports`): Written summaries the tool makes from stored data. Reports older than 30 days are deleted.
- **Saved Briefs** (`/briefs`): Research briefs Claude saved for you: the report, seven title ideas and the evidence each one rests on. Mark each one reviewed, used or rejected.
- **Opportunities** (`/opportunities`): Video opportunities you or Claude proposed: the audience problem, the evidence behind it, what competitors and your channels already cover, and the idea. Approve or reject each one.
- **Research workflow** (`/research-workflow`): Research any phrase or niche without an owned channel: what your searches found automatically, what you recorded by hand, what's missing and what to do next.

## Workspace

- **Start here** (`/start`): Your setup checklist. Do the first step that isn't done yet; the rest of the app fills up after that.
- **Suggestions** (`/suggestions`): Competitor channels and searches picked for your survival, airgun, crossbow and firearms niches. Nothing is added until you press Add.
- **Research groups** (`/groups`): Research groups keep niches apart. Your survival channels and FuturesTech never share competitors, gaps or reports. Link a channel to a group here.
- **Compare channels** (`/compare`): Pick 2 to 5 channels to see their latest public numbers side by side.
- **Keyword Research** (`/keywords`): Searches you saved. Each one is run on YouTube and the channels it finds are kept. YouTube gives no search volume, so none is shown.
- **Keyword Lists** (`/keyword-lists`): Your saved keyword lists: seed, related, long-tail and question phrases with your own cluster and intent labels. A phrase in a list is an idea to check, not proven demand.
- **Trends** (`/trends`): Recent videos from the channels you track, newest first.
- **Saved Research** (`/saved`): Notes and research you saved for later.
- **Creative References** (`/creative`): Channels you keep for ideas on style, thumbnails or editing, not as competitors.

## System

- **Automation** (`/automation`): The daily run: what it does, when it last ran, and a button to run it now.
- **API Quota** (`/quota`): How much of your daily YouTube API allowance has been used.
- **Settings** (`/settings`): The current settings, read from your .env file.

Also: **Keyword evidence** (`/keyword-evidence`): What a named source showed for a phrase, typed by you: Google Trends, Keyword Planner, your Studio, a third-party tool. Each source type stays separate. The app computes nothing.

## Common workflows

1. **Watch a competitor:** Suggestions or Emerging Channels, press Add. Tag it on Competitor
   Intelligence (tags stay inside its group). The daily run records its public numbers.
2. **Research a video idea without your channel:** Research workflow, type the phrase. It shows
   what your saved searches found, what you recorded and what's missing.
3. **Record evidence:** Keyword evidence for what Trends, Keyword Planner or Studio showed you;
   `.venv\Scripts\python -m backend.app.cli research problem-add` for an audience problem in your own words.
4. **Turn it into an opportunity:** Opportunities, with the problem, the evidence and what
   competitors already cover. Approve or reject it; every change is kept in its history.
5. **Get titles from Claude:** with MCP set up (docs/MCP_SETUP.md), ask Claude for a research
   brief. Saved briefs carry seven titles, each tied to an audience problem and other evidence.
   Review each title on Saved Briefs. A title is never marked factually verified by Claude.
6. **Daily:** read the daily run report on Automation (docs/DAILY_AUTOMATION_GUIDE.md).

What the app doesn't show and why: docs/KNOWN_LIMITATIONS.md.
