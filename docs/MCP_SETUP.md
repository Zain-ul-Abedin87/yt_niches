# Connecting Claude Code to the research database (local MCP server)

The platform ships a local MCP server (`backend/app/mcp_server.py`). Claude Code starts it
on your PC and talks to it over stdin/stdout. Nothing listens on a network port.

**Data does leave your PC when you use it:** whatever a tool returns (titles, raw figures, your
notes) becomes part of your Claude conversation and is sent to Anthropic's API, like anything
else you show Claude. Whether YouTube's policies allow passing stored API data to an AI
assistant is an open question (POLICY_COMPLIANCE.md, row 51 and Google question 12). Decide
on that before registering the server. The privacy policy page discloses it.

## What Claude can and can't do through it

| Tool | Type | What it does |
|---|---|---|
| `list_research_groups` | read | Your research groups and the channels you linked to each, with role and reason |
| `list_tracked_channels` | read | Stored channels with their latest raw observation, collection time and research groups (`group`, `limit`, `offset`) |
| `get_channel_profile` | read | Identity, classification, your profile text, relationships |
| `get_reference_channel_profile` | read | External creative/thumbnail/inspiration references (never your own channels) |
| `get_recent_channel_uploads` | read | Stored uploads, raw views with collection time |
| `get_video_metadata` | read | Title, description, tags, dates, duration as stored |
| `get_video_snapshots` | read | Dated raw statistics for one video |
| `get_channel_observations` | read | Dated raw observations for one channel (30 days max) |
| `list_emerging_channels` | read | Discovered channels with query, position and date evidence, first/latest discovery, review stage, labels, groups and market context (`group`, `label`, `method`, `region`, `limit`, `offset`); `categories` per channel, judged with windows you pass (`discovered_within_days`, `created_within_days`, `small_max_subscribers`, `active_within_days`); a window you don't pass is "not set", never "no" |
| `get_channel_discovery_history` | read | Every discovery of one channel and every review change, never overwritten |
| `get_content_gaps` | read | One group's open topics and whether your uploads in that same group match each search |
| `get_research_brief` | read | One topic of one research group: searches, top stored videos (raw figures, dates, URLs), pinned items, the group's competitors, audience questions (no names), gap status, limitations. Evidence IDs (S1, V1, P1, C1, Q1, G1) for citing. No quota. |
| `research_from_input` | read | Start research from one input (channel or video link, @handle, title, keyword, niche or plain request): what it was taken as, niche suggestions with their source, matching channels inside one research group, owned channels apart, shared phrases (stored-video counts, not search volume), content opportunities, live lookups with their quota cost (not run). Word-stem bands, no scores. No quota, nothing written. |
| `search_public_videos` | read | Searches videos **already stored** locally (no quota) |
| `get_saved_research_topics` | read | Topics, their group, their search and notes (`group`, `limit`, `offset`) |
| `list_discovery_queries` | read | Your stored searches, their ids and group (`group`, `limit`, `offset`) |
| `compare_search_markets` | read | Latest results of one of your searches in each market it was saved for (no quota) |
| `get_quota_status` | read | Today's units against your budgets (never the key) |
| `create_research_note` | write | Saves a note marked `created_by=mcp` |
| `discover_emerging_channels` | write, spends quota | Runs **your stored** searches (1 search unit each) |
| `generate_research_report` | write | Builds a report from stored evidence (`group`: one group, or `all` with each group in its own section) |
| `get_competitor_research` | read | One competitor: recent uploads, the searches it appeared in (same group or global only), audience questions, and your notes split into facts, hypotheses and recommendations. Refuses your own channels. |
| `get_keyword_research` | read | One phrase: evidence you recorded, kept by source type (YouTube search results, Google Search demand, Trends relative interest, your analytics, third-party estimate), saved searches with dated runs, longer related phrases from your searches, and which source types are missing |
| `list_keyword_evidence` | read | Your recorded keyword evidence, by source type. There is no tool to add it: only you record it. |
| `get_niche_research` | read | Global niche research from your saved searches: newly discovered channels with age, subscribers and uploads as stored. Needs no owned channel or group. Nothing is labelled fast-growing. |
| `get_research_workflow` | read | The one research workflow for a phrase or niche, owned channel optional: automated discovery, manual keyword evidence, competitors you classified, audience problems, opportunities, missing evidence and next actions. Scope is one group or `global`; groups are never mixed. Each section says whether it was found automatically or recorded by hand. |
| `list_opportunities` | read | Opportunities: problem, evidence, competitor and owned coverage, hypothesis, recommendation, status |
| `propose_opportunity` | write | Proposes one opportunity (status `proposed`; you approve or reject it). Needs real evidence; a gap check or a search definition alone is refused. 
| `update_proposed_opportunity` | write | Corrects an opportunity while it is still `proposed`; each change is logged with who made it. After you decide on it, Claude can't edit it. |
| `get_opportunity` | read | One opportunity with its support label (supported, partly supported, hypothesis), missing parts and change history |
| `compare_opportunities` | read | 2–6 opportunities side by side, same group only |
| `list_keyword_lists` | read | Your saved keyword lists (no tool to add to them) |
| `get_keyword_list` | read | One list: phrases by cluster with kind and intent, and how many keyword evidence rows of each source type you recorded. Never search volume. |

