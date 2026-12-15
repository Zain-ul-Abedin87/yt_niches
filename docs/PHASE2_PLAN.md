# Phase 2 plan: research groups and global discovery

Written 2026-12-15, before any Phase 2 code. Branch `claude/user-data-export`, starting at `fbf7981`.

## 1. What exists today (inspected)

- Alembic head: `e5f7a9b1c3d4_featured_channels` (chain of 7 revisions, all with downgrades).
- Grouping today is one free-text column, `channels.niche_label`, plus the `niches` table used by
  `discovery_queries.niche_id` and `research_topics.niche_id`. Nothing ties a niche to an owned channel.
- Competitors: `channels.classification` (global) and `channel_relationships` (owned A <-> other B).
  The Competitors page, the weekly report and the MCP `list_tracked_channels` tool pool every
  competitor together, so a tech competitor of FuturesTech would appear next to firearms competitors.
- Discovery: `discovery_hits` holds one row per search result. It quotes API titles, so retention
  deletes it after 30 days. After that, the only lasting record of how a channel was found is
  `channels.discovered_at` and `channels.discovery_source` (first discovery only). Later discoveries
  of the same channel leave no lasting trace.
- Topic gaps (`/topics/gaps`, topic briefs): "your coverage" matches every owned channel's uploads,
  so a firearms topic is checked against FuturesTech uploads and the other way round.
- Audience questions: stored per video and shown on topic and channel pages only.
- MCP: 16 tools, no group filter, no paging beyond a fixed 200-row cap.
- Policy flags `derived_metrics_approved=false`, `llm_enabled=false` (config.py). Unchanged by Phase 2.

## 2. Phase 1 dependency

Phase 1 (`fix-ownership`) has to be run on the owner's PC. Until it is, his database may still have
FuturesTech as `creative_reference`, the owned channels with niche labels `firearms`/`survival`, and
an owned channel on the other side of a relationship. Phase 2 code must stay correct on that database:

- Group membership is an explicit link, never read from `niche_label` at query time. An unfixed
  FuturesTech row has no group link, so it can't show up inside the firearms group.
- The migration only links owned channels whose row says `is_owned=1`. FuturesTech gets its
  `technology` owned link when `fix-ownership --apply` runs (that command now also creates it) or on
  the next migration-free `cli groups repair` (preview by default).
- Old niche names `firearms`, `survival` and `bushcraft` are mapped to the firearms-survival group.

## 3. Schema changes (migration `f7b9c1d3e5a7_research_groups`)

New tables:

