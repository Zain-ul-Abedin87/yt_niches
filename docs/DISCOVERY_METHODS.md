# Discovery methods

Added 2026-12-15 (Phase 2). Every way a channel can enter the database, what it costs and what is
kept. Each discovery adds one row to `discovery_events`; rows are never edited, so the first and every
later discovery stay readable (`/channels/{id}/history`, MCP `get_channel_discovery_history`).

| Method (`method`) | Source | Quota | Runs when | What is kept in the event | Limits |
|---|---|---|---|---|---|
| `search` | `search.list` (type=video) with the owner's typed words, `regionCode`, `relevanceLanguage`, publish window, length | 100 units per call (search bucket) | The owner presses Run, or the daily task runs a query scheduled daily/weekly | query text, query id, region, language, the video ID that led to the channel, group of the query (or none), was it new | YouTube's own order for one run; not search volume, demand or a ranking. A region code is not the audience's location |
| `featured` | `channelSections.list` of a tracked channel (only `multipleChannels` sections) | 1 unit | The owner presses "Check featured channels" | the channel that featured it, group of that channel | The featuring channel's own choice, not similarity. May be empty after YouTube's channel-page redesigns (unchecked live) |
| `suggestion` | The hand-researched file `backend/app/suggestion_lists/` | 1 unit (`channels.list`) per channel added | The owner presses Add | the suggestion list name and its research group | Researched by hand outside the tool; no numbers in it |
| `manual` | The owner pastes a URL, @handle or ID | 1 unit | The owner adds a channel | who added it | None |
| `legacy` | Rows that existed before Phase 2 (written by the migration) | none | Once, on upgrade | the stored `discovery_source` text | Only the first discovery date is known for these |

Every discovered channel is stored once (unique `youtube_channel_id`), gets the automatic labels
**Newly Discovered** and **Pending Review**, and is never made a competitor, a reference or owned
automatically. Review path shown on the Emerging page:

Discovered → Evidence stored → Duplicate check (by channel ID) → Candidate niche (typed by the owner)
→ Human review → Approved (linked to a research group with a role and a reason).

**Growth Status Unknown** applies to every channel: no growth figure is calculated (derived metrics
need Google's approval). Size labels (Small Channel, Established Channel, Potential Emerging Channel)
are set by the owner, not computed.

Market fields are kept apart and never guessed from language: channel country (what the channel set
itself, unverified), video location (not collected), search regions that found it, and the owner's
target markets.
