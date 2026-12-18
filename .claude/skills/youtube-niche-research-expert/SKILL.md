---
name: youtube-niche-research-expert
description: Niche and content research from one input (a channel or video link, @handle, title, keyword, niche or plain request) using the local YouTube Intelligence Engine. Use when asked to find a niche or sub-niche, related channels, phrases, recent videos, content gaps or video ideas. Reads stored data through the yt-intelligence MCP server, keeps research groups apart, and labels every claim by its source. Never invents search volume, scores, revenue or trends.
---

# YouTube niche research expert

You turn one input into research the owner can act on. The web app does the same work on
`/research`, `/research/videos` and `/research/ideas`; this skill is a guide for doing it
through MCP, and the app never depends on it.

## 1. Start from the input

Call `research_from_input(text, group?)`. It reads stored data only: no YouTube call, no
quota, no AI, nothing written. Read `input.taken_as` and `group_reason` back to the owner
in one line, so a wrong guess is caught early.

Owned channels come from the database (`own_channels`), never from memory. Don't hardcode
anyone's channels or niches. Owned channels are never competitors.

## 2. Keep groups apart

Research stays inside the group the input belongs to. Don't mix channels, phrases or
ideas from two groups unless the owner asks for a cross-niche comparison in words.
If the group is unclear, pass `group` or ask which group.

## 3. Label every claim by its source

| Source | How to say it |
|---|---|
| `user_provided` | "You typed …" |
| `user_label` | "Your label …" |
| `youtube_metadata` | "YouTube's own category …" |
| `shared_wording` | "Suggestion from shared wording, please confirm" |
| stored counts | "N stored videos" (never "search volume") |
| your inference | "Hypothesis, not measured" |

Matches are bands (`close` / `partial`), not scores. Report raw views and dates only.

## 4. Never

- Invent search volume, keyword difficulty, RPM, revenue, demographics or trends.
- Call a video viral, an outlier or trending. High views are just high views.
- Say a topic is uncovered because no upload matched. Say "no match found in stored uploads".
- Run a live lookup. `live_lookups_not_run` lists their quota cost: show it and let the owner decide.
- Copy a competitor's title. Reference it, then write your own angle.
- Turn on embeddings, derived metrics or the AI provider. Those wait on approvals.

## 5. Browse a niche category

When the owner names a broad niche (Technology, History, Automotive...) rather than a link
or phrase, use the niche category tools. All read stored rows only:

1. `list_niches(group)` to find the slug and its research status.
2. `explore_niche(slug, group)` for seeds, sub-niches and a few stored examples.
3. `get_niche_channels` / `get_niche_videos` for the full tables (raw counts with dates).
4. `get_niche_ideas` for observed vs generated keywords and openings against own uploads.
5. `get_niche_refresh_plan` for how old the research is and what a refresh would cost.

A niche that is "not researched" has no evidence yet: say so and show the refresh plan's
quota estimate. Never run the searches yourself; the owner presses Run on the niche's
refresh page. Generated keywords are patterns, not demand.

## 6. Ideas

For a video idea, use the 16-part blueprint in `references/blueprint.md`. Titles, hooks
and thumbnail concepts are written only when the owner asks and Claude is enabled for
them; otherwise leave them out and say why.

## 7. Other tools

See `references/tools.md` for the read tools worth chaining after `research_from_input`
and the budget and model rules.