| Table | Purpose | Key columns |
|---|---|---|
| `research_groups` | A research group (firearms-survival, technology, later more) | `slug` unique, `name`, `description`, `created_at`, `created_by` |
| `channel_group_links` | Explicit, approved link of a channel to a group | `channel_id` FK cascade, `group_id` FK cascade, `role` (owned / competitor / reference / research), `reason`, `approved_by`, `created_at`; unique (channel, group) |
| `discovery_events` | Append-only record of every time discovery met a channel | `channel_id` FK cascade, `youtube_channel_id`, `observed_at`, `method` (search / featured / suggestion / manual), `query_id` FK set null, `query_text` (the owner's typed words), `youtube_video_id` (ID only), `region_code`, `group_id` FK set null, `candidate_niche`, `was_new` |
| `channel_review_events` | Classification and review history, never overwritten | `channel_id` FK cascade, `field`, `old_value`, `new_value`, `group_id`, `reason`, `changed_by`, `changed_at` |
| `channel_labels` | Discovery labels set by review (several per channel) | `channel_id` FK cascade, `label`, `set_by`, `set_at`, `reason`; unique (channel, label) |

New nullable columns: `niches.group_id`, `discovery_queries.group_id`, `research_topics.group_id`,
`channels.candidate_niche`, `channels.candidate_subniche`. All FKs `SET NULL` so deleting a group never
deletes research. Indexes on every new FK and on `discovery_events.youtube_channel_id`/`observed_at`.

Backfill (non-destructive, in the migration):
1. Insert the two groups if missing.
2. Niches named firearms-survival/firearms/survival/bushcraft -> firearms-survival; technology/tech -> technology.
3. Queries and topics whose niche maps to a group get that group.
4. Owned channels (`is_owned=1`) with a known channel ID or a mapped `niche_label` get an `owned` link.
5. Each `channel_relationships` row links the other channel to the owned channel's group
   (role from the relationship type), reason "From your relationship ...". The owner made those.
6. Channels the owner classified as competitor/reference whose `niche_label` maps to a group get a link,
   reason names the label. Nothing else is linked; the rest shows as "no group yet".
7. One `discovery_events` row per channel that has `discovered_at`, from the stored first-discovery
   text (method `legacy`), so history starts from what is known.

Downgrade drops the new tables and columns. It never touches existing rows.

Retention: `discovery_events`, `channel_labels`, `channel_review_events` and group links hold only
YouTube IDs, dates and the owner's own words (query text, reasons, labels). No titles, counts or
descriptions. That is the same footing as topic pins (POLICY_COMPLIANCE row 50a, Google question 10).

## 4. Architecture

- `services/groups.py`: groups (list, create, get), links (link, unlink, refuse owned-as-competitor,
  refuse non-owned-as-owned), scope helpers (`owned_in`, `competitors_in`, `channel_ids_in`,
  `groups_of`), and `repair_owned_links` (preview / apply).
- A scope is a group slug or `all`. Every scoped query filters by explicit links in SQL, not by
  hiding rows in the template. `all` returns rows labelled with their groups and never sums across groups.
- Discovery: queries carry an optional group. Each recorded channel gets a `discovery_events` row
  per run (with group and candidate niche from the query), a review event, and the auto labels
  `newly_discovered` + `pending_review` when new. Known channels are never relabelled.
  A query with no group is global research: it works with no owned channel at all.
- Review: `review_discovered(channel, group, role, labels, candidate_niche, reason)` is the only way a
  discovered channel gets a group or a competitor role. Discovery never sets either.
- Topics: a topic carries an optional group. Coverage compares only that group's owned channels; a
  topic without a group shows no coverage and says why.
- Audience: a `/audience` page lists stored questions grouped by group, channel, video; duplicates
  (same text on the same video) are shown once.
- Markets: `market_context(channel)` separates channel-declared country, search region, owner target
  markets and unknown. Video location is not collected and is shown as "not collected".
- UI: a selector in the sidebar (cookie `yti_group`, `?group=` overrides) on every page.
- Reports: each builder takes a group; `all` writes one section per group.
- MCP: `group`, `limit`, `offset` on list tools; answers wrap rows in `{context, items, paging,
  sources, limitations}`. New tools `list_research_groups`, `get_content_gaps`, `get_channel_discovery_history`.
- CLI: `groups list|create|link|unlink|repair`; `fix-ownership` also plans the owned group links.

## 5. Files

New: `services/groups.py`, migration, `templates/audience.html`, `templates/groups.html`,
`docs/DISCOVERY_METHODS.md`, `tests/test_groups_phase2.py`.
Changed: `models.py`, `services/discovery.py`, `research.py`, `topics.py`, `reports.py`,
`suggestions.py`, `ownership_fix.py`, `user_data.py`, `audience.py`, `markets.py`, `ui.py`, `cli.py`,
`mcp_server.py`, `api/research_routes.py`, templates, SKILL.md, POLICY_COMPLIANCE.md, README, PROJECT_STATUS.

## 6. Risks

- The owner's DB may be unfixed (section 2). Mitigated by explicit links and `groups repair`.
- MCP answers change shape (rows now under `items`). Tool names and arguments stay compatible.
- `discovery_events` keeps video IDs after 30 days (Google question 10, same as pins).