List tools (since Phase 2, 2026-12-15) return `{context, items, paging, sources, limitations}` instead of a bare list.
`group` defaults to `all`; `all` keeps every item's group labels and never adds groups together.

- **Read-only by default.** The write tools (research note, discovery run, report, save research
  brief) refuse until you set `YTI_MCP_ALLOW_WRITES=true` in `.env` and restart Claude Code.
- **Comment text stays on your PC by default.** Audience questions are left out of what Claude receives
  unless you set `YTI_MCP_SHARE_AUDIENCE_QUESTIONS=true`. Audience problems you record yourself are sent.
- Claude can't record keyword evidence (figures from Trends, Keyword Planner, Studio or another tool); you
  record them on Keyword evidence or with `yti research keyword-add`. Claude can propose opportunities but
  can't approve them.
- Claude can't record audience problems; you add them on the topic page or with `yti research problem-add`.
- There is no SQL tool and no general file access. The API key is never returned.
- Claude can't search YouTube with words it makes up: live discovery runs only searches you stored.
- No publishing. Own-channel analytics only if you switched it on and signed in (docs/OWN_ANALYTICS.md).

## Windows setup

Prerequisites: the project is set up as in the README (`.venv` exists, `.env` has your key),
and Claude Code is installed.

1. Update dependencies once (adds the official MCP Python SDK, `mcp==2.3.0`, MIT licence):

   ```powershell
   cd "D:\!Zain\yt_niches"
   .venv\Scripts\pip install -r requirements.txt
   ```

2. Check the server starts. It should sit silently waiting for input; press `Ctrl+C` to stop:

   ```powershell
   .venv\Scripts\python.exe -m backend.app.cli mcp
   ```

3. Register it with Claude Code for this project only (local scope, stored in your user config,
   not in the repo):

   ```powershell
   cd "D:\!Zain\yt_niches"
   claude mcp add --scope local yt-intelligence -- "D:\!Zain\yt_niches\.venv\Scripts\python.exe" -m backend.app.cli mcp
   ```

   The server finds the database and `.env` from its own location, so the folder you start
   Claude Code from doesn't matter for the data. The `--scope local` entry applies when you run
   Claude Code inside this project folder.

4. Verify:

   ```powershell
   claude mcp list
   ```

   Expect `yt-intelligence: ... - √ Connected`. Inside Claude Code, `/mcp` shows the server and
   its 42 tools.

5. Optional, write tools: add `YTI_MCP_ALLOW_WRITES=true` to `.env`, then restart Claude Code.

To remove it: `claude mcp remove yt-intelligence -s local`.

## Verification status

| Check | Where | Result |
|---|---|---|
| Tool list, read tools, write gate, no key in output | pytest, in-process client | passed (Python 3.12 and 3.13) |
| Real stdio connection (`python -m backend.app.cli mcp` as a subprocess) | pytest, Linux | passed |
| Claude Code `claude mcp list` health check | Claude Code 2.1.346, Linux cloud container, 2026-12-14 | `√ Connected` |
| Same on your Windows PC | — | **not yet done**: run step 4 and note the result in docs/PROJECT_STATUS.md |

## Troubleshooting

- **`Failed to connect`**: run step 2 by hand. A Python traceback there is the real error
  (missing `pip install`, wrong path).
- **Nothing in the tools' results**: the server reads `data\yti.db`. Run a collection or
  `seed-profiles` first.
- **Logs**: the server writes logs to `logs\yti-YYYY-MM-DD.log` and stderr, never stdout
  (stdout carries the protocol).
